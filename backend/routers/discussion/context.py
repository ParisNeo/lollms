
# backend/routers/discussion/context.py
import json
import shutil
import time
import uuid
import threading
import asyncio
import base64
from datetime import datetime
from functools import partial
from pathlib import Path
from typing import AsyncGenerator, Dict, List, Optional, Any, Tuple

from fastapi import APIRouter, Depends, Form, HTTPException, Query, status
from fastapi.responses import PlainTextResponse

from fastapi.encoders import jsonable_encoder
from sqlalchemy.orm import Session
from ascii_colors import trace_exception, ASCIIColors

from backend.db import get_db
from backend.db.models.user import User as DBUser, UserMessageGrade, UserStarredDiscussion
from backend.db.models.personality import Personality as DBPersonality
from backend.db.models.discussion import SharedDiscussionLink as DBSharedDiscussionLink
from backend.discussion import get_user_discussion, get_user_discussion_manager
from backend.models import UserAuthDetails, ContextStatusResponse, DiscussionInfo, MessageOutput, DiscussionBranchSwitchRequest, DiscussionTitleUpdate, ManualMessageCreate, MessageGradeUpdate, MessageUpdateWithImages
from backend.session import get_current_active_user, get_current_db_user_from_token, get_safe_store_instance, get_user_discussion_assets_path, get_user_lollms_client, get_user_temp_uploads_path, user_sessions
from backend.config import SERVER_CONFIG
from backend.ws_manager import manager
from .helpers import get_discussion_and_owner_for_request
from lollms_client import MSG_TYPE, LollmsPersonality
from backend.routers.discussion.helpers import get_discussion_and_owner_for_request

CONTEXT_STATUS_FALLBACK_SIZE = 32000

# Short-TTL cache for `get_context_status()`.
#
# Computing the status tokenises every zone (discussion + user + personality +
# memory + artefacts) AND mirrors the prompt chat() would assemble (personality
# base prompt + skills context + tool grammar). That is tens of milliseconds of
# pure CPU per call, and the UI calls this endpoint **every time a discussion is
# opened/re-selected**. The answer only changes when the discussion state
# changes, so cache it and validate with a cheap signature.
_CONTEXT_STATUS_CACHE_TTL_S = 20.0
_context_status_cache: Dict[str, Tuple[float, tuple, Dict[str, Any]]] = {}


def _context_status_signature(discussion: Any, model_profile: Optional[str], personality_id: Any) -> tuple:
    """Cheap fingerprint of everything get_context_status() reads."""
    zone = getattr(discussion, "discussion_data_zone", None) or ""
    personality_zone = getattr(discussion, "personality_data_zone", None) or ""
    memory = getattr(discussion, "memory", None) or ""
    messages = getattr(discussion, "messages", None) or []
    # (id, length) pairs: cheap to compute and detect message creation/edits.
    msg_fp = tuple((getattr(m, "id", None), len(getattr(m, "content", "") or "")) for m in messages)
    # `discussion.artefacts` is an ArtefactManager (not an iterable); use its
    # `list_artefacts()` accessor, which returns a list of dicts.
    art_fp = ()
    try:
        art_manager = getattr(discussion, "artefacts", None)
        if art_manager is not None:
            if hasattr(art_manager, "list_artefacts"):
                artefacts = art_manager.list_artefacts() or []
            elif isinstance(art_manager, (list, tuple)):
                artefacts = art_manager
            else:
                artefacts = []
            art_fp = tuple(
                (
                    a.get("title") if isinstance(a, dict) else getattr(a, "title", None),
                    a.get("version") if isinstance(a, dict) else getattr(a, "version", None),
                )
                for a in artefacts
            )
    except Exception:
        art_fp = ()
    return (
        model_profile,
        personality_id,
        len(zone),
        len(personality_zone),
        len(memory),
        msg_fp,
        art_fp,
    )


def _resolve_active_model_profile(lc: Any, discussion: Any) -> Optional[str]:
    """Return the model-profile alias the discussion will actually run against.

    lollms_client's ``get_context_status(model=...)`` expects a profile alias
    (resolved against ``llm_model_profiles_registry``) or a raw model name; it
    then honours that profile's ``forced_context_size`` before falling back to
    the binding probe. We therefore never guess the window ourselves — we only
    identify WHICH profile is active and let the library resolve the window.
    """
    profile = getattr(discussion, "model_profile_name", None)
    if profile:
        return str(profile)
    if lc is None:
        return None
    active = getattr(lc, "active_model_profile", None) or getattr(lc, "model_profile", None)
    if active:
        return str(active)
    return None


