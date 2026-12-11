
# backend/routers/character_studio.py
"""
Character Studio backend.

A *character* is a LollmsDiscussion tagged with ``character_project_kind`` in
its metadata so it carries its own workspace and artefacts and stays OUT of the
chat sidebar (the chat list skips any discussion carrying that tag).

Each character folder keeps a **library of generated images grouped by slot**:

* ``fullbody``   -> full-body standing reference (primary comic reference)
* ``closeup``    -> head-and-shoulders portrait (used for detail shots)
* ``pose``       -> dynamic pose sheets
* ``turnaround`` -> front/side/back turnaround sheet
* ``asset3d``    -> technical 3D asset reference sheet
* ``tile``       -> game tile / sprite

The slot -> image-id mapping lives in the discussion metadata under
``character_project_settings`` (key ``assets``) so it survives restarts. Pixels
are produced through the existing image-studio endpoints; this module only
handles the textual/structural ingredients and the slot bookkeeping.

Comic Studio imports characters through a dedicated endpoint (see
``backend/routers/comic_studio.py::import_characters``) which copies each
character's slot assets into the comic project's cast.
"""
import json
import uuid
from pathlib import Path
from typing import Any, Dict, List

from fastapi import APIRouter, Depends, Form, HTTPException
from pydantic import BaseModel, Field
from ascii_colors import trace_exception
from sqlalchemy.orm import Session

from backend.db import get_db
from backend.db.models.image import UserImage
from backend.discussion import get_user_discussion
from backend.discussion_manager import get_user_discussion_manager
from backend.models import UserAuthDetails
from backend.session import (
    get_current_active_user,
    get_user_discussion_assets_path,
)

character_studio_router = APIRouter(
    prefix="/api/character-studio",
    tags=["Character Studio"],
    dependencies=[Depends(get_current_active_user)]
)

# Metadata key that marks a discussion as a character folder.
PROJECT_KIND_KEY = "character_project_kind"
PROJECT_SETTINGS_KEY = "character_project_settings"

# Canonical asset slots. Order matters: it is used as a fallback priority when
# the comic composer picks "the best image" for a character on a page.
ASSET_SLOTS: List[str] = ["fullbody", "turnaround", "closeup", "pose", "asset3d", "tile"]
DEFAULT_ASSETS: Dict[str, List[str]] = {slot: [] for slot in ASSET_SLOTS}


# --------------------------------------------------------------------------- #
# Pydantic models
# --------------------------------------------------------------------------- #
class ProjectStatePayload(BaseModel):
    title: str | None = None
    settings: Dict[str, Any] | None = None


class CharacterAssetsPayload(BaseModel):
    """Slot -> ordered image-id list. Missing slots keep their current value."""
    assets: Dict[str, List[str]] = Field(default_factory=dict)


class SlotTogglePayload(BaseModel):
    slot: str
    image_id: str


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #
def _project_public(discussion) -> Dict[str, Any]:
    """Light view model consumed by the sidebar project list."""
    metadata = discussion.metadata or {}
    return {
        "id": discussion.id,
        "title": metadata.get("title") or f"Character {discussion.id[:8]}",
        "created_at": discussion.created_at.isoformat() if discussion.created_at else None,
        "updated_at": discussion.updated_at.isoformat() if discussion.updated_at else None,
    }


def _ensure_discussion_workspace(username: str, discussion, project_id: str) -> None:
    """
    Guarantee a character project has its own dedicated workspace.

    Projects created before workspace isolation existed (or whose workspace
    failed to set at creation) are lazily repointed here so every character
    works inside ``<discussion_assets>/<project_id>``. Idempotent and
    non-fatal: a failure only logs and leaves the discussion on its default
    workspace.
    """
    try:
        workspace_root = get_user_discussion_assets_path(username) / project_id
        target = str(workspace_root.resolve())
        current = discussion.get_workspace_data_path()
        if current and Path(current).resolve() == Path(target):
            return
        discussion.set_workspace_path(target)
        discussion.commit()
    except Exception as exc:
        trace_exception(exc)


def _load_project(
    username: str,
    project_id: str,
    db: Session | None = None,
    owner_user_id: int | None = None,
):
    """
    Load a discussion and guarantee it is a fully-migrated character folder.

    Every character endpoint funnels through here so legacy projects self-heal
    the moment they are accessed:

    * the project is repointed at its dedicated ``<discussion_assets>/<id>``
      workspace (``_ensure_discussion_workspace``), and
    * any untagged slot image is tagged with the character's discussion id so
      it stops leaking into the global Image Studio gallery
      (``_tag_slot_images_with_discussion``).
    """
    discussion = get_user_discussion(username, project_id, create_if_missing=False)
    if not discussion:
        raise HTTPException(status_code=404, detail="Character folder not found.")
    if (discussion.metadata or {}).get(PROJECT_KIND_KEY) != "character":
        raise HTTPException(status_code=400, detail="Not a character folder.")
    _ensure_discussion_workspace(username, discussion, project_id)
    if db is not None and owner_user_id is not None:
        _tag_slot_images_with_discussion(
            db, owner_user_id, project_id, _read_settings(discussion)["assets"]
        )
    return discussion


