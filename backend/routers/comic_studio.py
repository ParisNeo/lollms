
# backend/routers/comic_studio.py
"""
Comic Book Studio backend.

Comic books are *projects*: each project is a normal LollmsDiscussion tagged
with ``comic_project_kind`` in its metadata so it carries its own workspace and
artefacts. The tag keeps these discussions OUT of the chat sidebar (the chat
list skips any discussion carrying ``comic_project_kind``).

Everything that belongs to a project is persisted server-side so the book
survives restarts and can be resumed later:

* Book meta + story pages  -> discussion metadata ``comic_project_settings``
* Characters (built bit by bit, each carrying reference-image ids) ->
  a JSON artefact ``comic_characters.json`` stored in the discussion workspace.

Page *pixels* are produced through the existing image-studio edit endpoint:
the frontend mints a blank white page, then calls ``/api/image-studio/edit``
with ``image_ids = [blank_page, ...character_refs]`` and a composed prompt.
This module only handles the textual/structural ingredients.
"""
import base64
import io
import json
import uuid
import zipfile
from pathlib import Path
from typing import Any, Dict, List

from fastapi import APIRouter, Depends, Form, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session
from ascii_colors import trace_exception

from backend.db import get_db
from backend.db.models.image import UserImage
from backend.discussion import get_user_discussion
from backend.discussion_manager import get_user_discussion_manager
from backend.models import UserAuthDetails
from backend.session import (
    get_current_active_user,
    get_user_discussion_assets_path,
    get_user_images_path,
    get_user_lollms_client,
)
# Reuse the character folder's slot vocabulary so the two studios stay in sync.
from backend.routers.character_studio import (
    ASSET_SLOTS as CHARACTER_ASSET_SLOTS,
    PROJECT_KIND_KEY as CHARACTER_KIND_KEY,
    PROJECT_SETTINGS_KEY as CHARACTER_SETTINGS_KEY,
)


comic_studio_router = APIRouter(
    prefix="/api/comic-studio",
    tags=["Comic Studio"],
    dependencies=[Depends(get_current_active_user)]
)

# Metadata key that marks a discussion as a comic-project workspace.
PROJECT_KIND_KEY = "comic_project_kind"
PROJECT_SETTINGS_KEY = "comic_project_settings"
CHARACTERS_ARTEFACT = "comic_characters.json"
# The full comic script (screenplay-style text) is the canonical authoring
# artefact. Living in the discussion workspace as a markdown file makes it
# editable in-app, readable/updatable by the LLM, and discussable inside chats.
SCRIPT_ARTEFACT = "comic_script.md"


# --------------------------------------------------------------------------- #
# Pydantic models
# --------------------------------------------------------------------------- #
class CharacterSpec(BaseModel):
    name: str
    description: str = ""


class GenerateStoryRequest(BaseModel):
    premise: str = Field(..., min_length=1, description="Story idea / logline supplied by the user.")
    page_count: int = Field(default=6, ge=1, le=40)
    style: str = Field(default="comic", description="Visual style keyword (comic, manga, noir, ...).")
    tone: str = Field(default="", description="Optional tone / genre hint.")
    language: str = Field(default="en", description="Language code for the generated text.")
    characters: List[CharacterSpec] = Field(default_factory=list)


class ComicPageBeat(BaseModel):
    title: str
    caption: str
    dialogue: List[str]
    visual_prompt: str
    # Names of characters visible on this page (populated by split-script).
    characters: List[str] = Field(default_factory=list)


class GenerateStoryResponse(BaseModel):
    title: str
    logline: str
    characters: List[CharacterSpec]
    pages: List[ComicPageBeat]


class ComposePagePromptRequest(BaseModel):
    page_title: str = ""
    page_caption: str = ""
    dialogue: List[str] = Field(default_factory=list)
    visual_prompt: str
    style: str = "comic"
    # Project-wide comic-craft settings (panel layout, gutters, lettering,
    # speech balloons, color mode, line weight, free-text notes). When present
    # the composer renders a REAL comic page (panels + balloons + lettering)
    # instead of a single flat illustration.
    comic_style: Dict[str, Any] = Field(default_factory=dict)
    characters_in_page: List[str] = Field(default_factory=list)
    # Slot chosen for each character on this page ({name: slot}) — lets the
    # composer describe what each reference image actually shows ("close-up of
    # X", "full-body view of Y") so the TTI model blends them coherently.
    character_slots: Dict[str, str] = Field(default_factory=dict)
    # Explicit image -> character mapping for the references passed to the TTI
    # model, so the generator can "connect the dots" about which sample belongs
    # to whom (e.g. [{"image_index": 1, "character": "Kai", "slot": "fullbody"}]).
    reference_image_map: List[Dict[str, Any]] = Field(default_factory=list)


class ProjectStatePayload(BaseModel):
    title: str | None = None
    settings: Dict[str, Any] | None = None


class ScriptPayload(BaseModel):
    """Raw script text saved directly by the inline editor."""
    content: str = ""


class WriteScriptRequest(BaseModel):
    """Ask the LLM to expand a premise into a full screenplay-style script."""
    premise: str = Field(..., min_length=1, description="Story idea / logline supplied by the user.")
    tone: str = Field(default="", description="Optional tone / genre hint.")
    style: str = Field(default="comic", description="Visual style keyword (comic, manga, noir, ...).")
    page_count: int = Field(default=6, ge=1, le=40)
    language: str = Field(default="en")
    characters: List[CharacterSpec] = Field(default_factory=list)


class SplitScriptRequest(BaseModel):
    """Ask the LLM to split the CURRENT script into per-page generation beats."""
    page_count: int = Field(default=6, ge=1, le=40)
    style: str = Field(default="comic")
    language: str = Field(default="en")
    # Known cast names so the LLM tags each page with the correct characters.
    known_characters: List[str] = Field(default_factory=list)
    layout: str = Field(default="auto", description="Panel-layout preset key for the project.")


class SplitScriptResponse(BaseModel):
    pages: List[ComicPageBeat]
    characters: List[CharacterSpec] = Field(default_factory=list)


class AutoSelectCastPage(BaseModel):
    """One page's descriptive text used to decide which cast members appear."""
    title: str = ""
    caption: str = ""
    dialogue: List[str] = Field(default_factory=list)
    visual_prompt: str = ""


class AutoSelectCastRequest(BaseModel):
    """Ask the LLM which cast members appear on each page (no project needed)."""
    characters: List[str] = Field(default_factory=list, description="Available cast names.")
    pages: List[AutoSelectCastPage] = Field(default_factory=list)
    style: str = "comic"


