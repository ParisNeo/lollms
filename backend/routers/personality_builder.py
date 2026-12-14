
"""HTTP surface for the Personality Builder agent.

These endpoints let the Persona Studio (or any client) drive the builder's
folder operations on a target personality without re-implementing file I/O.
Every mutation goes through ``backend.personality_builder`` -> the path-safe
``personality_assets`` CRUD and the shared manifest writers, so the same ACL and
traversal guarantees apply as the manual studio.

Routes are declared under ``/api/personalities/builder``.
"""

from __future__ import annotations

import json
import logging
import uuid
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy.orm import Session

from backend import personality_builder, personality_assets
from backend.db import get_db
from backend.db.models.user import User as DBUser
from backend.personalities import resolve_handbag_path
from backend.session import get_current_db_user_from_token
from ascii_colors import trace_exception

logger = logging.getLogger(__name__)

# NOTE: this prefix is RELATIVE. The router is included into
# ``personalities_router`` (which already carries ``/api/personalities``); giving
# it the absolute ``/api/personalities/builder`` here would double the prefix to
# ``/api/personalities/api/personalities/builder/...`` and make every builder
# route unreachable (FastAPI answers 405 because a dynamic parent route matches
# the path shape without the POST method).
personality_builder_router = APIRouter(
    prefix="/builder", tags=["Personality Builder"]
)


# ---------------------------------------------------------------------------
# Request models
# ---------------------------------------------------------------------------

class SoulWriteRequest(BaseModel):
    scope: str = "personal"
    handbag_name: str
    owner_id: Optional[int] = None
    content: str


class ManifestUpdateRequest(BaseModel):
    scope: str = "personal"
    handbag_name: str
    owner_id: Optional[int] = None
    display_name: Optional[str] = None
    description: Optional[str] = None
    author: Optional[str] = None
    category: Optional[str] = None
    extra_knowledge_bases: Optional[List[Any]] = None


class AssetCreateRequest(BaseModel):
    scope: str = "personal"
    handbag_name: str
    owner_id: Optional[int] = None
    name: str
    content: Optional[str] = None


class AssetFileWriteRequest(BaseModel):
    scope: str = "personal"
    handbag_name: str
    owner_id: Optional[int] = None
    kind: str
    name: str
    path: str
    content: str


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _resolve_readable(scope: str, handbag_name: str, owner_id: Optional[int],
                      db_user: DBUser, db: Session):
    """Resolve a handbag the caller may READ (any scope the ACL permits)."""
    path = resolve_handbag_path(scope, handbag_name, db_user,
                                owner_id=owner_id, db=db)
    if path is None or not path.is_dir():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND,
                            detail="Personality not found or access denied")
    return path


def _resolve_writable(scope: str, handbag_name: str, db_user: DBUser,
                      db: Session):
    """Resolve a handbag the caller may WRITE (personal=own, global=admin)."""
    from backend.routers.personalities import _studio_write_path
    return _studio_write_path(scope, handbag_name, db_user, db)


# ---------------------------------------------------------------------------
# Builder persona bootstrap
# ---------------------------------------------------------------------------

@personality_builder_router.post("/ensure", status_code=status.HTTP_200_OK)
def ensure_builder(
    db_user: DBUser = Depends(get_current_db_user_from_token),
):
    """Seed (idempotently) the global Personality Builder persona.

    Returns its handbag name/scope so the client can open it in the studio or
    start a chat with it. Available to any authenticated user; the builder is a
    global (shared, read-only) personality.
    """
    try:
        path = personality_builder.ensure_builder_handbag()
    except Exception as exc:
        trace_exception(exc)
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                            detail=f"Could not seed the builder persona: {exc}")
    return {
        "handbag_name": path.name,
        "scope": "global",
        "name": "Personality Builder",
        "created": True,
    }


# ---------------------------------------------------------------------------
# Per-personality builder discussion
# ---------------------------------------------------------------------------