def _normalize_assets(raw: Any) -> Dict[str, List[str]]:
    """Return a fully-populated slot -> [ids] dict from arbitrary stored data."""
    assets = {slot: [] for slot in ASSET_SLOTS}
    if not isinstance(raw, dict):
        return assets
    for slot in ASSET_SLOTS:
        values = raw.get(slot)
        if isinstance(values, list):
            assets[slot] = [str(v) for v in values if str(v).strip()]
    return assets


def _read_settings(discussion) -> Dict[str, Any]:
    settings = (discussion.metadata or {}).get(PROJECT_SETTINGS_KEY)
    settings = settings if isinstance(settings, dict) else {}
    return {
        "name": settings.get("name") or "",
        "description": settings.get("description") or "",
        "style": settings.get("style") or "painterly",
        "assets": _normalize_assets(settings.get("assets")),
    }


def _build_bundle(discussion) -> Dict[str, Any]:
    metadata = discussion.metadata or {}
    settings = _read_settings(discussion)
    return {
        "id": discussion.id,
        "title": metadata.get("title") or settings["name"] or f"Character {discussion.id[:8]}",
        "name": settings["name"],
        "description": settings["description"],
        "style": settings["style"],
        "assets": settings["assets"],
        "created_at": discussion.created_at.isoformat() if discussion.created_at else None,
        "updated_at": discussion.updated_at.isoformat() if discussion.updated_at else None,
    }


def _tag_slot_images_with_discussion(
    db: Session,
    owner_user_id: int,
    discussion_id: str,
    assets: Dict[str, List[str]],
) -> None:
    """
    Self-heal: attach a character's slot images to its discussion workspace.

    Images generated *before* discussion-scoped storage existed carry a NULL
    ``discussion_id`` and would otherwise keep showing in the global Image
    Studio gallery. Whenever a character is opened, its slot image ids are
    tagged with the owning discussion so they no longer leak into the gallery.
    Only untagged rows are touched (idempotent, never re-homes other images).
    """
    slot_ids = {img_id for ids in assets.values() for img_id in ids if img_id}
    if not slot_ids:
        return
    try:
        untagged = (
            db.query(UserImage)
            .filter(
                UserImage.id.in_(slot_ids),
                UserImage.owner_user_id == owner_user_id,
                UserImage.discussion_id == None,
            )
            .all()
        )
        if not untagged:
            return
        for image in untagged:
            image.discussion_id = discussion_id
        db.commit()
    except Exception as exc:
        db.rollback()
        trace_exception(exc)


# --------------------------------------------------------------------------- #
# Project CRUD
# --------------------------------------------------------------------------- #
@character_studio_router.get("/projects", response_model=List[Dict[str, Any]])
async def list_projects(current_user: UserAuthDetails = Depends(get_current_active_user)):
    """List every character folder owned by the user (tagged discussions)."""
    projects: List[Dict[str, Any]] = []
    try:
        dm = get_user_discussion_manager(current_user.username)

        metadata_by_id: Dict[str, Any] = {}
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

        for row in dm.list_discussions() or []:
            if not isinstance(row, dict):
                continue
            d_id = row.get("id")
            meta = metadata_by_id.get(d_id)
            if not isinstance(meta, dict):
                continue
            if meta.get(PROJECT_KIND_KEY) != "character":
                continue
            settings = meta.get(PROJECT_SETTINGS_KEY)
            settings = settings if isinstance(settings, dict) else {}
            assets = _normalize_assets(settings.get("assets"))
            asset_count = sum(len(v) for v in assets.values())
            projects.append({
                "id": d_id,
                "title": meta.get("title") or settings.get("name") or f"Character {str(d_id)[:8]}",
                "style": settings.get("style") or "painterly",
                "asset_count": asset_count,
                "created_at": str(row.get("created_at")) if row.get("created_at") else None,
                "updated_at": str(row.get("updated_at")) if row.get("updated_at") else None,
            })
    except Exception as e:
        trace_exception(e)
        return []
    return projects