class CharacterPayload(BaseModel):
    name: str
    description: str = ""
    ref_image_ids: List[str] = Field(default_factory=list)
    enabled: bool = True
    # When a character is imported from a Character-Studio folder these fields
    # record its provenance and per-slot asset library so the composer can pick
    # the best image for each page without re-querying the folder.
    source_character_id: str | None = None
    assets: Dict[str, List[str]] = Field(default_factory=dict)


class ImportCharacterSpec(BaseModel):
    character_id: str = Field(..., description="Character-Studio project id to import.")


class ImportCharactersRequest(BaseModel):
    characters: List[ImportCharacterSpec] = Field(default_factory=list)


class CharacterDescriptionRequest(BaseModel):
    """Ask the LLM to write or enhance a vivid visual description for a character."""
    name: str = Field(default="", description="Character name (may be empty for the LLM to invent).")
    description: str = Field(default="", description="Existing user text to enhance (empty = write fresh).")
    style: str = Field(default="comic", description="Visual style keyword.")
    story_context: str = Field(default="", description="Optional story/script excerpt for grounding.")
    instruction: str = Field(default="", description="Optional user instruction steering the rewrite (e.g. 'make it darker', 'add a scar'). Empty = default enhance.")
    language: str = Field(default="en")


# Human-readable description of what each Character-Studio asset slot depicts.
# The composer weaves these into the prompt so reference images are used
# coherently (e.g. a close-up reference shouldn't imply a full-body shot).
_SLOT_PROMPT_HINT = {
    "fullbody":   "full-body standing reference, keep exact costume and proportions",
    "turnaround": "front/side/back turnaround, keep exact design consistent",
    "closeup":    "close-up portrait reference for facial detail and likeness",
    "pose":       "dynamic pose reference, preserve character design",
    "asset3d":    "3D asset reference, keep materials and silhouette identical",
    "tile":       "sprite reference, keep palette and shapes identical",
}


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #
def _project_public(discussion) -> Dict[str, Any]:
    """Light view model consumed by the sidebar project list."""
    metadata = discussion.metadata or {}
    return {
        "id": discussion.id,
        "title": metadata.get("title") or f"Comic {discussion.id[:8]}",
        "created_at": discussion.created_at.isoformat() if discussion.created_at else None,
        "updated_at": discussion.updated_at.isoformat() if discussion.updated_at else None,
    }


def _load_project(username: str, project_id: str):
    """Load a discussion and guarantee it is a comic project. Raises 404/400."""
    discussion = get_user_discussion(username, project_id, create_if_missing=False)
    if not discussion:
        raise HTTPException(status_code=404, detail="Comic project not found.")
    if (discussion.metadata or {}).get(PROJECT_KIND_KEY) != "comic":
        raise HTTPException(status_code=400, detail="Not a comic project.")
    return discussion


def _read_characters(discussion) -> List[Dict[str, Any]]:
    """Return the characters stored in the project's JSON artefact (or [])."""
    try:
        art = discussion.artefacts.get(CHARACTERS_ARTEFACT)
        if not art:
            return []
        raw = art.get("content")
        if isinstance(raw, str) and raw.strip():
            data = json.loads(raw)
            return data if isinstance(data, list) else []
    except Exception as e:
        trace_exception(e)
    return []


def _write_characters(discussion, characters: List[Dict[str, Any]]) -> None:
    """Persist the character list to the JSON artefact (create or update)."""
    content = json.dumps(characters, ensure_ascii=False, indent=2)
    existing = None
    try:
        existing = discussion.artefacts.get(CHARACTERS_ARTEFACT)
    except Exception:
        existing = None
    if existing:
        discussion.artefacts.update_artefact(CHARACTERS_ARTEFACT, new_content=content)
    else:
        discussion.add_artefact(
            CHARACTERS_ARTEFACT,
            content,
            author="comic-studio",
            active=False,
            artefact_type="document",
        )


def _read_script(discussion) -> str:
    """Return the full comic script text stored in the workspace artefact."""
    try:
        art = discussion.artefacts.get(SCRIPT_ARTEFACT)
        if not art:
            return ""
        raw = art.get("content")
        return raw if isinstance(raw, str) else ""
    except Exception as e:
        trace_exception(e)
    return ""


def _write_script(discussion, content: str) -> None:
    """Persist the full comic script to the markdown artefact (create or update)."""
    text = content if isinstance(content, str) else ""
    existing = None
    try:
        existing = discussion.artefacts.get(SCRIPT_ARTEFACT)
    except Exception:
        existing = None
    if existing:
        discussion.artefacts.update_artefact(SCRIPT_ARTEFACT, new_content=text)
    else:
        discussion.add_artefact(
            SCRIPT_ARTEFACT,
            text,
            author="comic-studio",
            active=False,
            artefact_type="document",
        )


# --------------------------------------------------------------------------- #
# Project CRUD
# --------------------------------------------------------------------------- #
@comic_studio_router.get("/projects", response_model=List[Dict[str, Any]])
async def list_projects(current_user: UserAuthDetails = Depends(get_current_active_user)):
    """List every comic-book project owned by the user (tagged discussions)."""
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
            if meta.get(PROJECT_KIND_KEY) != "comic":
                continue
            settings = meta.get(PROJECT_SETTINGS_KEY)
            projects.append({
                "id": d_id,
                "title": meta.get("title") or f"Comic {str(d_id)[:8]}",
                "settings": settings if isinstance(settings, dict) else {},
                "created_at": str(row.get("created_at")) if row.get("created_at") else None,
                "updated_at": str(row.get("updated_at")) if row.get("updated_at") else None,
            })
    except Exception as e:
        trace_exception(e)
        return []
    return projects


@comic_studio_router.post("/projects", response_model=Dict[str, Any], status_code=201)
async def create_project(
    title: str = Form(default="Comic Book"),
    current_user: UserAuthDetails = Depends(get_current_active_user),
):
    """Create a new comic-book project backed by a tagged discussion."""
    discussion_id = str(uuid.uuid4())
    try:
        discussion = get_user_discussion(
            current_user.username, discussion_id, create_if_missing=True
        )
    except Exception as e:
        trace_exception(e)
        raise HTTPException(status_code=500, detail=f"Failed to create comic project: {e}")
    if not discussion:
        raise HTTPException(status_code=500, detail="Failed to create comic project.")

    clean_title = (title or "Comic Book").strip() or "Comic Book"
    discussion.set_metadata_item("title", clean_title)
    discussion.set_metadata_item(PROJECT_KIND_KEY, "comic")
    try:
        discussion.commit()
    except Exception:
        pass
    return _project_public(discussion)