@personality_builder_router.post("/discussion", status_code=status.HTTP_200_OK)
def ensure_builder_discussion(
    scope: str,
    handbag_name: str,
    owner_id: Optional[int] = None,
    db_user: DBUser = Depends(get_current_db_user_from_token),
    db: Session = Depends(get_db),
):
    """Find or create the ONE dedicated builder discussion for a personality.

    The companion chat must operate on a discussion that is *bound* to the
    personality being edited. This endpoint guarantees a single, stable
    discussion per (scope, owner, handbag) triple by tagging its metadata with
    ``personality_builder_target`` and ``personality_builder_kind`` (the latter
    removes it from the normal chat discussion list). Calling it repeatedly is
    safe: an existing bound discussion is reused.

    Returns the discussion id plus the resolved target so the client can select
    it and send prompts against it.
    """
    from backend.discussion import get_user_discussion, get_user_discussion_manager
    from backend.personality_builder_workspace import (
        BUILDER_KIND_METADATA_KEY,
        BUILDER_KIND_VALUE,
        BUILDER_TARGET_METADATA_KEY,
    )

    # Access control: only let the caller bind a discussion to a handbag they
    # can actually READ. (Write permissions are enforced later, per tool call.)
    path = _resolve_readable(scope, handbag_name, owner_id, db_user, db)

    target = {
        "scope": scope,
        "handbag_name": path.name,
        "owner_id": owner_id,
    }

    username = db_user.username
    dm = get_user_discussion_manager(username)

    existing_id = _find_bound_builder_discussion(dm, target)
    if existing_id:
        discussion_obj = get_user_discussion(username, existing_id, create_if_missing=False)
        if discussion_obj is not None:
            # Self-heal any metadata drift (e.g. a handbag moved scope).
            discussion_obj.set_metadata_item(BUILDER_TARGET_METADATA_KEY, target)
            discussion_obj.set_metadata_item(BUILDER_KIND_METADATA_KEY, BUILDER_KIND_VALUE)
            discussion_obj.commit()
            return {
                "discussion_id": existing_id,
                "created": False,
                "target": target,
                "title": (discussion_obj.metadata or {}).get("title") or "Personality Builder",
            }

    new_id = str(uuid.uuid4())
    discussion_obj = get_user_discussion(username, new_id, create_if_missing=True)
    if discussion_obj is None:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                            detail="Could not create the builder discussion.")

    display = path.name
    try:
        detail = personality_builder.describe_personality(path)
        display = detail.get("name") or display
    except Exception:
        pass

    title = f"Builder · {display}"
    discussion_obj.set_metadata_item("title", title)
    discussion_obj.set_metadata_item(BUILDER_TARGET_METADATA_KEY, target)
    discussion_obj.set_metadata_item(BUILDER_KIND_METADATA_KEY, BUILDER_KIND_VALUE)
    discussion_obj.commit()

    return {
        "discussion_id": new_id,
        "created": True,
        "target": target,
        "title": title,
    }


def _find_bound_builder_discussion(dm, target: Dict[str, Any]) -> Optional[str]:
    """Scan discussions for one bound to (scope, owner, handbag).

    Uses a single metadata-only query so this stays cheap even for users with
    hundreds of discussions. Returns the most recently updated match or None.
    """
    from backend.personality_builder_workspace import BUILDER_TARGET_METADATA_KEY

    want_scope = target.get("scope")
    want_name = target.get("handbag_name")
    want_owner = target.get("owner_id")

    try:
        with dm.get_session() as session_:
            rows = session_.query(
                dm.DiscussionModel.id,
                dm.DiscussionModel.discussion_metadata,
                dm.DiscussionModel.updated_at,
            ).all()
    except Exception as exc:  # pragma: no cover - defensive
        trace_exception(exc)
        return None

    best_id: Optional[str] = None
    best_ts = None
    for disc_id, raw_meta, updated_at in rows:
        meta = raw_meta
        if isinstance(meta, str):
            try:
                meta = json.loads(meta)
            except Exception:
                continue
        if not isinstance(meta, dict):
            continue
        bound = meta.get(BUILDER_TARGET_METADATA_KEY)
        if not isinstance(bound, dict):
            continue
        if bound.get("scope") != want_scope:
            continue
        if bound.get("handbag_name") != want_name:
            continue
        bound_owner = bound.get("owner_id")
        if (bound_owner if bound_owner is not None else None) != want_owner:
            continue
        if best_id is None or (updated_at and (best_ts is None or updated_at > best_ts)):
            best_id = disc_id
            best_ts = updated_at
    return best_id


# ---------------------------------------------------------------------------
# Inspection
# ---------------------------------------------------------------------------

@personality_builder_router.get("/describe")
def describe_personality(
    scope: str,
    handbag_name: str,
    owner_id: Optional[int] = None,
    db_user: DBUser = Depends(get_current_db_user_from_token),
    db: Session = Depends(get_db),
):
    """Compact, LLM-friendly summary of a personality: metadata + file tree.

    This is the builder agent's "look before you edit" primitive.
    """
    path = _resolve_readable(scope, handbag_name, owner_id, db_user, db)
    try:
        return personality_builder.describe_personality(path)
    except Exception as exc:
        trace_exception(exc)
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                            detail=f"Could not describe personality: {exc}")


@personality_builder_router.get("/soul")
def read_soul(
    scope: str,
    handbag_name: str,
    owner_id: Optional[int] = None,
    db_user: DBUser = Depends(get_current_db_user_from_token),
    db: Session = Depends(get_db),
):
    """Return the personality's SOUL.md (its system prompt)."""
    path = _resolve_readable(scope, handbag_name, owner_id, db_user, db)
    return {
        "handbag_name": path.name,
        "content": personality_builder.read_soul(path),
    }


# ---------------------------------------------------------------------------
# Mutations (writable scopes only)
# ---------------------------------------------------------------------------

@personality_builder_router.put("/soul")
def write_soul(
    payload: SoulWriteRequest,
    db_user: DBUser = Depends(get_current_db_user_from_token),
    db: Session = Depends(get_db),
):
    """Write the personality's SOUL.md (system prompt)."""
    path = _resolve_writable(payload.scope, payload.handbag_name, db_user, db)
    try:
        personality_builder.write_soul(path, payload.content)
    except Exception as exc:
        trace_exception(exc)
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST,
                            detail=f"Could not write soul: {exc}")
    return {"handbag_name": path.name, "updated": True}


