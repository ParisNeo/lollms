# backend/routers/discussion/__init__.py
# Standard Library Imports
import base64
import io
import json
import re
import shutil
import uuid
from datetime import datetime
from typing import Dict, List, Optional
import threading

# Third-Party Imports
import fitz  # PyMuPDF
from fastapi import (
    APIRouter, BackgroundTasks, Depends, HTTPException, Query)
from sqlalchemy.orm import Session
from ascii_colors import trace_exception

# Local Application Imports
from backend.db import get_db
from backend.db.models.user import (User as DBUser, UserMessageGrade,
                                     UserStarredDiscussion)
from backend.discussion import get_user_discussion
from backend.discussion_manager import get_user_discussion_manager
from backend.models import (UserAuthDetails, DiscussionBranchSwitchRequest,
                            DiscussionInfo, DiscussionTitleUpdate, MessageOutput,
                            UserPublic, DiscussionToolsUpdate)
from backend.models.discussion import DiscussionGroupUpdatePayload, DiscussionCreate
from backend.db.models.discussion_group import DiscussionGroup as DBDiscussionGroup
from backend.session import (get_current_active_user,
                             get_user_discussion_assets_path,
                             get_user_lollms_client
                            )
from backend.ws_manager import manager
from backend.routers.discussion.artefacts import build_artefacts_router
from backend.routers.discussion.context import build_context_router
from backend.routers.discussion.data_zone import build_datazone_router
from backend.routers.discussion.message import build_message_router
from backend.routers.discussion.rag import build_rag_router
from backend.generation.llm import build_llm_generation_router
from backend.generation.tti import build_tti_generation_router
from backend.generation.tts import build_tts_router
from backend.generation.stt import build_stt_router
from backend.routers.discussion.sharing import build_discussion_sharing_router
from backend.routers.discussion.utils import build_utils_router
from backend.db.models.discussion import SharedDiscussionLink
from backend.personalities import get_active_personality, resolve_handbag_path, load_personality_from_handbag
from .helpers import get_discussion_and_owner_for_request


def build_discussion_personality(db: Session, db_user: DBUser, payload_ref=None):
    """Resolve the active personality for a discussion session.

    Priority: explicit request payload (scope, handbag_name, owner_id) ->
    stored user preference -> first personal handbag -> first global handbag.
    Falls back to None (chat loop treats it as the NullPersonality contract);
    never raises, never crashes the chat loop.
    """
    if payload_ref:
        scope = getattr(payload_ref, "scope", None) or payload_ref.get("scope")
        name = getattr(payload_ref, "handbag_name", None) or payload_ref.get("handbag_name")
        owner_id = getattr(payload_ref, "owner_id", None) or payload_ref.get("owner_id")
        if scope and name:
            path = resolve_handbag_path(scope, name, db_user, owner_id=owner_id, db=db)
            if path is not None:
                personality = load_personality_from_handbag(
                    path,
                    user_id=getattr(db_user, "username", None) or str(getattr(db_user, "id", "") or ""),
                    strict_user_isolation=True,
                )


                if personality is not None:
                    return personality
            trace_exception(RuntimeError(
                f"Invalid personality reference {scope}/{name} (owner={owner_id}); "
                "falling back to default."))
    return get_active_personality(db_user, db)

_EPOCH_SENTINEL = datetime(1970, 1, 1)

def _coerce_dt(value) -> datetime:
    """Coerce a value into a naive UTC datetime. NULL/invalid -> 1970-01-01 sentinel."""
    if isinstance(value, datetime):
        return value.replace(tzinfo=None) if value.tzinfo is not None else value
    if isinstance(value, str) and value.strip():
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
            return parsed.replace(tzinfo=None) if parsed.tzinfo is not None else parsed
        except Exception:
            return _EPOCH_SENTINEL
    return _EPOCH_SENTINEL

def _serialize_discussion_summary(row: dict, *, title: Optional[str] = None,
                                  is_starred: bool = False,
                                  permission_level: Optional[str] = None,
                                  group_id: Optional[str] = None,
                                  has_artefacts: Optional[bool] = None) -> DiscussionInfo:
    """Build a DiscussionInfo summary from a raw list_discussions() row, coercing timestamps."""
    if not isinstance(row, dict):
        row = {}
    raw_meta = row.get('discussion_metadata') or row.get('metadata') or {}
    if isinstance(raw_meta, str):
        try:
            raw_meta = json.loads(raw_meta)
        except Exception:
            raw_meta = {}
    if not isinstance(raw_meta, dict):
        raw_meta = {}

    created = _coerce_dt(row.get('created_at'))
    if created == _EPOCH_SENTINEL:
        created = datetime.utcnow()
    updated = _coerce_dt(row.get('updated_at'))
    if updated == _EPOCH_SENTINEL:
        updated = created

    resolved_title = title or raw_meta.get('title') or row.get('title') or f"Discussion {str(row.get('id', ''))[:8]}"
    resolved_group = group_id if group_id is not None else raw_meta.get('group_id')
    resolved_has_art = has_artefacts if has_artefacts is not None else bool(raw_meta.get('has_artefacts', False))

    # `discussion_metadata` can carry the full `_artefacts` payload (tens of MB
    # of artefact content per discussion). The list endpoint must never ship
    # that: the UI only needs `has_artefacts` (already a top-level field) and the
    # small metadata keys. Strip the heavy payload from the list response.
    slim_meta = {k: v for k, v in raw_meta.items() if k not in ("_artefacts",)}

    return DiscussionInfo(
        id=row.get('id'),
        title=resolved_title,
        is_starred=is_starred,
        rag_datastore_ids=raw_meta.get('rag_datastore_ids'),
        active_tools=raw_meta.get('active_tools', []) or [],
        created_at=created,
        updated_at=updated,
        last_activity_at=updated,
        discussion_metadata=slim_meta,
        active_branch_id=row.get('active_branch_id'),
        group_id=resolved_group,
        permission_level=permission_level,
        has_artefacts=resolved_has_art,
    )