@comic_studio_router.delete("/projects/{project_id}", status_code=200)
async def delete_project(
    project_id: str,
    current_user: UserAuthDetails = Depends(get_current_active_user),
):
    """Delete a comic project discussion and its on-disk assets."""
    import shutil

    try:
        dm = get_user_discussion_manager(current_user.username)
        if not dm.discussion_exists(project_id):
            raise HTTPException(status_code=404, detail="Comic project not found.")
        dm.delete_discussion(project_id)
    except HTTPException:
        raise
    except Exception as e:
        trace_exception(e)
        raise HTTPException(status_code=500, detail=f"Failed to delete comic project: {e}")

    assets_path = get_user_discussion_assets_path(current_user.username) / project_id
    if assets_path.exists() and assets_path.is_dir():
        shutil.rmtree(assets_path, ignore_errors=True)
    return {"message": f"Comic project '{project_id}' deleted."}


# --------------------------------------------------------------------------- #
# Project bundle (settings + pages + characters)
# --------------------------------------------------------------------------- #
@comic_studio_router.get("/projects/{project_id}", response_model=Dict[str, Any])
async def get_project_bundle(
    project_id: str,
    current_user: UserAuthDetails = Depends(get_current_active_user),
):
    """Return everything the workspace needs to resume a project in one call."""
    discussion = _load_project(current_user.username, project_id)
    metadata = discussion.metadata or {}
    settings = metadata.get(PROJECT_SETTINGS_KEY)
    settings = settings if isinstance(settings, dict) else {}
    return {
        "id": discussion.id,
        "title": metadata.get("title") or f"Comic {discussion.id[:8]}",
        "settings": settings,
        "characters": _read_characters(discussion),
        "script": _read_script(discussion),
    }


@comic_studio_router.put("/projects/{project_id}/state", response_model=Dict[str, Any])
async def save_project_state(
    project_id: str,
    payload: ProjectStatePayload,
    current_user: UserAuthDetails = Depends(get_current_active_user),
):
    """Persist book meta + story pages (the non-character authoring state)."""
    discussion = _load_project(current_user.username, project_id)

    if payload.title is not None:
        discussion.set_metadata_item("title", (payload.title or "Comic Book").strip() or "Comic Book")

    if payload.settings is not None:
        existing = (discussion.metadata or {}).get(PROJECT_SETTINGS_KEY)
        merged = dict(existing) if isinstance(existing, dict) else {}
        merged.update(payload.settings)
        discussion.set_metadata_item(PROJECT_SETTINGS_KEY, merged)

    try:
        discussion.commit()
    except Exception:
        pass

    metadata = discussion.metadata or {}
    return {
        "message": "Saved.",
        "settings": metadata.get(PROJECT_SETTINGS_KEY) or {},
    }


# --------------------------------------------------------------------------- #
# Characters (stored as one JSON artefact, mutated bit by bit)
# --------------------------------------------------------------------------- #
@comic_studio_router.put("/projects/{project_id}/characters", response_model=Dict[str, Any])
async def replace_characters(
    project_id: str,
    characters: List[CharacterPayload],
    current_user: UserAuthDetails = Depends(get_current_active_user),
):
    """Replace the whole character list (used after add/edit/remove/reference changes)."""
    discussion = _load_project(current_user.username, project_id)
    stored = [c.model_dump() for c in characters]
    try:
        _write_characters(discussion, stored)
        discussion.commit()
    except Exception as e:
        trace_exception(e)
        raise HTTPException(status_code=500, detail=f"Failed to save characters: {e}")
    return {"message": "Characters saved.", "characters": stored}


# --------------------------------------------------------------------------- #
# Character import (from Character Studio folders)
# --------------------------------------------------------------------------- #
def _read_character_folder(username: str, character_id: str) -> Dict[str, Any]:
    """Load a Character-Studio folder and return its name/description/style/assets."""
    discussion = get_user_discussion(username, character_id, create_if_missing=False)
    if not discussion:
        raise HTTPException(status_code=404, detail=f"Character folder '{character_id}' not found.")
    metadata = discussion.metadata or {}
    if metadata.get(CHARACTER_KIND_KEY) != "character":
        raise HTTPException(status_code=400, detail=f"Discussion '{character_id}' is not a character folder.")
    settings = metadata.get(CHARACTER_SETTINGS_KEY)
    settings = settings if isinstance(settings, dict) else {}
    raw_assets = settings.get("assets") if isinstance(settings.get("assets"), dict) else {}
    assets: Dict[str, List[str]] = {slot: [] for slot in CHARACTER_ASSET_SLOTS}
    for slot in CHARACTER_ASSET_SLOTS:
        ids = raw_assets.get(slot)
        if isinstance(ids, list):
            assets[slot] = [str(i) for i in ids if str(i).strip()]
    return {
        "name": settings.get("name") or metadata.get("title") or "Character",
        "description": settings.get("description") or "",
        "style": settings.get("style") or "painterly",
        "assets": assets,
    }


def _flatten_assets(assets: Dict[str, List[str]]) -> List[str]:
    """All image ids across every slot, de-duplicated, in slot-priority order."""
    seen: set[str] = set()
    ordered: List[str] = []
    for slot in CHARACTER_ASSET_SLOTS:
        for image_id in assets.get(slot, []):
            if image_id not in seen:
                seen.add(image_id)
                ordered.append(image_id)
    return ordered


@comic_studio_router.post("/projects/{project_id}/characters/import", response_model=Dict[str, Any])
async def import_characters(
    project_id: str,
    payload: ImportCharactersRequest,
    current_user: UserAuthDetails = Depends(get_current_active_user),
):
    """Import one or more Character-Studio folders into this comic's cast.

    Matching by ``source_character_id`` (then name) prevents duplicates: an
    already-imported character is refreshed with its latest slot assets instead
    of being added twice. ``ref_image_ids`` is seeded with the full de-duplicated
    asset list so the comic composer has every possible reference to draw from.
    """
    discussion = _load_project(current_user.username, project_id)
    existing = _read_characters(discussion)
    imported: List[Dict[str, Any]] = []

    for spec in payload.characters:
        folder = _read_character_folder(current_user.username, spec.character_id)
        flat_ids = _flatten_assets(folder["assets"])

        record = next(
            (
                c for c in existing
                if c.get("source_character_id") == spec.character_id
                or (folder["name"] and str(c.get("name", "")).lower() == folder["name"].lower())
            ),
            None,
        )
        if record is None:
            record = {
                "name": folder["name"],
                "description": folder["description"],
                "ref_image_ids": flat_ids,
                "enabled": True,
                "source_character_id": spec.character_id,
                "assets": folder["assets"],
            }
            existing.append(record)
        else:
            record["name"] = folder["name"] or record.get("name")
            record["description"] = folder["description"] or record.get("description", "")
            record["ref_image_ids"] = flat_ids
            record["source_character_id"] = spec.character_id
            record["assets"] = folder["assets"]
            record.setdefault("enabled", True)
        imported.append(record)

    try:
        _write_characters(discussion, existing)
        discussion.commit()
    except Exception as e:
        trace_exception(e)
        raise HTTPException(status_code=500, detail=f"Failed to import characters: {e}")

    return {"message": f"Imported {len(imported)} character(s).", "characters": existing, "imported": imported}