def _resolve_active_personality(discussion: Any, db: Session) -> Optional[Any]:
    """Return the LollmsPersonality the discussion will assemble chat() from.

    ``get_context_status(personality=...)`` mirrors the chat() composition for
    that persona (base prompt + skills context + tool grammar) so a fresh
    discussion reports an accurate system zone instead of a near-empty one.
    """
    personality = getattr(discussion, "personality", None)
    if personality is not None:
        return personality
    personality_id = getattr(discussion, "personality_id", None)
    if not personality_id:
        return None
    try:
        row = db.query(DBPersonality).filter(DBPersonality.id == personality_id).first()
    except Exception as e:
        trace_exception(e)
        return None
    if row is None:
        return None
    return row.to_lollms_personality() if hasattr(row, "to_lollms_personality") else row


def build_context_router(router: APIRouter):
    @router.get("/{discussion_id}/context_status", response_model=ContextStatusResponse)
    async def get_discussion_context_status(
        discussion_id: str,
        current_user: DBUser = Depends(get_current_db_user_from_token),
        db: Session = Depends(get_db)
    ):
        """
        Retrieves context status.

        The token budget and per-zone accounting come exclusively from
        lollms_client's ``LollmsDiscussion.get_context_status()``. We pass the
        ACTIVE model profile and the ACTIVE personality so the library resolves
        the real context window and mirrors the prompt chat() would assemble;
        no part of this endpoint re-estimates tokens or re-resolves the window.
        """
        discussion, _, _, _ = await get_discussion_and_owner_for_request(discussion_id, current_user, db)
        if not discussion:
            raise HTTPException(status_code=404, detail="Discussion not found")

        try:
            if not getattr(discussion, 'lollms_client', None):
                try:
                    discussion.lollms_client = get_user_lollms_client(current_user.username)
                except Exception:
                    pass

            lc = getattr(discussion, 'lollms_client', None)
            model_profile = _resolve_active_model_profile(lc, discussion)
            personality = _resolve_active_personality(discussion, db)

            signature = _context_status_signature(
                discussion, model_profile, getattr(discussion, "personality_id", None)
            )
            now = time.monotonic()
            cached = _context_status_cache.get(discussion_id)
            if cached and cached[0] > now and cached[1] == signature:
                return cached[2]

            status = discussion.get_context_status(
                model=model_profile,
                personality=personality,
            )
            if isinstance(status, dict):
                _context_status_cache[discussion_id] = (
                    now + _CONTEXT_STATUS_CACHE_TTL_S,
                    signature,
                    status,
                )
                # Bound the cache so it cannot grow without limit.
                if len(_context_status_cache) > 256:
                    _context_status_cache.clear()


            # get_context_status always resolves a real window (profile
            # forced_context_size -> binding probe -> default). Only guard
            # against a pathological non-positive value, never re-resolve here.
            if isinstance(status, dict):
                max_tokens = status.get("max_tokens")
                if not isinstance(max_tokens, int) or max_tokens <= 1:
                    fallback = CONTEXT_STATUS_FALLBACK_SIZE
                    status["max_tokens"] = fallback
                    cur = status.get("current_tokens", 0) or 0
                    status["percent"] = (cur / fallback) * 100
            return status

        except Exception as e:
            trace_exception(e)
            return ContextStatusResponse(
                current_tokens=0,
                max_tokens=CONTEXT_STATUS_FALLBACK_SIZE,
                zones={},
            )

    @router.get("/{discussion_id}/generation_status")
    async def get_discussion_generation_status(
        discussion_id: str,
        current_user: DBUser = Depends(get_current_db_user_from_token),
        db: Session = Depends(get_db)
    ):
        """Returns whether a background generation is actively running for this discussion."""
        user_session = user_sessions.get(current_user.username, {})
        active_controls = user_session.get("active_generation_control", {})
        is_generating = discussion_id in active_controls and not active_controls[discussion_id].is_set()
        return {"discussion_id": discussion_id, "is_generating": is_generating}


    @router.get("/{discussion_id}/export_context", response_class=PlainTextResponse)
    async def export_discussion_context(
        discussion_id: str,
        current_user: DBUser = Depends(get_current_db_user_from_token),
        db: Session = Depends(get_db)
    ):
        # Exports might need the client for tokenization/formatting, but we try best effort.
        user_model_full = current_user.lollms_model_name
        binding_alias = None
        if user_model_full and '/' in user_model_full:
            binding_alias, _ = user_model_full.split('/', 1)

        lc = None
        try:
            lc = get_user_lollms_client(current_user.username, binding_alias)
        except Exception:
            pass

        discussion_obj = get_user_discussion(current_user.username, discussion_id, lollms_client=lc)
        if not discussion_obj:
            raise HTTPException(status_code=404, detail="Discussion not found.")

        try:
            context_string = discussion_obj.export("markdown")
            if isinstance(context_string, str):
                return PlainTextResponse(content=context_string)
            else:
                return PlainTextResponse(content="Error exporting context.")
        except Exception as e:
            trace_exception(e)
            raise HTTPException(status_code=500, detail=f"Failed to export discussion context: {e}")
