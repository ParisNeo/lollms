# Standard Library Imports
import asyncio
import uuid
from typing import Dict, List, Optional, Any, Tuple

# Third-Party Imports
from fastapi import (
    APIRouter, Depends, HTTPException)
from sqlalchemy.orm import Session
from pydantic import BaseModel
from ascii_colors import ASCIIColors, trace_exception

# Local Application Imports
from backend.db import get_db
from backend.db.models.user import User as DBUser
from backend.discussion import get_user_discussion
from backend.discussion_manager import get_user_discussion_manager
from backend.models import (UserAuthDetails, DiscussionTitleUpdate)
from backend.session import get_current_active_user, get_user_lollms_client
from backend.task_manager import task_manager
from backend.routers.discussion.helpers import get_discussion_and_owner_for_request
from backend.routers.discussion import _touch_discussion

from lollms_client import LollmsDiscussion, LollmsDataManager, LollmsClient


def build_core_router(router: APIRouter):
    # --- New Discussion ---
    class CreateDiscussionRequest(BaseModel):
        title: Optional[str] = "Untitled"
        group_id: Optional[str] = None

    @router.post("/new", status_code=201)
    async def create_new_discussion(
        payload: CreateDiscussionRequest,
        current_user: UserAuthDetails = Depends(get_current_active_user),
        db: Session = Depends(get_db)
    ):
        try:
            lc = await asyncio.to_thread(get_user_lollms_client, current_user.username)
            if not lc:
                raise HTTPException(status_code=503, detail="LLM service not available.")

            dm: LollmsDataManager = get_user_discussion_manager(current_user.username)
            if dm is None:
                raise HTTPException(status_code=500, detail="Failed to create a discussion manager.")

            title = str(payload.title or "Untitled")
            new_discussion_id = str(uuid.uuid4())

            discussion_obj: LollmsDiscussion = LollmsDiscussion.create_new(
                lollms_client=lc,
                db_manager=dm,
                id=new_discussion_id,
                user_id=current_user.username,
                strict_user_isolation=True,
                discussion_metadata={"title": title}
            )

            if discussion_obj is None:
                raise HTTPException(status_code=500, detail="Failed to create discussion object.")

            db_discussion = discussion_obj.discussion
            db_discussion.title = title

            new_branch_id = discussion_obj.get_current_branch_id()

            return {
                "id": db_discussion.id,
                "title": db_discussion.title,
                "is_starred": False,
                "discussion_id": db_discussion.id,
                "current_branch_id": new_branch_id,
                "discussion_data_zone": db_discussion.discussion_data_zone,
                "active_personality_id": db_discussion.active_personality_id,
                "active_brain_id": db_discussion.active_brain_id,
                "llm_binding_name": db_discussion.llm_binding_name,
                "llm_model_name": db_discussion.llm_model_name,
            }
        except HTTPException:
            raise
        except Exception as e:
            trace_exception(e)
            raise HTTPException(status_code=500, detail=f"Failed to create new discussion: {e}")

    @router.patch("/{discussion_id}", response_model=dict)
    async def update_discussion(
        discussion_id: str,
        title_update: DiscussionTitleUpdate,
        current_user: UserAuthDetails = Depends(get_current_active_user),
        db: Session = Depends(get_db)
    ):
        discussion_obj, _, _, _ = await get_discussion_and_owner_for_request(discussion_id, current_user, db, 'owner')
        if discussion_obj is None:
            raise HTTPException(status_code=404, detail="Discussion not found.")
        db_discussion = discussion_obj.discussion
        db_discussion.title = title_update.title
        _touch_discussion(discussion_obj)
        return {"message": f"Discussion title updated successfully."}

    @router.get("/{discussion_id}", response_model=Dict[str, Any])
    async def get_discussion(
        discussion_id: str,
        current_user: UserAuthDetails = Depends(get_current_active_user),
        db: Session = Depends(get_db)
    ):
        discussion_obj, _, _, _ = await get_discussion_and_owner_for_request(discussion_id, current_user, db)
        if discussion_obj is None:
            raise HTTPException(status_code=404, detail="Discussion not found.")

        discussion_db = discussion_obj.discussion

        if discussion_db.discussion_metadata is None:
            discussion_db.discussion_metadata = {}

        active_tasks = [
            t.to_dict() for t in task_manager.tasks
            if t.discussion_id == discussion_db.id and t.status in ['pending', 'running'] and not t.cancellation_requested
        ]

        generation_status = discussion_db.generation_status
        is_active_generation = False
        if isinstance(generation_status, dict):
            is_active_generation = generation_status.get('status', 0) == 1

        # Promote critical metadata fields to the top level of the response
        # for easier and more reliable frontend access, while keeping the
        # nested metadata object for other potential consumers.
        metadata = discussion_db.discussion_metadata or {}
        if hasattr(discussion_obj, 'metadata') and isinstance(discussion_obj.metadata, dict):
            metadata = {**metadata, **discussion_obj.metadata}
        rag_ids = metadata.get("rag_datastore_ids", [])
        tools = metadata.get("active_tools", [])

        return {
            "discussion_id": discussion_db.id,
            "title": discussion_db.title,
            "current_branch_id": discussion_obj.get_current_branch_id(),
            "discussion_data_zone": discussion_db.discussion_data_zone,
            "discussion_metadata": metadata,
            # --- PROMOTED FIELDS ---
            "rag_datastore_ids": rag_ids if isinstance(rag_ids, list) else [],
            "active_tools": tools if isinstance(tools, list) else [],
            # -----------------------
            "active_personality_id": discussion_db.active_personality_id,
            "active_brain_id": discussion_db.active_brain_id,
            "llm_binding_name": discussion_db.llm_binding_name,
            "llm_model_name": discussion_db.llm_model_name,
            "is_shared_with_default_scopes": any(
                dm.group_scopes.is_default_scope
                for dm in discussion_db.group_memberships
                if hasattr(dm.group_scopes, 'is_default_scope')
            ),
            "active_tasks": active_tasks,
            "is_active_generation": is_active_generation
        }

    def _export_title(discussion_obj) -> str:
        """Best-effort title of the discussion (wrapper shapes vary)."""
        for candidate in (
            getattr(getattr(discussion_obj, "discussion", None), "title", None),
            getattr(discussion_obj, "title", None),
        ):
            if isinstance(candidate, str) and candidate.strip():
                return candidate.strip()
        metadata = getattr(discussion_obj, "discussion_metadata", None)
        if isinstance(metadata, dict):
            title = metadata.get("title")
            if isinstance(title, str) and title.strip():
                return title.strip()
        return ""

    def _export_messages(discussion_obj):
        """Messages of the discussion's current branch, oldest first."""
        try:
            branch_tip = discussion_obj.active_branch_id
            if branch_tip is None and hasattr(discussion_obj, "get_current_branch_id"):
                branch_tip = discussion_obj.get_current_branch_id()
            if branch_tip is None:
                return []
            return list(discussion_obj.get_branch(branch_tip) or [])
        except Exception as exc:
            trace_exception(exc)
            return []

    # ------------------------------------------------------------------
    # Image scrubbing for exports
    #
    # A discussion can carry images inline (data: URIs) or in its
    # message `images` list.  Pasted into a clipboard those become tens
    # of kilobytes of base64 (or a broken `[object Object]`), so the
    # exporters replace them with a readable placeholder instead.
    # ------------------------------------------------------------------
    _export_re_cache: dict = {}

    def _image_placeholder_registry():
        if not _export_re_cache:
            import re as _re
            # `![alt](data:image/png;base64,....)` and bare data URIs.
            _export_re_cache["data"] = _re.compile(
                r"!\[(?P<alt>[^\]]*)\]\(\s*(?P<uri>data:image/[^)\s]+)\s*\)"
                r"|(?P<bare>data:image/[^\s)\"']+)"
            )
            _export_re_cache["img_tag"] = _re.compile(r"<img\b[^>]*>", _re.IGNORECASE)
        return _export_re_cache["data"], _export_re_cache["img_tag"]

    def _scrub_images_for_export(content: str) -> str:
        """Replace embedded images with a compact placeholder."""
        if not content:
            return content
        data_re, img_tag_re = _image_placeholder_registry()
        content = data_re.sub(
            lambda m: f"![{m.group('alt') or 'image'}](image)" if m.group(0).startswith("![") else "[image]",
            content,
        )
        content = img_tag_re.sub("[image]", content)
        return content

    def _export_discussion_markdown(discussion_obj, title: str) -> str:
        """Render the discussion as Markdown.

        ``lollms_client``'s Discussion exposes no export helper, so the
        document is assembled here from the active branch's messages.
        """
        lines = [f"# {title or 'Discussion'}", ""]
        for msg in _export_messages(discussion_obj):
            content = _scrub_images_for_export((getattr(msg, "content", "") or "")).strip()
            images = getattr(msg, "images", None) or []
            image_count = len(images) if isinstance(images, list) else 0
            if not content and not image_count:
                continue
            sender_type = (getattr(msg, "sender_type", "") or "").lower()
            sender = getattr(msg, "sender", "") or ""
            if sender_type == "user":
                heading = "**You**"
            elif sender_type == "assistant":
                heading = f"**{sender or 'Assistant'}**"
            else:
                heading = f"**{sender or sender_type or 'System'}**"
            lines.append(f"### {heading}")
            lines.append("")
            if content:
                lines.append(content)
            if image_count:
                if content:
                    lines.append("")
                lines.append(", ".join(["[image]"] * image_count))
            lines.append("")
        return "\n".join(lines).rstrip() + "\n"

    def _export_discussion_latex(discussion_obj, title: str) -> str:
        """Render the discussion as a minimal LaTeX document."""
        def _escape(text: str) -> str:
            for char, repl in (
                ("\\", r"\textbackslash{}"),
                ("&", r"\&"),
                ("%", r"\%"),
                ("$", r"\$"),
                ("#", r"\#"),
                ("_", r"\_"),
                ("{", r"\{"),
                ("}", r"\}"),
                ("~", r"\textasciitilde{}"),
                ("^", r"\textasciicircum{}"),
            ):
                text = text.replace(char, repl)
            return text

        parts = [
            r"\documentclass{article}",
            r"\usepackage[utf8]{inputenc}",
            r"\begin{document}",
            r"\section*{" + _escape(title or "Discussion") + "}",
        ]
        for msg in _export_messages(discussion_obj):
            content = _scrub_images_for_export((getattr(msg, "content", "") or "")).strip()
            if not content:
                continue
            sender_type = (getattr(msg, "sender_type", "") or "").lower()
            sender = getattr(msg, "sender", "") or ""
            if sender_type == "user":
                heading = "You"
            elif sender_type == "assistant":
                heading = sender or "Assistant"
            else:
                heading = sender or sender_type or "System"
            parts.append(r"\subsection*{" + _escape(heading) + "}")
            parts.append(_escape(content))
            parts.append("")
        parts.append(r"\end{document}")
        return "\n".join(parts) + "\n"

    @router.get("/{discussion_id}/export_markdown", status_code=200)
    async def export_discussion_markdown(
        discussion_id: str,
        current_user: UserAuthDetails = Depends(get_current_active_user),
        db: Session = Depends(get_db)
    ):
        """
        Exports the current active branch of the discussion as a Markdown string.
        """
        discussion_obj, _, _, _ = await get_discussion_and_owner_for_request(discussion_id, current_user, db)
        if discussion_obj is None:
            raise HTTPException(status_code=404, detail="Discussion not found.")
        markdown_content = _export_discussion_markdown(discussion_obj, _export_title(discussion_obj))

        return {"markdown": markdown_content}

    @router.get("/{discussion_id}/export_latex", status_code=200)
    async def export_discussion_latex(
        discussion_id: str,
        current_user: UserAuthDetails = Depends(get_current_active_user),
        db: Session = Depends(get_db)
    ):
        """
        Exports the current active branch of the discussion as a LaTeX string.
        """
        discussion_obj, _, _, _ = await get_discussion_and_owner_for_request(discussion_id, current_user, db)
        if discussion_obj is None:
            raise HTTPException(status_code=404, detail="Discussion not found.")
        latex_content = _export_discussion_latex(discussion_obj, _export_title(discussion_obj))

        return {"latex": latex_content}

    @router.post("/{discussion_id}/switch_branch/{branch_id}")
    async def switch_branch(
        discussion_id: str,
        branch_id: str,
        current_user: UserAuthDetails = Depends(get_current_active_user),
        db: Session = Depends(get_db)
    ):
        discussion_obj, _, _, _ = await get_discussion_and_owner_for_request(discussion_id, current_user, db, 'interact')
        if discussion_obj is None:
            raise HTTPException(status_code=404, detail="Discussion not found.")
        discussion_obj.switch_to_branch(branch_id)
        _touch_discussion(discussion_obj)
        return {"message": "Switched branch successfully"}

    class DiscussionToolsUpdate(BaseModel):
        tools: List[str]

    @router.put("/{discussion_id}/tools")
    async def update_discussion_tools(
        discussion_id: str,
        payload: DiscussionToolsUpdate,
        current_user: UserAuthDetails = Depends(get_current_active_user),
        db: Session = Depends(get_db)
    ):
        discussion_obj, _, _, _ = await get_discussion_and_owner_for_request(discussion_id, current_user, db, 'interact')
        if discussion_obj is None:
            raise HTTPException(status_code=404, detail="Discussion not found.")
        discussion_obj.set_metadata_item('active_tools', payload.tools)
        if hasattr(discussion_obj, 'discussion') and discussion_obj.discussion:
            meta = dict(getattr(discussion_obj.discussion, 'discussion_metadata', {}) or {})
            meta['active_tools'] = list(payload.tools)
            discussion_obj.discussion.discussion_metadata = meta
        _touch_discussion(discussion_obj)
        return {"message": "Discussion tools updated successfully", "active_tools": payload.tools}

    @router.delete("/{discussion_id}", status_code=200)
    async def delete_discussion_endpoint(
        discussion_id: str,
        current_user: UserAuthDetails = Depends(get_current_active_user),
        db: Session = Depends(get_db)
    ):
        discussion_obj, _, _, _ = await get_discussion_and_owner_for_request(discussion_id, current_user, db, 'owner')
        if discussion_obj is None:
            raise HTTPException(status_code=404, detail="Discussion not found.")
        try:
            discussion_obj.delete_discussion()
            return {"message": f"Discussion deleted successfully."}
        except HTTPException:
            raise
        except Exception as e:
            trace_exception(e)
            raise HTTPException(status_code=500, detail=f"Failed to delete discussion: {e}")

    @router.post("/{discussion_id}/fork_compress", status_code=201)
    async def fork_and_compress_discussion(
        discussion_id: str,
        current_user: UserAuthDetails = Depends(get_current_active_user),
        db: Session = Depends(get_db)
    ):
        ASCIIColors.info(f"Fork & Compress requested for discussion {discussion_id} by {current_user.username}")

        source_discussion_obj, _, _, _ = await get_discussion_and_owner_for_request(
            discussion_id, current_user, db, 'owner'
        )
        if source_discussion_obj is None:
            raise HTTPException(status_code=404, detail="Source discussion not found.")

        messages = source_discussion_obj.get_all_messages_flat()
        if not messages or len(messages) < 2:
            raise HTTPException(status_code=400, detail="Not enough content to compress")

        transcript_lines = []
        for msg in messages:
            sender = "User" if msg.sender_type == "user" else "Assistant"
            content = msg.content[:5000] if msg.content else ""
            transcript_lines.append(f"{sender}: {content}")

        full_transcript = "\n\n".join(transcript_lines)
        if len(full_transcript) > 100000:
            full_transcript = full_transcript[:100000] + "\n\n[... content truncated ...]"

        compression_prompt = (
            "You are an expert conversation summarizer. Compress the following discussion "
            "into a comprehensive summary that will serve as context for continuing the work.\n\n"
            "INSTRUCTIONS:\n"
            "- Summarize key topics, decisions, and completed work\n"
            "- Preserve technical details, file names, and specific requirements\n"
            "- Note pending tasks and next steps\n"
            "- Write in first person from the user's perspective\n\n"
            "DISCUSSION TRANSCRIPT:\n"
            f"{full_transcript}\n\n"
            "COMPRESSED SUMMARY (as a message from the user):"
        )

        lc = await asyncio.to_thread(get_user_lollms_client, current_user.username)
        if not lc:
            raise HTTPException(status_code=503, detail="LLM service not available for this user.")

        summary_response: str = await asyncio.to_thread(
            lambda: lc.generate_text(
                compression_prompt,
                max_new_tokens=2000,
                temperature=0.3,
            )
        )

        if not summary_response or not summary_response.strip():
            raise HTTPException(status_code=500, detail="Failed to generate summary")

        summary_content: str = summary_response.strip()

        source_discussion = source_discussion_obj
        source_title = (source_discussion.metadata or {}).get('title', getattr(source_discussion, 'title', ''))
        new_title = f"[Compressed] {source_title}" if source_title else "Compressed Discussion"

        dm: LollmsDataManager = get_user_discussion_manager(current_user.username)
        if dm is None:
            raise HTTPException(status_code=500, detail="Failed to create a discussion manager.")

        new_discussion_id = str(uuid.uuid4())

        new_discussion_obj: Optional[LollmsDiscussion] = LollmsDiscussion.create_new(
            lollms_client=lc,
            db_manager=dm,
            id=new_discussion_id,
            user_id=current_user.username,
            strict_user_isolation=True,
            discussion_metadata={"title": new_title}
        )

        if new_discussion_obj is None:
            raise HTTPException(status_code=500, detail="Failed to create new discussion for fork.")

        db_discussion = new_discussion_obj
    
        # Safely copy attributes that may not exist on the DB object
        config_attrs = [
            'discussion_data_zone',
            'active_personality_id',
            'active_brain_id',
            'llm_binding_name',
            'llm_model_name',
            'tti_binding_name',
            'tti_model_name',
            'active_skills'
        ]
    
        for attr in config_attrs:
            try:
                source_val = getattr(source_discussion, attr, None)
                target_val = getattr(db_discussion, attr, None)
                if source_val is not None and target_val is not None:
                    setattr(db_discussion, attr, source_val)
            except Exception:
                # Attribute does not exist on the DB object, skip it
                pass

        # Copy metadata dictionary safely
        try:
            source_meta = source_discussion.metadata or {}
            target_meta = db_discussion.metadata or {}
            if isinstance(target_meta, dict) and isinstance(source_meta, dict):
                target_meta.update(source_meta)
        except Exception:
            pass

        # Set title via metadata (the reliable way based on previous fix)
        try:
            if hasattr(db_discussion, 'set_metadata_item'):
                db_discussion.set_metadata_item('title', new_title)
        except Exception:
            pass

        user_msg = new_discussion_obj.add_message(
            sender=current_user.username,
            content=summary_content,
            sender_type="user"
        )

        if user_msg is None:
            raise HTTPException(status_code=500, detail="Failed to add summary message to new discussion.")

        acknowledgment_content = (
            "I acknowledge receipt of the summarized context. I understand the work done so far "
            "and I'm ready to continue from this compressed state.\n\n"
            "Key points registered:\n"
            "- The summary above captures our previous discussion\n"
            "- All relevant artefacts and data zones have been preserved\n"
            "- Context is now optimized for efficient continuation\n\n"
            "How would you like to proceed?"
        )

        active_personality_id = getattr(source_discussion, 'active_personality_id', None)
        assistant_sender = f"Personality {active_personality_id}" if active_personality_id else "assistant"

        new_discussion_obj.add_message(
            sender=assistant_sender,
            content=acknowledgment_content,
            parent_id=user_msg.id,
            sender_type="assistant"
        )

        _touch_discussion(new_discussion_obj)

        ASCIIColors.success(f"Created compressed fork {new_discussion_obj.id} from {discussion_id}")

        return {
            "id": new_discussion_obj.id,
            "title": new_title,
            "message": "Discussion forked and compressed successfully"
        }