# --------------------------------------------------------------------------- #
# Script (canonical authoring artefact) + splitting into pages
# --------------------------------------------------------------------------- #
@comic_studio_router.put("/projects/{project_id}/script", response_model=Dict[str, Any])
async def save_script(
    project_id: str,
    payload: ScriptPayload,
    current_user: UserAuthDetails = Depends(get_current_active_user),
):
    """Persist the raw script text typed/edited in the inline editor."""
    discussion = _load_project(current_user.username, project_id)
    try:
        _write_script(discussion, payload.content)
        discussion.commit()
    except Exception as e:
        trace_exception(e)
        raise HTTPException(status_code=500, detail=f"Failed to save script: {e}")
    return {"message": "Script saved.", "script": payload.content}


def _build_write_script_prompt(req: WriteScriptRequest) -> str:
    known = ""
    if req.characters:
        known = "\nRecurring characters (keep them consistent across pages):\n" + "\n".join(
            f"- {c.name}: {c.description}" for c in req.characters
        )
    tone = f"\nTone / genre: {req.tone}" if req.tone.strip() else ""
    return (
        f"Write a complete {req.page_count}-page comic book SCRIPT (screenplay format) for the "
        f"following idea:\n\"{req.premise}\"\n\n"
        f"The visual style is '{req.style}'.{tone}"
        f"{known}\n\n"
        f"Structure the script as sequential page beats. For EACH page use a clear heading "
        f"(e.g. 'PAGE 1 - ...') followed by: a narration/caption line, the dialogue lines "
        f"(SPEAKER: line), and a concise 'VISUAL:' line describing the single illustration "
        f"(camera angle, characters present, action, lighting, background, no on-image text, "
        f"no panel grids). Write narrative text and dialogue in language code '{req.language}'. "
        f"Output ONLY the plain-text script (no JSON, no markdown code fences)."
    )


@comic_studio_router.post("/projects/{project_id}/write-script", response_model=Dict[str, Any])
async def write_script(
    project_id: str,
    request: WriteScriptRequest,
    current_user: UserAuthDetails = Depends(get_current_active_user),
):
    """Expand a premise into a full screenplay-style script via the LLM, and save it."""
    discussion = _load_project(current_user.username, project_id)
    lc = get_user_lollms_client(current_user.username)
    if not lc:
        raise HTTPException(status_code=400, detail="No active LLM binding is configured.")
    prompt = _build_write_script_prompt(request)
    try:
        text = lc.generate_text(prompt, temperature=0.8)
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Script generation failed: {exc}")
    text = (text or "").strip()
    if not text:
        raise HTTPException(status_code=502, detail="The LLM returned an empty script.")
    try:
        _write_script(discussion, text)
        discussion.commit()
    except Exception as e:
        trace_exception(e)
        raise HTTPException(status_code=500, detail=f"Failed to save script: {e}")
    return {"message": "Script written.", "script": text}


_SPLIT_SCHEMA = {
    "type": "object",
    "properties": {
        "pages": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "title": {"type": "string", "description": "Short page heading."},
                    "caption": {"type": "string", "description": "Narration box text for this page."},
                    "dialogue": {"type": "array", "items": {"type": "string"}},
                    "visual_prompt": {"type": "string", "description": "Self-contained description of the page's scene and panel-by-panel action (camera angles, who does what, lighting, background). Do NOT mention panel grids, borders, speech balloons or text — the page layout is handled separately."},
                    "characters": {"type": "array", "items": {"type": "string"}, "description": "Exact names of the cast members who actually appear on this page (2-4 max)."},
                },
                "required": ["title", "caption", "dialogue", "visual_prompt", "characters"],
            },
        },
    },
    "required": ["pages"],
}


def _build_split_prompt(script_text: str, req: SplitScriptRequest) -> str:
    if req.known_characters:
        cast_line = (
            "The story's cast are: "
            + ", ".join(req.known_characters)
            + ". For every page, 'characters' MUST name ONLY the cast members that actually appear "
            "on that page (2-4 max) — pick the characters present in that scene, and use their exact "
            "names. Never list a character who is not in the scene.\n"
        )
    else:
        cast_line = (
            "For every page, set 'characters' to the list of character NAMES that appear on that "
            "page (use the exact names from the script, 2-4 max).\n"
        )
    layout_note = ""
    if req.layout and req.layout != "auto":
        layout_note = (
            f"The pages are laid out using the '{req.layout}' panel layout, so describe the "
            "action so it reads naturally when broken into panels.\n"
        )
    return (
        f"Here is the full comic book script:\n\n\"\"\"\n{script_text}\n\"\"\"\n\n"
        f"Split it into {req.page_count} sequential comic pages, preserving story order. "
        f"For each page produce: a short 'title'; a 'caption' (narration box text); the page's "
        f"'dialogue' lines (each as speaker-name-prefixed EXACT text where known, e.g. \"ARTHUR: ...\"); "
        f"a 'visual_prompt' describing the page panel-by-panel; and "
        f"'characters' = the list of character NAMES that appear on that page. "
        f"{cast_line}"
        f"{layout_note}"
        f"IMPORTANT - the 'visual_prompt' MUST be a detailed, panel-by-panel description of the "
        f"laid-out comic PAGE in '{req.style}' style. Break the page into 2-4 numbered panels and "
        f"describe each one explicitly:\n"
        f"  - panel number and its position on the page (e.g. 'Panel 1 (top-left)', 'Panel 2 (top-right)', "
        f"'Panel 3 (bottom, full width)');\n"
        f"  - the setting/background, the characters present, their framing (close-up / medium / wide) "
        f"and action, plus lighting and mood;\n"
        f"  - EVERY speech bubble and caption box on that panel: state its exact POSITION within the "
        f"panel (e.g. 'speech bubble at top-right with tail pointing to ARTHUR', 'caption box along the "
        f"bottom edge') AND the EXACT text it contains, copied verbatim, spelled correctly, in "
        f"language '{req.language}' (e.g. reads exactly: \"ARTHUR: Open your mouth.\").\n"
        f"Do NOT invent, summarise, translate or garble bubble text - reproduce the dialogue exactly. "
        f"Every spoken line must appear in a matching speech bubble, and its text must match the "
        f"'dialogue' entry word-for-word. Respond ONLY with the JSON object."
    )