@character_studio_router.post("/projects", response_model=Dict[str, Any], status_code=201)
async def create_project(
    title: str = Form(default="New Character"),
    current_user: UserAuthDetails = Depends(get_current_active_user),
):
    """Create a new character folder backed by a tagged discussion."""
    discussion_id = str(uuid.uuid4())
    try:
        discussion = get_user_discussion(
            current_user.username, discussion_id, create_if_missing=True
        )
    except Exception as e:
        trace_exception(e)
        raise HTTPException(status_code=500, detail=f"Failed to create character folder: {e}")
    if not discussion:
        raise HTTPException(status_code=500, detail="Failed to create character folder.")

    # Give the character project its own dedicated workspace so every generated
    # asset lives inside this discussion's workspace (files + artefacts) rather
    # than only in the global user-images pool.
    try:
        workspace_root = get_user_discussion_assets_path(current_user.username) / discussion_id
        discussion.set_workspace_path(str(workspace_root))
    except Exception as exc:
        trace_exception(exc)

    clean_title = (title or "New Character").strip() or "New Character"
    discussion.set_metadata_item("title", clean_title)
    discussion.set_metadata_item(PROJECT_KIND_KEY, "character")
    discussion.set_metadata_item(PROJECT_SETTINGS_KEY, {
        "name": clean_title,
        "description": "",
        "style": "painterly",
        "assets": {slot: [] for slot in ASSET_SLOTS},
    })
    try:
        discussion.commit()
    except Exception:
        pass
    return _build_bundle(discussion)


@character_studio_router.delete("/projects/{project_id}", status_code=200)
async def delete_project(
    project_id: str,
    current_user: UserAuthDetails = Depends(get_current_active_user),
):
    """Delete a character folder discussion and its on-disk assets."""
    import shutil

    try:
        dm = get_user_discussion_manager(current_user.username)
        if not dm.discussion_exists(project_id):
            raise HTTPException(status_code=404, detail="Character folder not found.")
        dm.delete_discussion(project_id)
    except HTTPException:
        raise
    except Exception as e:
        trace_exception(e)
        raise HTTPException(status_code=500, detail=f"Failed to delete character folder: {e}")

    assets_path = get_user_discussion_assets_path(current_user.username) / project_id
    if assets_path.exists() and assets_path.is_dir():
        shutil.rmtree(assets_path, ignore_errors=True)
    return {"message": f"Character folder '{project_id}' deleted."}


@character_studio_router.get("/projects/{project_id}", response_model=Dict[str, Any])
async def get_project_bundle(
    project_id: str,
    current_user: UserAuthDetails = Depends(get_current_active_user),
    db: Session = Depends(get_db),
):
    """Return everything the workspace needs to resume a character in one call."""
    discussion = _load_project(current_user.username, project_id, db, current_user.id)
    return _build_bundle(discussion)


@character_studio_router.put("/projects/{project_id}/state", response_model=Dict[str, Any])
async def save_project_state(
    project_id: str,
    payload: ProjectStatePayload,
    current_user: UserAuthDetails = Depends(get_current_active_user),
    db: Session = Depends(get_db),
):
    """Persist character meta (name / description / style) and slot assets."""
    discussion = _load_project(current_user.username, project_id, db, current_user.id)

    existing = _read_settings(discussion)
    if payload.title is not None:
        clean = (payload.title or "").strip()
        discussion.set_metadata_item("title", clean or "New Character")
        existing["name"] = clean or existing["name"]

    if payload.settings is not None:
        for key in ("name", "description", "style"):
            if key in payload.settings and payload.settings[key] is not None:
                existing[key] = payload.settings[key]
        if "assets" in payload.settings:
            merged_assets = dict(existing["assets"])
            incoming = _normalize_assets(payload.settings["assets"])
            for slot, ids in incoming.items():
                merged_assets[slot] = ids
            existing["assets"] = merged_assets

    discussion.set_metadata_item(PROJECT_SETTINGS_KEY, existing)
    try:
        discussion.commit()
    except Exception:
        pass

    return {"message": "Saved.", **_build_bundle(discussion)}


@character_studio_router.post("/projects/{project_id}/assets/toggle", response_model=Dict[str, Any])
async def toggle_slot_asset(
    project_id: str,
    payload: SlotTogglePayload,
    current_user: UserAuthDetails = Depends(get_current_active_user),
    db: Session = Depends(get_db),
):
    """Add or remove one image id from a slot (idempotent toggle)."""
    if payload.slot not in ASSET_SLOTS:
        raise HTTPException(status_code=400, detail=f"Unknown slot '{payload.slot}'.")

    discussion = _load_project(current_user.username, project_id, db, current_user.id)
    settings = _read_settings(discussion)
    slot_ids = settings["assets"].get(payload.slot, [])

    if payload.image_id in slot_ids:
        slot_ids = [i for i in slot_ids if i != payload.image_id]
    else:
        slot_ids = slot_ids + [payload.image_id]
    settings["assets"][payload.slot] = slot_ids

    discussion.set_metadata_item(PROJECT_SETTINGS_KEY, settings)
    try:
        discussion.commit()
    except Exception:
        pass
    return {"message": "Slot updated.", "assets": settings["assets"]}