@personality_builder_router.put("/manifest")
def update_manifest(
    payload: ManifestUpdateRequest,
    db_user: DBUser = Depends(get_current_db_user_from_token),
    db: Session = Depends(get_db),
):
    """Update handbag.yaml metadata fields."""
    path = _resolve_writable(payload.scope, payload.handbag_name, db_user, db)
    try:
        manifest = personality_builder.update_manifest(
            path,
            display_name=payload.display_name,
            description=payload.description,
            author=payload.author,
            category=payload.category,
            extra_knowledge_bases=payload.extra_knowledge_bases,
        )
    except Exception as exc:
        trace_exception(exc)
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST,
                            detail=f"Could not update manifest: {exc}")
    return {"handbag_name": path.name, "manifest": manifest}


@personality_builder_router.post("/assets", status_code=status.HTTP_201_CREATED)
def create_asset(
    payload: AssetCreateRequest,
    db_user: DBUser = Depends(get_current_db_user_from_token),
    db: Session = Depends(get_db),
):
    """Create a skill or toolset bundle on the personality.

    ``kind`` is inferred by the client via the dedicated create endpoints below;
    this generic entry defaults to a skill. Provided for completeness.
    """
    path = _resolve_writable(payload.scope, payload.handbag_name, db_user, db)
    try:
        result = personality_builder.create_skill(path, payload.name, payload.content)
    except personality_assets.AssetError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    return {"handbag_name": path.name, **result}


@personality_builder_router.post("/skills", status_code=status.HTTP_201_CREATED)
def create_skill(
    payload: AssetCreateRequest,
    db_user: DBUser = Depends(get_current_db_user_from_token),
    db: Session = Depends(get_db),
):
    """Create a ``skills/<slug>/SKILL.md`` bundle."""
    path = _resolve_writable(payload.scope, payload.handbag_name, db_user, db)
    try:
        result = personality_builder.create_skill(path, payload.name, payload.content)
    except personality_assets.AssetError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    return {"handbag_name": path.name, **result}


@personality_builder_router.post("/tools", status_code=status.HTTP_201_CREATED)
def create_toolset(
    payload: AssetCreateRequest,
    db_user: DBUser = Depends(get_current_db_user_from_token),
    db: Session = Depends(get_db),
):
    """Create a ``tools/<slug>/TOOLS.py`` bundle (admin-only via writer path)."""
    from backend.routers.personalities import _enforce_tools_admin, _enforce_capability
    path = _resolve_writable(payload.scope, payload.handbag_name, db_user, db)
    _enforce_tools_admin("personality_tools_editable", db_user)
    _enforce_capability(
        "personality_tools_editable",
        "Editing personality tools is disabled by the administrator.",
    )
    try:
        result = personality_builder.create_toolset(path, payload.name, payload.content)
    except personality_assets.AssetError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    return {"handbag_name": path.name, **result}


@personality_builder_router.put("/asset-file")
def write_asset_file(
    payload: AssetFileWriteRequest,
    db_user: DBUser = Depends(get_current_db_user_from_token),
    db: Session = Depends(get_db),
):
    """Create/overwrite a text file inside a skill or toolset bundle."""
    from backend.routers.personalities import (
        _enforce_tools_admin, _enforce_capability, _validate_asset_kind,
    )
    _validate_asset_kind(payload.kind)
    path = _resolve_writable(payload.scope, payload.handbag_name, db_user, db)
    if payload.kind == "tools":
        _enforce_tools_admin("personality_tools_editable", db_user)
        _enforce_capability(
            "personality_tools_editable",
            "Editing personality tools is disabled by the administrator.",
        )
    else:
        _enforce_capability(
            "personality_skills_editable",
            "Editing personality skills is disabled by the administrator.",
        )
    try:
        result = personality_builder.write_bundle_file(
            path, payload.kind, payload.name, payload.path, payload.content
        )
    except personality_assets.AssetError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    return {"handbag_name": path.name, **result}


@personality_builder_router.delete("/assets/{kind}/{name}")
def delete_asset(
    kind: str,
    name: str,
    scope: str = "personal",
    handbag_name: str = "",
    db_user: DBUser = Depends(get_current_db_user_from_token),
    db: Session = Depends(get_db),
):
    """Delete an entire skill/toolset bundle."""
    from backend.routers.personalities import (
        _enforce_tools_admin, _enforce_capability, _validate_asset_kind,
    )
    _validate_asset_kind(kind)
    path = _resolve_writable(scope, handbag_name, db_user, db)
    if kind == "tools":
        _enforce_tools_admin("personality_tools_editable", db_user)
        _enforce_capability(
            "personality_tools_editable",
            "Editing personality tools is disabled by the administrator.",
        )
    else:
        _enforce_capability(
            "personality_skills_editable",
            "Editing personality skills is disabled by the administrator.",
        )
    try:
        result = personality_builder.delete_bundle(path, kind, name)
    except personality_assets.AssetError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
    return {"handbag_name": path.name, **result}