@comic_studio_router.post("/projects/{project_id}/split-script", response_model=SplitScriptResponse)
async def split_script(
    project_id: str,
    request: SplitScriptRequest,
    current_user: UserAuthDetails = Depends(get_current_active_user),
):
    """LLM-split the CURRENT saved script into per-page generation beats."""
    discussion = _load_project(current_user.username, project_id)
    script_text = _read_script(discussion).strip()
    if not script_text:
        raise HTTPException(status_code=400, detail="Write or generate the script first.")
    lc = get_user_lollms_client(current_user.username)
    if not lc:
        raise HTTPException(status_code=400, detail="No active LLM binding is configured.")
    # Feed the known cast so the LLM tags each page with the right characters.
    if not request.known_characters:
        request.known_characters = [
            str(c.get("name")).strip()
            for c in _read_characters(discussion)
            if c.get("name") and c.get("enabled", True)
        ]
    prompt = _build_split_prompt(script_text, request)
    try:
        data = lc.generate_structured_content(prompt, schema=_SPLIT_SCHEMA)
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Script split failed: {exc}")
    if not isinstance(data, dict) or "pages" not in data:
        raise HTTPException(status_code=502, detail="The LLM did not return usable pages.")

    pages = []
    for raw in (data.get("pages") or [])[: request.page_count]:
        if not isinstance(raw, dict):
            continue
        pages.append(ComicPageBeat(
            title=str(raw.get("title") or "Untitled"),
            caption=str(raw.get("caption") or ""),
            dialogue=[str(d) for d in (raw.get("dialogue") or []) if str(d).strip()],
            visual_prompt=str(raw.get("visual_prompt") or ""),
            characters=[str(n) for n in (raw.get("characters") or []) if str(n).strip()],
        ))
    if not pages:
        raise HTTPException(status_code=502, detail="The LLM returned no pages.")
    return {"pages": [p.model_dump() for p in pages], "characters": []}


_AUTO_CAST_SCHEMA = {
    "type": "object",
    "properties": {
        "pages": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "characters": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "Exact names of the cast members that appear on this page (empty list if none).",
                    },
                },
                "required": ["characters"],
            },
        },
    },
    "required": ["pages"],
}


def _build_auto_cast_prompt(req: AutoSelectCastRequest) -> str:
    cast = ", ".join(req.characters) if req.characters else "(none)"
    lines = []
    for i, p in enumerate(req.pages):
        dialogue = " / ".join(d.strip() for d in p.dialogue if d and d.strip())
        lines.append(
            f"Page {i + 1}: title=\"{p.title}\"; caption=\"{p.caption}\"; "
            f"visual=\"{p.visual_prompt}\"; dialogue=\"{dialogue}\""
        )
    pages_block = "\n".join(lines)
    return (
        "You are casting a comic book. Given the available cast and the description of each page, "
        "choose which cast members actually APPEAR (are visible) on each page.\n\n"
        f"Available cast (use these exact names only): {cast}\n\n"
        f"Pages:\n{pages_block}\n\n"
        "For EACH page, return the list of cast names that are present on that page (2-4 max). "
        "Only include a character if the page's scene, caption, dialogue or visual description "
        "mentions them or clearly shows them. Never invent names that are not in the cast. "
        "Return them in the same order as the pages given. Respond ONLY with the JSON object."
    )


@comic_studio_router.post("/auto-select-cast", response_model=Dict[str, Any])
async def auto_select_cast(
    request: AutoSelectCastRequest,
    current_user: UserAuthDetails = Depends(get_current_active_user),
):
    """LLM picks which cast members appear on each page (deterministic fallback on failure)."""
    cast = [c.strip() for c in request.characters if c and c.strip()]
    if not cast or not request.pages:
        return {"pages": [{"characters": []} for _ in request.pages]}

    lc = get_user_lollms_client(current_user.username)
    if not lc:
        raise HTTPException(status_code=400, detail="No active LLM binding is configured.")

    prompt = _build_auto_cast_prompt(request)
    try:
        data = lc.generate_structured_content(prompt, schema=_AUTO_CAST_SCHEMA)
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Auto-select cast failed: {exc}")

    cast_lookup = {c.lower(): c for c in cast}
    raw_pages = data.get("pages") if isinstance(data, dict) else None
    if not isinstance(raw_pages, list):
        raise HTTPException(status_code=502, detail="The LLM did not return usable casting.")

    result = []
    for raw in raw_pages[: len(request.pages)]:
        names = raw.get("characters") if isinstance(raw, dict) else None
        picked = []
        for n in (names or []):
            canonical = cast_lookup.get(str(n).strip().lower())
            if canonical and canonical not in picked:
                picked.append(canonical)
        result.append({"characters": picked})
    # Pad if the LLM returned fewer pages than asked.
    while len(result) < len(request.pages):
        result.append({"characters": []})
    return {"pages": result}


# --------------------------------------------------------------------------- #
# Character description (LLM writes / enhances a visual description)
# --------------------------------------------------------------------------- #
def _build_character_description_prompt(req: CharacterDescriptionRequest) -> str:
    name_line = f"Character name: {req.name.strip()}\n" if req.name.strip() else ""
    context = ""
    if req.story_context.strip():
        excerpt = req.story_context.strip()
        if len(excerpt) > 2000:
            excerpt = excerpt[:2000] + "…"
        context = f"\nStory context (for consistency, do not retell it):\n{excerpt}\n"
    if req.description.strip():
        task = (
            "Rewrite and enrich the following character notes into a single vivid, "
            "self-contained VISUAL description suitable as an image-generation prompt. "
            "Keep every fact the notes already state; add concrete visual detail "
            "(age, build, hair, eyes, skin, clothing, signature props, expression, "
            "distinctive features) implied by them. Do not invent contradicting facts.\n\n"
            f"Current notes:\n\"{req.description.strip()}\"\n"
        )
    else:
        task = (
            "Invent and write a single vivid, self-contained VISUAL description for this "
            "character, suitable as an image-generation prompt (age, build, hair, eyes, skin, "
            "clothing, signature props, expression, distinctive features).\n"
        )
    instruction = ""
    if req.instruction.strip():
        instruction = (
            "\nApply this instruction from the author while rewriting (it takes priority, "
            f"but never drop facts already stated): \"{req.instruction.strip()}\"\n"
        )
    return (
        f"You are a character designer for a '{req.style}' comic. {task}{name_line}{context}{instruction}\n"
        "Output ONLY the description as one paragraph (no headings, no name label, no quotes, "
        f"no markdown). Write in language code '{req.language}'. 2-5 sentences."
    )