def _touch_discussion(discussion) -> None:
    """Bump updated_at via touch()+commit(). Never raises."""
    if discussion is None:
        return
    try:
        if hasattr(discussion, 'touch'):
            discussion.touch()
        if hasattr(discussion, 'commit'):
            discussion.commit()
    except Exception as e:
        trace_exception(e)

def build_discussions_router():
    # safe_store is needed for RAG callbacks
    router = APIRouter(prefix="/api/discussions", tags=["Discussions"])

    # import 
    build_artefacts_router(router)
    build_context_router(router)
    build_datazone_router(router)
    build_rag_router(router)
    build_message_router(router)
    build_llm_generation_router(router)
    build_tti_generation_router(router)
    build_tts_router(router)
    build_stt_router(router)
    build_discussion_sharing_router(router)
    build_utils_router(router)

    @router.get("", response_model=List[DiscussionInfo])
    async def list_all_discussions(current_user: UserAuthDetails = Depends(get_current_active_user), db: Session = Depends(get_db)) -> List[DiscussionInfo]:
        """
        Retrieves high-level metadata for conversation listings.
        Optimized to bypass LollmsDiscussion ORM instantiation and full message history
        queries, reducing database roundtrips during frontend startup.
        """
        try:
            username = current_user.username
            db_user = db.query(DBUser).filter(DBUser.username == username).first()
            if not db_user:
                return []
            dm = get_user_discussion_manager(username)

            # `LollmsDataManager.list_discussions()` reads AND JSON-decodes the whole
            # `discussion_metadata` column for every row. That column can hold the
            # full `_artefacts` payload (tens of MB per discussion; 133 MB in a real
            # account here), so the call cost ~1 s per listing. Project only the
            # summary columns we use; the small metadata keys are fetched below with
            # SQL `json_extract`.
            with dm.get_session() as s_list:
                discussions_from_db = [
                    {
                        "id": row.id,
                        "created_at": row.created_at,
                        "updated_at": row.updated_at,
                        "active_branch_id": row.active_branch_id,
                    }
                    for row in s_list.query(
                        dm.DiscussionModel.id,
                        dm.DiscussionModel.created_at,
                        dm.DiscussionModel.updated_at,
                        dm.DiscussionModel.active_branch_id,
                    ).order_by(
                        dm.DiscussionModel.updated_at.is_(None),
                        dm.DiscussionModel.updated_at.desc(),
                    ).all()
                ]
            starred_ids = {star.discussion_id for star in db.query(UserStarredDiscussion.discussion_id).filter(UserStarredDiscussion.user_id == db_user.id).all()}
            owned_shared_ids = {row[0] for row in db.query(SharedDiscussionLink.discussion_id).filter(SharedDiscussionLink.owner_user_id == db_user.id).distinct().all()}

            # `LollmsDataManager.list_discussions()` intentionally omits the raw
            # `discussion_metadata` column (it only returns summary columns). We
            # therefore read the metadata keys we actually use. The column can hold
            # the full `_artefacts` payload (tens of MB per discussion), so read it
            # with SQL `json_extract` when available: only the small keys cross into
            # Python instead of the whole blob (which cost ~1 s per call here).
            metadata_by_id: Dict[str, dict] = {}
            _META_KEYS = (
                "title", "group_id", "has_artefacts",
                "rag_datastore_ids", "active_tools",
                "voice_project_kind", "comic_project_kind",
                "character_project_kind", "app_project_kind",
                "personality_builder_kind",
            )
            try:
                with dm.get_session() as s_meta:
                    proj = [dm.DiscussionModel.id] + [
                        db.func.json_extract(dm.DiscussionModel.discussion_metadata, f"$.{key}")
                        .label(key)
                        for key in _META_KEYS
                    ]
                    for row in s_meta.query(*proj).all():
                        metadata_by_id[row[0]] = {
                            key: row[idx]
                            for idx, key in enumerate(_META_KEYS, start=1)
                            if row[idx] is not None
                        }
            except Exception:
                # JSON1 unavailable (or the metadata is not valid JSON for a row):
                # fall back to the previous full read so behaviour is unchanged.
                try:
                    with dm.get_session() as s_meta:
                        for d_id, raw_meta in s_meta.query(
                            dm.DiscussionModel.id,
                            dm.DiscussionModel.discussion_metadata,
                        ).all():
                            if isinstance(raw_meta, str):
                                try:
                                    raw_meta = json.loads(raw_meta)
                                except Exception:
                                    raw_meta = {}
                            metadata_by_id[d_id] = raw_meta if isinstance(raw_meta, dict) else {}
                except Exception as meta_err:
                    print(f"Warning: loading discussion metadata: {meta_err}")

            def _parse_meta(d_entry):
                if isinstance(d_entry, dict):
                    d_id = d_entry.get('id')
                    if d_id is not None and d_id in metadata_by_id:
                        return metadata_by_id[d_id]
                    raw = d_entry.get('discussion_metadata')
                    if raw is None:
                        raw = d_entry.get('metadata')
                else:
                    raw = getattr(d_entry, 'discussion_metadata', None)
                if isinstance(raw, str):
                    try:
                        return json.loads(raw)
                    except Exception:
                        return {}
                elif isinstance(raw, dict):
                    return raw
                return {}

            def _is_placeholder_title(t):
                if not t or not isinstance(t, str):
                    return True
                s = t.strip()
                return s == "" or s == "Untitled" or s.startswith("New Discussion") or s.startswith("Discussion ")

            healed_titles = {}
            placeholder_ids = [
                d['id'] for d in discussions_from_db 
                if isinstance(d, dict) and 'id' in d and _is_placeholder_title(_parse_meta(d).get('title') or d.get('title'))
            ]

            if placeholder_ids:
                try:
                    with dm.get_session() as s_dm:
                        user_msgs = s_dm.query(
                            dm.MessageModel.discussion_id,
                            dm.MessageModel.content
                        ).filter(
                            dm.MessageModel.discussion_id.in_(placeholder_ids),
                            dm.MessageModel.sender_type == 'user'
                        ).order_by(dm.MessageModel.created_at.asc()).all()

                        first_msg_map = {}
                        for d_id, content in user_msgs:
                            if d_id not in first_msg_map and content and content.strip():
                                first_msg_map[d_id] = content.strip()

                        if first_msg_map:
                            for d_id, content in first_msg_map.items():
                                clean_line = re.sub(r'[*#_`~>\[\]()]', '', content).strip().split('\n')[0].strip()
                                if clean_line:
                                    new_title = clean_line[:40].strip() + ("..." if len(clean_line) > 40 else "")
                                    healed_titles[d_id] = new_title
                                    disc_rec = s_dm.query(dm.DiscussionModel).filter(dm.DiscussionModel.id == d_id).first()
                                    if disc_rec:
                                        meta_dict = _parse_meta({'discussion_metadata': disc_rec.discussion_metadata})
                                        meta_dict['title'] = new_title
                                        disc_rec.discussion_metadata = meta_dict
                            s_dm.commit()
                except Exception as heal_err:
                    print(f"Warning: Self-healing placeholder titles: {heal_err}")

            infos = []
            for disc_data in discussions_from_db:
                try:
                    disc_id = disc_data['id']
                    metadata = _parse_meta(disc_data)
                    # Voice-project workspaces (Text Visualizer / Meeting Memo)
                    # and comic-book projects live in their own studio spaces â€”
                    # never surface them in the standard chat discussion list.
                    if metadata.get("voice_project_kind"):
                        continue
                    if metadata.get("comic_project_kind"):
                        continue
                    if metadata.get("character_project_kind"):
                        continue
                    if metadata.get("app_project_kind"):
                        continue
                    # Personality-builder discussions are private workspaces bound
                    # to one handbag; the Studio companion owns their lifecycle.
                    if metadata.get("personality_builder_kind"):
                        continue
                    is_shared_by_me = disc_id in owned_shared_ids
                    has_art = bool(metadata.get("has_artefacts", False))

                    resolved_title = (
                        healed_titles.get(disc_id)
                        or metadata.get('title')
                        or disc_data.get('title')
                        or f"Discussion {disc_id[:8]}"
                    )

                    # `disc_data` is the summary row from `list_discussions()` and
                    # carries NO metadata column. Inject the real metadata we read
                    # above so the serializer can populate promoted fields
                    # (rag_datastore_ids, active_tools) and `discussion_metadata`.
                    info = _serialize_discussion_summary(
                        {**disc_data, 'discussion_metadata': metadata},
                        title=resolved_title,
                        is_starred=(disc_id in starred_ids),
                        permission_level="shared_by_me" if is_shared_by_me else None,
                        has_artefacts=has_art,
                    )
                    infos.append(info)
                except Exception as e:
                    trace_exception(e)

            return sorted(infos, key=lambda d: d.updated_at or _EPOCH_SENTINEL, reverse=True)
        except Exception as e:
            trace_exception(e)
            return []

    @router.put("/{discussion_id}/tools", response_model=DiscussionInfo)
    async def update_discussion_tools(
        discussion_id: str,
        update_payload: DiscussionToolsUpdate,
        current_user: UserAuthDetails = Depends(get_current_active_user),
        db: Session = Depends(get_db)
    ) -> DiscussionInfo:
        discussion_obj, _, _, _ = await get_discussion_and_owner_for_request(discussion_id, current_user, db, 'interact')
        
        discussion_obj.set_metadata_item('active_tools', update_payload.tools)
        _touch_discussion(discussion_obj)

        db_user = db.query(DBUser).filter(DBUser.username == current_user.username).one()
        is_starred = db.query(UserStarredDiscussion).filter_by(user_id=db_user.id, discussion_id=discussion_id).first() is not None
        metadata = discussion_obj.metadata or {}
        
        return DiscussionInfo(
            id=discussion_id,
            title=metadata.get('title', "Untitled"),
            is_starred=is_starred,
            rag_datastore_ids=metadata.get('rag_datastore_ids'),
            active_tools=metadata.get('active_tools', []),
            active_branch_id=discussion_obj.active_branch_id,
            created_at=discussion_obj.created_at,
            updated_at=discussion_obj.updated_at,
            last_activity_at=discussion_obj.updated_at,
            discussion_metadata=metadata,
            has_artefacts=len(discussion_obj.list_artefacts()) > 0
        )
    @router.get("/{discussion_id}/participants", response_model=List[UserPublic])
    async def get_discussion_participants(
        discussion_id: str,
        current_user: UserAuthDetails = Depends(get_current_active_user),
        db: Session = Depends(get_db)
    ):
        # Resolve through the shared access helper so a zoo (system) app's
        # studio discussion is reachable for every administrator, not only the
        # one account its project lives in.
        _, owner_username, _, owner_user = await get_discussion_and_owner_for_request(
            discussion_id, current_user, db
        )
        owner_id = owner_user.id if owner_user is not None else current_user.id

        shared_links = db.query(SharedDiscussionLink).filter(
            SharedDiscussionLink.discussion_id == discussion_id,
            SharedDiscussionLink.owner_user_id == owner_id
        ).all()

        participant_ids = {owner_id}
        for link in shared_links:
            participant_ids.add(link.shared_with_user_id)

        return db.query(DBUser).filter(DBUser.id.in_(list(participant_ids))).all()

    @router.get("/{discussion_id}", response_model=List[MessageOutput])
    async def get_messages_for_discussion(discussion_id: str, branch_id: Optional[str] = Query(None), current_user: UserAuthDetails = Depends(get_current_active_user), db: Session = Depends(get_db)) -> List[MessageOutput]:
        """
        Retrieves messages for a specific branch of a discussion.
        Calculates sibling branches across the entire discussion history for navigation.
        """
        messages_output = []
        discussion_obj, _, _, _ = await get_discussion_and_owner_for_request(discussion_id, current_user, db)
        
        if not discussion_obj:
            return messages_output

        # 1. Determine which leaf node defines the branch we are viewing
        branch_tip_to_load = branch_id or discussion_obj.active_branch_id
        
        # 2. Get the linear sequence of messages for this branch
        messages_in_branch = discussion_obj.get_branch(branch_tip_to_load)
        
        # Protective limit for browser stability
        if len(messages_in_branch) > 100:
            messages_in_branch = messages_in_branch[-100:]

        # 3. Map children for the entire discussion to detect siblings correctly
        all_messages_in_discussion = discussion_obj.get_all_messages_flat()
        children_map = {}
        for msg_obj in all_messages_in_discussion:
            if msg_obj.parent_id:
                if msg_obj.parent_id not in children_map:
                    children_map[msg_obj.parent_id] = []
                children_map[msg_obj.parent_id].append(msg_obj.id)

        # 4. Load user-specific interaction data
        db_user = db.query(DBUser).filter(DBUser.username == current_user.username).one()
        user_grades = {g.message_id: g.grade for g in db.query(UserMessageGrade).filter_by(user_id=db_user.id, discussion_id=discussion_id).all()}

        for msg in messages_in_branch:
            images_list_raw = msg.images or []
            images_list = []
            if isinstance(images_list_raw, str):
                try: images_list = json.loads(images_list_raw)
                except json.JSONDecodeError: images_list = []
            elif isinstance(images_list_raw, list):
                images_list = images_list_raw
            
            full_image_refs = []
            active_images_bools = []
            for img_data in images_list:
                raw_val = img_data
                active = True
                if isinstance(img_data, dict):
                    raw_val = img_data.get('image') or img_data.get('data') or ''
                    active = img_data.get('active', True)

                if isinstance(raw_val, str) and raw_val.strip():
                    cleaned_val = raw_val.strip()
                    if cleaned_val.startswith('data:image/') or cleaned_val.startswith('http://') or cleaned_val.startswith('https://') or cleaned_val.startswith('/api/'):
                        full_image_refs.append(cleaned_val)
                    else:
                        full_image_refs.append(f"data:image/png;base64,{cleaned_val}")
                    active_images_bools.append(active)

            msg_metadata_raw = msg.metadata
            if isinstance(msg_metadata_raw, str):
                try: msg_metadata = json.loads(msg_metadata_raw) if msg_metadata_raw else {}
                except json.JSONDecodeError: msg_metadata = {}
            else:
                msg_metadata = (msg_metadata_raw or {}).copy()

            # --- METADATA BLOAT GUARD ---
            # If RAG produced 20 huge chunks, the 'sources' list will be massive.
            # We keep the titles for the UI but clip the 'content' of each source.
            if 'sources' in msg_metadata and isinstance(msg_metadata['sources'], list):
                for src in msg_metadata['sources']:
                    if 'content' in src and isinstance(src['content'], str) and len(src['content']) > 500:
                        src['content'] = src['content'][:500] + "... [clipped for stability]"
            
            # Clip 'query_history' or internal 'events' if they are too long
            if 'query_history' in msg_metadata and len(json.dumps(msg_metadata['query_history'])) > 10000:
                msg_metadata['query_history'] = "[Too many queries to list in history]"

            # Sibling Logic: If this message's parent has more than one child, this is a branch point.
            # We provide all sibling IDs to the frontend for the navigation UI.
            msg_branches = None
            if msg.parent_id and msg.parent_id in children_map and len(children_map[msg.parent_id]) > 1:
                msg_branches = children_map[msg.parent_id]

            msg_thoughts = getattr(msg, 'thoughts', None) or msg_metadata.get('thoughts') or msg_metadata.get('reasoning_content')
            messages_output.append(
                MessageOutput(
                    id=msg.id, sender=msg.sender, sender_type=msg.sender_type, content=msg.content,
                    parent_message_id=msg.parent_id, binding_name=msg.binding_name, model_name=msg.model_name,
                    token_count=msg.tokens, sources=msg_metadata.get('sources'), events=msg_metadata.get('events'),
                    forms=msg_metadata.get('forms'),
                    image_references=full_image_refs,
                    active_images=active_images_bools,
                    user_grade=user_grades.get(msg.id, 0),
                    created_at=msg.created_at, 
                    branch_id=branch_tip_to_load, 
                    branches=msg_branches,
                    metadata=msg_metadata,
                    thoughts=msg_thoughts
                )
            )

        return messages_output

    @router.post("", response_model=DiscussionInfo, status_code=201)
    async def create_new_discussion(
        payload: Optional[DiscussionCreate] = None,
        current_user: UserAuthDetails = Depends(get_current_active_user)
    ) -> DiscussionInfo:
        username = current_user.username
        discussion_id = str(uuid.uuid4())
        discussion_obj = get_user_discussion(username, discussion_id, create_if_missing=True)
        if not discussion_obj:
            raise HTTPException(status_code=500, detail="Failed to create new discussion.")

        if payload and payload.group_id:
            discussion_obj.set_metadata_item('group_id', payload.group_id)
            discussion_obj.commit()

        metadata = discussion_obj.metadata or {}
        return DiscussionInfo(
            id=discussion_obj.id,
            title=metadata.get('title', f"New Discussion {discussion_id[:8]}"),
            is_starred=False,
            rag_datastore_ids=None,
            active_tools=[],
            active_branch_id=None,
            created_at=discussion_obj.created_at,
            updated_at=discussion_obj.updated_at,
            last_activity_at=discussion_obj.updated_at,
            discussion_metadata=metadata,
            has_artefacts=False
        )

    @router.post("/from_message", response_model=DiscussionInfo, status_code=201)
    async def create_discussion_from_message(
        payload: Dict[str, str],
        current_user: UserAuthDetails = Depends(get_current_active_user),
        db: Session = Depends(get_db)
    ):
        source_discussion_id = payload.get("source_discussion_id")
        source_message_id = payload.get("source_message_id")
        if not source_discussion_id or not source_message_id:
            raise HTTPException(status_code=400, detail="source_discussion_id and source_message_id are required.")

        username = current_user.username
        lc = get_user_lollms_client(username)

        # 1. Load source discussion
        source_discussion = get_user_discussion(username, source_discussion_id, lollms_client=lc)
        if not source_discussion:
            raise HTTPException(status_code=404, detail="Source discussion not found.")
        
        # 2. Create new discussion
        new_discussion_id = str(uuid.uuid4())
        new_discussion = get_user_discussion(username, new_discussion_id, create_if_missing=True, lollms_client=lc)
        if not new_discussion:
            raise HTTPException(status_code=500, detail="Failed to create new discussion.")

        # 3. Copy metadata and assets
        source_metadata = source_discussion.metadata or {}
        new_discussion.metadata = source_metadata.copy()
        
        # Copy artefacts
        source_artefacts = source_discussion.list_artefacts()
        for artefact in source_artefacts:
            new_discussion.add_artefact(**{k: v for k, v in artefact.items() if k not in ['is_loaded']})

        new_discussion.images = source_discussion.get_discussion_images().copy()
        
        source_assets_path = get_user_discussion_assets_path(username) / source_discussion_id
        new_assets_path = get_user_discussion_assets_path(username) / new_discussion_id
        if source_assets_path.exists():
            shutil.copytree(source_assets_path, new_assets_path)

        # 4. Add messages to the new discussion, preserving structure
        messages_to_copy = source_discussion.get_branch(source_message_id)
        if not messages_to_copy:
            raise HTTPException(status_code=404, detail="Source message not found in the discussion branch.")
            
        id_map = {}
        last_new_message_id = None
        for msg in messages_to_copy:
            new_parent_id = id_map.get(msg.parent_id) if msg.parent_id else None
            
            new_msg = new_discussion.add_message(
                sender=msg.sender,
                content=msg.content,
                sender_type=msg.sender_type,
                parent_id=new_parent_id,
                binding_name=msg.binding_name,
                model_name=msg.model_name,
                images=msg.images,
                active_images=msg.active_images,
                metadata=msg.metadata,
                created_at=msg.created_at
            )
            id_map[msg.id] = new_msg.id
            last_new_message_id = new_msg.id

        # 5. Set the active branch to the end of the copied chain
        if last_new_message_id:
            new_discussion.switch_branch(last_new_message_id)

        # 6. Auto-title if needed
        db_user = db.query(DBUser).filter(DBUser.username == username).one_or_none()
        if db_user and db_user.auto_title:
            try:
                new_discussion.lollms_client = lc # Ensure client is attached for LLM call
                new_title = new_discussion.auto_title()
            except Exception as e:
                trace_exception(e)
                new_title = f"Branched from {source_metadata.get('title', 'discussion')[:20]}..."
                new_discussion.set_metadata_item('title', new_title)
        else:
            new_title = f"Branched from {source_metadata.get('title', 'discussion')[:20]}..."
            new_discussion.set_metadata_item('title', new_title)

        new_discussion.commit()

        # 7. Return response
        discussion_images_b64 = [img['data'] for img in new_discussion.get_discussion_images()]
        active_discussion_images = [img['active'] for img in new_discussion.get_discussion_images()]

        return DiscussionInfo(
            id=new_discussion_id, title=new_discussion.metadata.get('title', "Untitled"),
            is_starred=False, rag_datastore_ids=new_discussion.metadata.get('rag_datastore_ids'),
            active_tools=new_discussion.metadata.get('active_tools', []),
            active_branch_id=new_discussion.active_branch_id, created_at=new_discussion.created_at,
            updated_at=new_discussion.updated_at,
            last_activity_at=new_discussion.updated_at, discussion_images=discussion_images_b64,
            active_discussion_images=active_discussion_images, group_id=new_discussion.metadata.get('group_id'),
            discussion_metadata=new_discussion.metadata or {},
            has_artefacts=len(new_discussion.list_artefacts()) > 0
        )

    @router.post("/{discussion_id}/clone", response_model=DiscussionInfo, status_code=201)
    async def clone_discussion(
        discussion_id: str,
        current_user: UserAuthDetails = Depends(get_current_active_user),
        db: Session = Depends(get_db)
    ) -> DiscussionInfo:
        original_discussion, _, permission_level, _ = await get_discussion_and_owner_for_request(discussion_id, current_user, db)
        
        if permission_level not in ['owner', 'interact']:
             raise HTTPException(status_code=403, detail="You need at least 'interact' permission to clone a discussion.")

        try:
            cloned_discussion = original_discussion.clone_without_messages()
            
            original_title = original_discussion.metadata.get('title', f"Discussion {discussion_id[:8]}")
            cloned_discussion.set_metadata_item('title', f"Clone of {original_title}")
            cloned_discussion.commit()

            return DiscussionInfo(
                id=cloned_discussion.id,
                title=cloned_discussion.metadata.get('title'),
                is_starred=False,
                rag_datastore_ids=cloned_discussion.metadata.get('rag_datastore_ids'),
                active_tools=cloned_discussion.metadata.get('active_tools', []),
                active_branch_id=cloned_discussion.active_branch_id,
                created_at=cloned_discussion.created_at,
                updated_at=cloned_discussion.updated_at,
                last_activity_at=cloned_discussion.updated_at,
                discussion_metadata=cloned_discussion.metadata or {},
                discussion_images=cloned_discussion.images or [],
                active_discussion_images= [img_info['active'] for img_info in cloned_discussion.images] if cloned_discussion.images else [],
                has_artefacts=len(cloned_discussion.list_artefacts()) > 0
            )
        except Exception as e:
            trace_exception(e)
            raise HTTPException(status_code=500, detail=f"Failed to clone discussion: {e}")

    @router.post("/{discussion_id}/auto-title", response_model=DiscussionInfo)
    async def generate_discussion_auto_title(discussion_id: str, current_user: UserAuthDetails = Depends(get_current_active_user), db: Session = Depends(get_db)):
        discussion_obj, _, _, _ = await get_discussion_and_owner_for_request(discussion_id, current_user, db, 'interact')

        try:
            new_title = discussion_obj.auto_title()
            if not new_title or new_title.startswith("New Discussion") or new_title.startswith("Discussion "):
                branch = discussion_obj.get_branch(discussion_obj.active_branch_id)
                first_user = next((m for m in branch if m.sender_type == 'user'), None)
                if first_user and first_user.content:
                    clean_p = re.sub(r'[*#_`~>\[\]()]', '', first_user.content).strip().split('\n')[0]
                    new_title = clean_p[:40].strip() + ("..." if len(clean_p) > 40 else "")

            if new_title:
                discussion_obj.set_metadata_item('title', new_title)
                _touch_discussion(discussion_obj)
                manager.send_personal_message_sync({
                    "type": "discussion_updated",
                    "data": {
                        "discussion_id": discussion_id,
                        "title": new_title
                    }
                }, current_user.id)
        except Exception as e:
            trace_exception(e)
            raise HTTPException(status_code=500, detail=f"Failed to generate title: {e}")

        db_user = db.query(DBUser).filter(DBUser.username == current_user.username).one()
        is_starred = db.query(UserStarredDiscussion).filter_by(user_id=db_user.id, discussion_id=discussion_id).first() is not None
        metadata = discussion_obj.metadata or {}

        return DiscussionInfo(
            id=discussion_id,
            title=new_title or metadata.get('title', "Untitled"),
            is_starred=is_starred,
            rag_datastore_ids=metadata.get('rag_datastore_ids'),
            active_tools=metadata.get('active_tools', []),
            active_branch_id=discussion_obj.active_branch_id,
            created_at=discussion_obj.created_at,
            updated_at=discussion_obj.updated_at,
            last_activity_at=discussion_obj.updated_at,
            discussion_metadata=metadata,
            has_artefacts=len(discussion_obj.list_artefacts()) > 0
        )


    @router.get("/{discussion_id}/full_tree", response_model=List[MessageOutput])
    async def get_full_discussion_tree(discussion_id: str, current_user: UserAuthDetails = Depends(get_current_active_user), db: Session = Depends(get_db)) -> List[MessageOutput]:
        discussion_obj, _, _, _ = await get_discussion_and_owner_for_request(discussion_id, current_user, db)
        all_messages_in_discussion = discussion_obj.get_all_messages_flat()
        
        children_map: Dict[Optional[str], List[str]] = {}
        for msg_obj in all_messages_in_discussion:
            parent_id = msg_obj.parent_id
            if parent_id not in children_map:
                children_map[parent_id] = []
            children_map[parent_id].append(msg_obj.id)

        messages_output = []
        db_session_for_grades = next(get_db())
        try:
            db_user = db_session_for_grades.query(DBUser).filter(DBUser.username == current_user.username).one()
            user_grades = {g.message_id: g.grade for g in db_session_for_grades.query(UserMessageGrade).filter_by(user_id=db_user.id, discussion_id=discussion_id).all()}
        finally:
            db_session_for_grades.close()


        for msg_obj in all_messages_in_discussion:
            msg_branches = None
            if msg_obj.id in children_map and len(children_map[msg_obj.id]) > 1:
                msg_branches = children_map[msg_obj.id]
                
            images_list_raw = msg_obj.images or []
            images_list = []
            if isinstance(images_list_raw, str):
                try: images_list = json.loads(images_list_raw)
                except json.JSONDecodeError: images_list = []
            elif isinstance(images_list_raw, list):
                images_list = images_list_raw
            
            full_image_refs = []
            active_images_bools = []
            for img_data in images_list:
                raw_val = img_data
                active = True
                if isinstance(img_data, dict):
                    raw_val = img_data.get('image') or img_data.get('data') or ''
                    active = img_data.get('active', True)

                if isinstance(raw_val, str) and raw_val.strip():
                    cleaned_val = raw_val.strip()
                    if cleaned_val.startswith('data:image/') or cleaned_val.startswith('http://') or cleaned_val.startswith('https://') or cleaned_val.startswith('/api/'):
                        full_image_refs.append(cleaned_val)
                    else:
                        full_image_refs.append(f"data:image/png;base64,{cleaned_val}")
                    active_images_bools.append(active)
                    
            msg_metadata_raw = msg_obj.metadata
            if isinstance(msg_metadata_raw, str):
                try: msg_metadata = json.loads(msg_metadata_raw) if msg_metadata_raw else {}
                except json.JSONDecodeError: msg_metadata = {}
            else:
                msg_metadata = msg_obj.metadata or {}


            messages_output.append(
                MessageOutput(
                    id=msg_obj.id,
                    sender=msg_obj.sender,
                    sender_type=msg_obj.sender_type,
                    content=msg_obj.content,
                    parent_message_id=msg_obj.parent_id,
                    binding_name=msg_obj.binding_name,
                    model_name=msg_obj.model_name,
                    token_count=msg_obj.tokens,
                    sources=msg_metadata.get('sources'),
                    events=msg_metadata.get('events'),
                    forms=msg_metadata.get('forms'),
                    image_references=full_image_refs,
                    active_images=active_images_bools,
                    user_grade=user_grades.get(msg_obj.id, 0),
                    created_at=msg_obj.created_at,
                    branch_id=discussion_obj.active_branch_id,
                    branches=msg_branches,
                    vision_support=True,
                    metadata=msg_metadata
                )
            )
        return messages_output

    @router.put("/{discussion_id}/active_branch", response_model=DiscussionInfo)
    async def update_discussion_active_branch(discussion_id: str, branch_request: DiscussionBranchSwitchRequest, current_user: UserAuthDetails = Depends(get_current_active_user), db: Session = Depends(get_db)) -> DiscussionInfo:
        discussion_obj, _, _, _ = await get_discussion_and_owner_for_request(discussion_id, current_user, db, 'interact')

        try:
            discussion_obj.switch_branch(branch_request.active_branch_id)
            _touch_discussion(discussion_obj)
        except ValueError as e:
            raise HTTPException(status_code=404, detail=str(e))

        db_user = db.query(DBUser).filter(DBUser.username == current_user.username).one()
        is_starred = db.query(UserStarredDiscussion).filter_by(user_id=db_user.id, discussion_id=discussion_id).first() is not None
        metadata = discussion_obj.metadata or {}
        return DiscussionInfo(
            id=discussion_id,
            title=metadata.get('title', "Untitled"),
            is_starred=is_starred,
            rag_datastore_ids=metadata.get('rag_datastore_ids'),
            active_tools=metadata.get('active_tools', []),
            active_branch_id=discussion_obj.active_branch_id,
            created_at=discussion_obj.created_at,
            updated_at=discussion_obj.updated_at,
            last_activity_at=discussion_obj.updated_at,
            discussion_metadata=metadata
        )

    @router.put("/{discussion_id}/title", response_model=DiscussionInfo)
    async def update_discussion_title(discussion_id: str, title_update: DiscussionTitleUpdate, current_user: UserAuthDetails = Depends(get_current_active_user), db: Session = Depends(get_db)):
        discussion_obj, _, _, _ = await get_discussion_and_owner_for_request(discussion_id, current_user, db, 'interact')
        discussion_obj.set_metadata_item('title', title_update.title)
        _touch_discussion(discussion_obj)

        manager.send_personal_message_sync({
            "type": "discussion_updated",
            "data": {
                "discussion_id": discussion_id,
                "title": title_update.title
            }
        }, current_user.id)

        db_user = db.query(DBUser).filter(DBUser.username == current_user.username).one()
        is_starred = db.query(UserStarredDiscussion).filter_by(user_id=db_user.id, discussion_id=discussion_id).first() is not None
        return DiscussionInfo(
            id=discussion_id,
            title=title_update.title,
            is_starred=is_starred,
            rag_datastore_ids=discussion_obj.metadata.get('rag_datastore_ids'),
            active_tools=discussion_obj.metadata.get('active_tools', []),
            active_branch_id=discussion_obj.active_branch_id,
            created_at=discussion_obj.created_at,
            updated_at=discussion_obj.updated_at,
            last_activity_at=discussion_obj.updated_at,
            discussion_metadata=discussion_obj.metadata or {},
            has_artefacts=len(discussion_obj.list_artefacts()) > 0
        )

    @router.delete("/{discussion_id}", status_code=200)
    async def delete_specific_discussion(discussion_id: str, current_user: UserAuthDetails = Depends(get_current_active_user), db: Session = Depends(get_db), background_tasks: BackgroundTasks = BackgroundTasks()):
        username = current_user.username
        dm = get_user_discussion_manager(username)
        dm.delete_discussion(discussion_id)

        assets_path = get_user_discussion_assets_path(username) / discussion_id
        if assets_path.exists() and assets_path.is_dir():
            background_tasks.add_task(shutil.rmtree, assets_path, ignore_errors=True)

        try:
            db_user = db.query(DBUser).filter(DBUser.username == username).one()
            db.query(UserStarredDiscussion).filter_by(user_id=db_user.id, discussion_id=discussion_id).delete(synchronize_session=False)
            db.query(UserMessageGrade).filter_by(user_id=db_user.id, discussion_id=discussion_id).delete(synchronize_session=False)
            db.query(SharedDiscussionLink).filter_by(discussion_id=discussion_id, owner_user_id=db_user.id).delete(synchronize_session=False)
            db.commit()
        except Exception as e:
            db.rollback()
            print(f"ERROR: Failed to delete main DB entries for discussion {discussion_id}: {e}")

        return {"message": f"Discussion '{discussion_id}' deleted successfully."}

    @router.post("/{discussion_id}/star", status_code=201, response_model=DiscussionInfo)
    async def star_discussion(discussion_id: str, current_user: UserAuthDetails = Depends(get_current_active_user), db: Session = Depends(get_db)) -> DiscussionInfo:
        discussion_obj, _, _, _ = await get_discussion_and_owner_for_request(discussion_id, current_user, db)
        db_user = db.query(DBUser).filter(DBUser.username == current_user.username).one()
        
        if not db.query(UserStarredDiscussion).filter_by(user_id=db_user.id, discussion_id=discussion_id).first():
            db.add(UserStarredDiscussion(user_id=db_user.id, discussion_id=discussion_id))
            db.commit()

        _touch_discussion(discussion_obj)

        metadata = discussion_obj.metadata or {}
        return DiscussionInfo(
            id=discussion_id,
            title=metadata.get('title', "Untitled"),
            is_starred=True,
            rag_datastore_ids=metadata.get('rag_datastore_ids'),
            active_tools=metadata.get('active_tools', []),
            active_branch_id=discussion_obj.active_branch_id,
            created_at=discussion_obj.created_at,
            updated_at=discussion_obj.updated_at,
            last_activity_at=discussion_obj.updated_at,
            discussion_metadata=metadata
        )

    @router.delete("/{discussion_id}/star", status_code=200, response_model=DiscussionInfo)
    async def unstar_discussion(discussion_id: str, current_user: UserAuthDetails = Depends(get_current_active_user), db: Session = Depends(get_db)) -> DiscussionInfo:
        discussion_obj, _, _, _ = await get_discussion_and_owner_for_request(discussion_id, current_user, db)
        db_user = db.query(DBUser).filter(DBUser.username == current_user.username).one()

        star = db.query(UserStarredDiscussion).filter_by(user_id=db_user.id, discussion_id=discussion_id).first()
        if star:
            db.delete(star)
            db.commit()

        _touch_discussion(discussion_obj)

        metadata = discussion_obj.metadata or {}
        return DiscussionInfo(
            id=discussion_id,
            title=metadata.get('title', "Untitled"),
            is_starred=False,
            rag_datastore_ids=metadata.get('rag_datastore_ids'),
            active_tools=metadata.get('active_tools', []),
            active_branch_id=discussion_obj.active_branch_id,
            created_at=discussion_obj.created_at,
            updated_at=discussion_obj.updated_at,
            last_activity_at=discussion_obj.updated_at,
            discussion_metadata=metadata
        )

    @router.put("/{discussion_id}/group", response_model=DiscussionInfo)
    async def update_discussion_group_association(
        discussion_id: str,
        payload: DiscussionGroupUpdatePayload,
        current_user: UserAuthDetails = Depends(get_current_active_user),
        db: Session = Depends(get_db)
    ):
        discussion_obj, _, _, _ = await get_discussion_and_owner_for_request(discussion_id, current_user, db, 'interact')
        
        if payload.group_id:
            group = db.query(DBDiscussionGroup).filter(
                DBDiscussionGroup.id == payload.group_id,
                DBDiscussionGroup.owner_user_id == current_user.id
            ).first()
            if not group:
                raise HTTPException(status_code=404, detail="Group not found or you do not have permission to use it.")

        discussion_obj.set_metadata_item('group_id', payload.group_id)
        _touch_discussion(discussion_obj)

        db_user = db.query(DBUser).filter(DBUser.username == current_user.username).one()
        is_starred = db.query(UserStarredDiscussion).filter_by(user_id=db_user.id, discussion_id=discussion_id).first() is not None
        metadata = discussion_obj.metadata or {}

        return DiscussionInfo(
            id=discussion_id,
            title=metadata.get('title', "Untitled"),
            is_starred=is_starred,
            group_id=payload.group_id,
            rag_datastore_ids=metadata.get('rag_datastore_ids'),
            active_tools=metadata.get('active_tools', []),
            active_branch_id=discussion_obj.active_branch_id,
            created_at=discussion_obj.created_at,
            updated_at=discussion_obj.updated_at,
            last_activity_at=discussion_obj.updated_at,
            discussion_metadata=metadata,
            has_artefacts=len(discussion_obj.list_artefacts()) > 0
        )

    return router