@comic_studio_router.post("/character-description", response_model=Dict[str, Any])
async def generate_character_description(
    request: CharacterDescriptionRequest,
    current_user: UserAuthDetails = Depends(get_current_active_user),
):
    """LLM-write or enhance a character's visual description (no project needed)."""
    lc = get_user_lollms_client(current_user.username)
    if not lc:
        raise HTTPException(status_code=400, detail="No active LLM binding is configured.")
    prompt = _build_character_description_prompt(request)
    try:
        text = lc.generate_text(prompt, temperature=0.7)
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Description generation failed: {exc}")
    text = (text or "").strip().strip('"').strip()
    if not text:
        raise HTTPException(status_code=502, detail="The LLM returned an empty description.")
    return {"description": text}


# --------------------------------------------------------------------------- #
# Story generation
# --------------------------------------------------------------------------- #
_STORY_SCHEMA = {
    "type": "object",
    "properties": {
        "title": {"type": "string", "description": "A short punchy comic title."},
        "logline": {"type": "string", "description": "One-sentence summary of the story."},
        "characters": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "name": {"type": "string"},
                    "description": {"type": "string", "description": "Appearance + personality, detailed enough for character reference art."}
                },
                "required": ["name", "description"]
            }
        },
        "pages": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "title": {"type": "string", "description": "Short page heading."},
                    "caption": {"type": "string", "description": "Narration box text for this page."},
                    "dialogue": {"type": "array", "items": {"type": "string", "description": "One spoken line, speaker-name prefixed, e.g. 'ARTHUR: Open your mouth.'"}},
                    "visual_prompt": {"type": "string", "description": "Self-contained, panel-by-panel description of the page's scene and action (camera angles, who does what, lighting, background). For EACH panel, state where each speaking character is positioned on screen (e.g. 'ARTHUR at left facing right, CLARA at right') so speech balloons can be placed next to the right speaker. Do NOT render panel grids, borders or text — the page layout and lettering are applied separately."}
                },
                "required": ["title", "caption", "dialogue", "visual_prompt"]
            }
        }
    },
    "required": ["title", "logline", "characters", "pages"]
}


def _build_story_prompt(req: GenerateStoryRequest) -> str:
    known = ""
    if req.characters:
        known = "\nRecurring characters (keep them consistent across pages):\n" + "\n".join(
            f"- {c.name}: {c.description}" for c in req.characters
        )
    tone = f"\nTone / genre: {req.tone}" if req.tone.strip() else ""
    return (
        f"Write a {req.page_count}-page comic book adaptation of the following idea:\n\"{req.premise}\"\n\n"
        f"The visual style is '{req.style}'.{tone}"
        f"{known}\n\n"
        f"Produce exactly {req.page_count} pages. For each page the 'visual_prompt' must describe "
        "the page's scene and panel-by-panel action (camera angles, characters present, who does what, "
        "lighting, background). For every panel, state where each speaking character is positioned on "
        "screen (e.g. 'ARTHUR at left facing right, CLARA at right') so speech balloons can be placed "
        "beside the correct speaker. Provide each 'dialogue' line as speaker-name-prefixed EXACT text "
        "(e.g. 'ARTHUR: Open your mouth.'), and make the 'caption' the narration box text. Do NOT render "
        "panel grids, borders, speech balloons or lettering in the description itself — the page layout "
        "and lettering are applied separately, verbatim. "
        f"Write all narrative text and dialogue in language code '{req.language}'. "
        "Keep dialogue punchy and natural. Respond ONLY with the JSON object."
    )


@comic_studio_router.post("/generate-story", response_model=GenerateStoryResponse)
def generate_story(
    request: GenerateStoryRequest,
    current_user: UserAuthDetails = Depends(get_current_active_user)
):
    """Use the user's active LLM to write a structured story + per-page prompts."""
    lc = get_user_lollms_client(current_user.username)
    if not lc:
        raise HTTPException(status_code=400, detail="No active LLM binding is configured.")

    prompt = _build_story_prompt(request)
    try:
        data = lc.generate_structured_content(prompt, schema=_STORY_SCHEMA)
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Story generation failed: {exc}")

    if not isinstance(data, dict) or "pages" not in data:
        raise HTTPException(status_code=502, detail="The LLM did not return a usable story structure.")

    pages = []
    for raw in (data.get("pages") or [])[: request.page_count]:
        if not isinstance(raw, dict):
            continue
        pages.append(ComicPageBeat(
            title=str(raw.get("title") or "Untitled"),
            caption=str(raw.get("caption") or ""),
            dialogue=[str(d) for d in (raw.get("dialogue") or []) if str(d).strip()],
            visual_prompt=str(raw.get("visual_prompt") or request.premise),
        ))
    if not pages:
        raise HTTPException(status_code=502, detail="The LLM returned no pages.")

    characters = [
        CharacterSpec(name=str(c.get("name") or "Character"), description=str(c.get("description") or ""))
        for c in (data.get("characters") or [])
        if isinstance(c, dict)
    ]

    return GenerateStoryResponse(
        title=str(data.get("title") or "Untitled Comic"),
        logline=str(data.get("logline") or request.premise),
        characters=characters,
        pages=pages,
    )


# Panel-layout presets: how many panels and how they tile the page.
_PANEL_LAYOUTS = {
    "auto":        "a dynamic mix of panels (some wide establishing shots, some tight reaction shots) arranged in a balanced comic grid",
    "grid_2x2":    "a 2x2 grid of four equal panels",
    "grid_2x3":    "a 2-column by 3-row grid of six panels",
    "grid_3x2":    "a 3-column by 2-row grid of six panels",
    "strip_3":     "a horizontal 3-panel strip reading left to right",
    "splash":      "a single dramatic full-page splash panel",
    "splash_inset":"one large full-bleed splash panel with two small inset panels",
    "staggered":   "staggered, irregular panel sizes (a tall hero panel plus smaller inset panels) for cinematic pacing",
}

# Speech-balloon / lettering conventions per style family.
_BALLOON_STYLES = {
    "classic":  "clean rounded speech balloons with black outline and tails pointing to the speaker",
    "manga":    "manga-style balloons; angular shout balloons for loud lines; vertical text reading order",
    "european": "european bande-dessinée balloons with smooth curves and elegant tails",
    "noir":     "sparse narration caption boxes and stark rectangular speech balloons",
}


def _build_comic_style_directive(style: str, cs: Dict[str, Any]) -> str:
    """Render a REAL comic-page rendering directive from project style settings.

    The point is to stop producing flat single illustrations and instead produce
    a laid-out comic page: panel grid with gutters, speech balloons with the
    dialogue typeset, caption boxes, and sound effects where appropriate.
    """
    layout_key = str(cs.get("layout") or "auto")
    layout = _PANEL_LAYOUTS.get(layout_key, _PANEL_LAYOUTS["auto"])
    panels = cs.get("panels")
    if isinstance(panels, int) and panels > 0:
        layout = f"{layout} ({panels} panels total)"

    gutter = str(cs.get("gutters") or "clean, consistent white gutters between panels")
    balloon_key = str(cs.get("balloons") or "classic")
    balloons = _BALLOON_STYLES.get(balloon_key, _BALLOON_STYLES["classic"])
    color = str(cs.get("colorMode") or "full color")
    line = str(cs.get("lineWeight") or "confident inked line art with crisp black contours")
    lettering = str(cs.get("lettering") or "hand-lettered comic font, upper-case")
    extra = str(cs.get("extra") or "").strip()

    bits = [
        f"a fully finished, drawn {style} comic-book PAGE with visible PANEL BORDERS separating multiple panels arranged as {layout} — it is a comic page layout, NOT a single illustration or poster",
        gutter,
        f"{line}, {color}",
        f"typeset the page's dialogue and speech inside {balloons} with balloon tails pointing at each speaker",
        "rectangular narration/caption boxes for the page's caption text",
        f"comic lettering in {lettering}",
        "comic sound-effect onomatopoeia where the action calls for it",
        "clear panel-to-panel storytelling flow and natural reading order (left-to-right, top-to-bottom)",
        "CRITICAL lettering rule: every speech balloon and caption box must contain correctly spelled, "
        "legible text copied EXACTLY from the supplied dialogue/caption — reproduce each line verbatim, "
        "word-for-word, in its original language, with no invented, missing, repeated or gibberish letters",
        "place each balloon and caption box deliberately so it does not cover a character's face: "
        "defer to any explicit per-panel bubble positions given in the scene description; otherwise use "
        "natural comic placement (early speakers upper panels/upper corners, later speakers lower panels) "
        "with each balloon's tail pointing clearly at the character who is speaking",
    ]
    if extra:
        bits.append(extra)
    return "; ".join(bits)


@comic_studio_router.post("/compose-page-prompt")
def compose_page_prompt(
    request: ComposePagePromptRequest,
    current_user: UserAuthDetails = Depends(get_current_active_user)
):
    """Deterministically assemble the final TTI prompt for one comic PAGE (no LLM call).

    Unlike a plain illustration prompt, this produces a laid-out comic page with
    panels, gutters, speech balloons and lettering driven by the project-wide
    ``comic_style`` settings.
    """
    comic_style = request.comic_style if isinstance(request.comic_style, dict) else {}
    parts = [_build_comic_style_directive(request.style, comic_style)]

    # Characters + the reference sample each is anchored to.
    if request.characters_in_page:
        described = []
        for name in request.characters_in_page:
            slot = request.character_slots.get(name, "")
            view = _SLOT_PROMPT_HINT.get(slot, "")
            described.append(f"{name} ({view})" if view else name)
        parts.append("Characters on this page: " + ", ".join(described))

    if request.visual_prompt.strip():
        parts.append("Scene and panel art: " + request.visual_prompt.strip())

    # Map the dialogue to the characters so it is typeset in the right balloons.
    dialogue = [d.strip() for d in request.dialogue if d and d.strip()]
    if dialogue:
        numbered = "; ".join(f'bubble {i + 1} reads exactly "{d}"' for i, d in enumerate(dialogue))
        parts.append(
            "Speech-balloon text to reproduce VERBATIM (spell every word exactly, keep the "
            "speaker's language, do not add or drop letters): " + numbered
        )
    if request.page_caption.strip():
        parts.append(
            'Caption/narration box text (reproduce verbatim): '
            + f'"{request.page_caption.strip()}"'
        )

    # Explicitly tell the generator which provided reference sample belongs to
    # which character, so it can "connect the dots" across multiple samples.
    if request.reference_image_map:
        mapping = []
        for entry in request.reference_image_map:
            if not isinstance(entry, dict):
                continue
            idx = entry.get("image_index")
            name = entry.get("character") or ""
            slot = entry.get("slot") or ""
            if not name:
                continue
            view = _SLOT_PROMPT_HINT.get(slot, "")
            prefix = f"reference image #{idx}" if idx is not None else "a reference image"
            mapping.append(f"{prefix} shows {name}" + (f" ({view})" if view else ""))
        if mapping:
            parts.append(
                "Use the attached reference images to reproduce each character's exact design: "
                + "; ".join(mapping)
            )
    return {"prompt": ". ".join(p for p in parts if p).strip()}


# --------------------------------------------------------------------------- #
# Build the finished book in various formats (ZIP / CBZ / PDF / HTML)
# --------------------------------------------------------------------------- #
class BuildBookRequest(BaseModel):
    """Assemble the comic's generated pages into a downloadable book."""
    format: str = Field(default="pdf", description="One of: zip, cbz, pdf, html.")
    include_covers: bool = Field(default=True, description="Include cover pages (page.isCover).")


def _ordered_page_image_ids(settings: Dict[str, Any], include_covers: bool) -> List[Dict[str, Any]]:
    """Return page dicts (with imageId) in book order.

    Cover pages (``isCover``) are placed FIRST, then the normal story pages in
    their saved order. When ``include_covers`` is False, covers are skipped.
    """
    pages = settings.get("pages")
    if not isinstance(pages, list):
        return []
    covers: List[Dict[str, Any]] = []
    story: List[Dict[str, Any]] = []
    for p in pages:
        if not isinstance(p, dict):
            continue
        if not p.get("imageId"):
            continue
        if p.get("isCover"):
            if include_covers:
                covers.append(p)
        else:
            story.append(p)
    return covers + story


def _resolve_page_files(username: str, db: Session, page_dicts: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Map each page dict to {path, filename, page} for existing image files."""
    if not page_dicts:
        return []
    image_ids = [p.get("imageId") for p in page_dicts if p.get("imageId")]
    records = {
        rec.id: rec
        for rec in db.query(UserImage).filter(UserImage.id.in_(image_ids)).all()
    } if image_ids else {}
    images_dir = get_user_images_path(username)
    resolved: List[Dict[str, Any]] = []
    for p in page_dicts:
        rec = records.get(p.get("imageId"))
        if not rec:
            continue
        fpath = images_dir / rec.filename
        if fpath.exists():
            resolved.append({"path": fpath, "filename": rec.filename, "page": p})
    return resolved


@comic_studio_router.post("/projects/{project_id}/build-book")
async def build_book(
    project_id: str,
    request: BuildBookRequest,
    current_user: UserAuthDetails = Depends(get_current_active_user),
    db: Session = Depends(get_db),
):
    """Assemble the generated pages into a downloadable book file.

    Supported formats:
      * ``zip``  - the raw ordered page PNGs.
      * ``cbz``  - Comic Book Archive (ZIP of page images + ComicInfo.xml).
      * ``pdf``  - every page combined into a single PDF.
      * ``html`` - a self-contained scrollytelling/flipbook HTML with embedded images.
    """
    discussion = _load_project(current_user.username, project_id)
    metadata = discussion.metadata or {}
    settings = metadata.get(PROJECT_SETTINGS_KEY)
    settings = settings if isinstance(settings, dict) else {}
    title = (metadata.get("title") or "Comic").strip() or "Comic"

    fmt = (request.format or "pdf").lower().strip()
    if fmt not in ("zip", "cbz", "pdf", "html"):
        raise HTTPException(status_code=400, detail="Unsupported format. Use zip, cbz, pdf or html.")

    page_dicts = _ordered_page_image_ids(settings, request.include_covers)
    if not page_dicts:
        raise HTTPException(status_code=400, detail="No generated pages to build. Generate the pages first.")
    resolved = _resolve_page_files(current_user.username, db, page_dicts)
    if not resolved:
        raise HTTPException(status_code=400, detail="No page image files found on disk.")

    safe = "".join(c if c.isalnum() or c in "-_ " else "_" for c in title).strip().replace(" ", "_") or "comic"
    pad = max(3, len(str(len(resolved))))

    try:
        if fmt == "zip":
            buf = io.BytesIO()
            with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
                for i, item in enumerate(resolved, start=1):
                    ext = item["path"].suffix or ".png"
                    zf.write(item["path"], arcname=f"page_{str(i).zfill(pad)}{ext}")
            data, media, ext = buf.getvalue(), "application/zip", "zip"

        elif fmt == "cbz":
            buf = io.BytesIO()
            with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
                for i, item in enumerate(resolved, start=1):
                    ext = item["path"].suffix or ".png"
                    zf.write(item["path"], arcname=f"{str(i).zfill(pad)}{ext}")
                # SECURITY (CWE-91): title is user-controlled; escape XML special
                # chars so a crafted title ("</Title><x>") cannot corrupt/inject
                # into ComicInfo.xml (low severity: affects the owner's own CBZ).
                from xml.sax.saxutils import escape as _xml_escape
                safe_xml_title = _xml_escape(str(title))
                comic_info = (
                    '<?xml version="1.0" encoding="utf-8"?>\n'
                    '<ComicInfo xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">\n'
                    f"  <Title>{safe_xml_title}</Title>\n"
                    f"  <PageCount>{len(resolved)}</PageCount>\n"
                    "</ComicInfo>\n"
                )
                zf.writestr("ComicInfo.xml", comic_info)
            data, media, ext = buf.getvalue(), "application/vnd.comicbook+zip", "cbz"

        elif fmt == "pdf":
            from PIL import Image  # lazy import; Pillow is already a dependency
            images = []
            try:
                for item in resolved:
                    img = Image.open(item["path"])
                    if img.mode in ("RGBA", "P", "LA"):
                        img = img.convert("RGB")
                    images.append(img.copy())
                    img.close()
                if not images:
                    raise HTTPException(status_code=400, detail="No readable page images.")
                buf = io.BytesIO()
                images[0].save(buf, format="PDF", save_all=True, append_images=images[1:], resolution=150.0)
            finally:
                for img in images:
                    try:
                        img.close()
                    except Exception:
                        pass
            data, media, ext = buf.getvalue(), "application/pdf", "pdf"

        else:  # html
            slides = []
            for i, item in enumerate(resolved, start=1):
                try:
                    b64 = base64.b64encode(item["path"].read_bytes()).decode("ascii")
                except Exception:
                    continue
                mime = "image/png"
                if item["path"].suffix.lower() in (".jpg", ".jpeg"):
                    mime = "image/jpeg"
                elif item["path"].suffix.lower() == ".webp":
                    mime = "image/webp"
                slides.append(
                    f'<section class="page"><img alt="Page {i}" src="data:{mime};base64,{b64}"></section>'
                )
            if not slides:
                raise HTTPException(status_code=400, detail="No readable page images.")
            html_doc = _build_book_html(title, slides)
            data, media, ext = html_doc.encode("utf-8"), "text/html; charset=utf-8", "html"

    except HTTPException:
        raise
    except Exception as exc:
        trace_exception(exc)
        raise HTTPException(status_code=500, detail=f"Failed to build the book: {exc}")

    return Response(
        content=data,
        media_type=media,
        headers={"Content-Disposition": f'attachment; filename="{safe}.{ext}"'},
    )


def _build_book_html(title: str, slides: List[str]) -> str:
    """Render a self-contained scroller/flipbook HTML for the built book."""
    pages_html = "\n".join(slides)
    safe_title = title.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{safe_title}</title>
<style>
  :root {{ color-scheme: light dark; }}
  * {{ box-sizing: border-box; }}
  body {{ margin: 0; background: #14161a; font-family: system-ui, sans-serif; }}
  header {{ position: sticky; top: 0; z-index: 10; padding: 12px 16px; background: rgba(10,11,14,.85);
           backdrop-filter: blur(8px); color: #fff; font-weight: 800; letter-spacing: .06em;
           text-transform: uppercase; font-size: 13px; text-align: center; }}
  main {{ display: flex; flex-direction: column; align-items: center; gap: 18px; padding: 18px; }}
  .page {{ max-width: min(900px, 100%); }}
  .page img {{ width: 100%; height: auto; display: block; border-radius: 8px;
              box-shadow: 0 10px 30px rgba(0,0,0,.5); }}
</style>
</head>
<body>
<header>{safe_title}</header>
<main>
{pages_html}
</main>
</body>
</html>
"""
