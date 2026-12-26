
# backend/routers/music_studio.py
"""
Music Studio backend.

A **music project** is a ``LollmsDiscussion`` tagged with
``music_project_kind == "music"`` in its metadata — exactly like Apps Studio.
The discussion *is* the project: its companion chat drives creation, and its
artefacts/workspace hold the generated tracks plus lyrics.

Generated audio (TTM output) is written as **binary assets** inside the
project's workspace (``<workspace>/tracks/``) and recorded in the project
metadata ``tracks`` list, so the platform serve path can stream them.
"""
import os
from werkzeug.utils import secure_filename
import json
import uuid
import datetime
import io
import re
import mimetypes
from pathlib import Path
from typing import List, Optional, Dict, Any

from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, Form
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from pydantic import BaseModel, Field

from lollms_client.lollms_ttm_binding import LollmsTTMBindingManager

from backend.discussion_manager import (
    get_user_discussion,
    get_user_discussions,
    delete_user_discussion,
)
from backend.session import get_current_active_user, get_user_data_root, get_user_lollms_client
from ascii_colors import trace_exception

music_studio_router = APIRouter()
router = music_studio_router

PROJECT_KIND_KEY = "music_project_kind"
PROJECT_SETTINGS_KEY = "music_project_settings"
PROJECT_KIND = "music"
PROJECT_OWNER_KEY = "music_project_owner"
TRACKS_DIRNAME = "tracks"

TEXT_EXTENSIONS = {
    ".txt", ".md", ".json", ".yaml", ".yml", ".lrc",
}
AUDIO_EXTENSIONS = {".mp3", ".wav", ".ogg", ".flac", ".m4a", ".webm"}


# --------------------------------------------------------------------------- #
# Project settings helpers
# --------------------------------------------------------------------------- #
def _default_settings() -> Dict[str, Any]:
    return {
        "title": "",
        "description": "",
        "genre": "",
        "style_prompt": "",
        "lyrics": "",
        "duration": 30,
        "preset": "stable_audio_open",
        "binding_name": "",
        "model_name": "",
        "video_prompt": "",
        "tracks": [],
    }


def _normalize_settings(raw: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    settings = _default_settings()
    if isinstance(raw, dict):
        for key, default in settings.items():
            if key in raw and raw[key] is not None:
                if key == "tracks" and not isinstance(raw[key], list):
                    continue
                settings[key] = raw[key]
    return settings


def _read_settings(discussion) -> Dict[str, Any]:
    metadata = discussion.metadata or {}
    settings = _normalize_settings(metadata.get(PROJECT_SETTINGS_KEY))
    if not settings["title"]:
        settings["title"] = metadata.get("title") or f"Music {str(discussion.id)[:8]}"
    return settings


def _write_settings(discussion, settings: Dict[str, Any]) -> None:
    discussion.set_metadata_item(PROJECT_SETTINGS_KEY, _normalize_settings(settings))


# --------------------------------------------------------------------------- #
# Workspace helpers
# --------------------------------------------------------------------------- #
def _tracks_root(username: str, project_id: str) -> Path:
    return (
        get_user_data_root(username) / "discussions_assets" / project_id / TRACKS_DIRNAME
    )


def _ensure_project_workspace(username: str, discussion, project_id: str) -> Path:
    """Point the discussion at its dedicated workspace and return the tracks root."""
    workspace = get_user_data_root(username) / "discussions_assets" / project_id
    try:
        current = discussion.get_workspace_data_path()
        if not current or Path(current).resolve() != workspace.resolve():
            discussion.set_workspace_path(str(workspace))
            discussion.commit()
    except Exception as exc:
        trace_exception(exc)
    root = workspace / TRACKS_DIRNAME
    root.mkdir(parents=True, exist_ok=True)
    return root


def _load_project(username: str, project_id: str):
    discussion = get_user_discussion(username, project_id)
    if not discussion:
        raise HTTPException(status_code=404, detail="Music project not found.")
    if (discussion.metadata or {}).get(PROJECT_KIND_KEY) != PROJECT_KIND:
        raise HTTPException(status_code=404, detail="Music project not found.")
    return discussion


def _safe_track_filename(display_name: str, suffix: str) -> str:
    stem = re.sub(r"[^A-Za-z0-9_\-]+", "_", (display_name or "track")).strip("_") or "track"
    return f"{stem}_{uuid.uuid4().hex[:10]}{suffix}"


# --------------------------------------------------------------------------- #
# TTM binding helpers
# --------------------------------------------------------------------------- #
def _create_ttm_binding(binding_name: Optional[str], model_name: Optional[str]):
    manager = LollmsTTMBindingManager()
    available = manager.get_available_bindings()
    if not available:
        raise HTTPException(
            status_code=503,
            detail="No Text-To-Music binding is installed on this server.",
        )
    chosen = binding_name or os.environ.get("MUSIC_STUDIO_DEFAULT_BINDING") or available[0]
    if chosen not in available:
        raise HTTPException(
            status_code=400,
            detail=f"Unknown TTM binding '{chosen}'. Available: {', '.join(available)}",
        )
    ctor_kwargs: Dict[str, Any] = {}
    if model_name:
        ctor_kwargs["model_name"] = model_name
    try:
        return manager.create_binding(chosen, **ctor_kwargs)
    except Exception as exc:
        trace_exception(exc)
        raise HTTPException(status_code=500, detail=f"Failed to start TTM binding: {exc}")


def _binding_capabilities(ttm) -> Dict[str, bool]:
    caps = {
        "generate_music": hasattr(ttm, "generate_music"),
        "generate_song": hasattr(ttm, "generate_song"),
        "generate_song_from_lyrics": hasattr(ttm, "generate_song_from_lyrics"),
        "generate_video": hasattr(ttm, "generate_video"),
    }
    for name in list(caps):
        if caps[name] and not callable(getattr(ttm, name, None)):
            caps[name] = False
    return caps


def _persist_generated_audio(
    username: str,
    project_id: str,
    result: Any,
    display_name: str,
) -> Optional[Dict[str, Any]]:
    """Copy a TTM result (path / bytes / object) into the project's tracks dir."""
    if result is None:
        return None
    data: Optional[bytes] = None
    suffix = ".mp3"
    source_path: Optional[Path] = None

    if isinstance(result, (bytes, bytearray)):
        data = bytes(result)
    elif isinstance(result, (str, os.PathLike)):
        candidate = Path(result)
        if candidate.is_file():
            source_path = candidate
            suffix = candidate.suffix or ".mp3"
        else:
            # Some bindings return a base64-ish string or URL — unsupported here.
            raise HTTPException(
                status_code=502,
                detail="TTM binding did not return a usable audio file.",
            )
    elif isinstance(result, dict):
        for key in ("audio_path", "path", "file", "audio", "output"):
            if key in result and result[key]:
                return _persist_generated_audio(
                    username, project_id, result[key], display_name
                )
        raise HTTPException(status_code=502, detail="TTM binding returned no audio.")
    else:
        raise HTTPException(status_code=502, detail="Unsupported TTM result type.")

    root = _tracks_root(username, project_id)
    root.mkdir(parents=True, exist_ok=True)
    if suffix.lower() not in {".mp3", ".wav", ".ogg", ".flac", ".m4a", ".webm"}:
        suffix = ".mp3"
    filename = _safe_track_filename(display_name, suffix)
    target = root / filename
    if source_path is not None:
        target.write_bytes(source_path.read_bytes())
    else:
        target.write_bytes(data or b"")

    if not target.exists() or target.stat().st_size == 0:
        raise HTTPException(status_code=502, detail="Generated audio was empty.")

    return {
        "id": uuid.uuid4().hex,
        "title": display_name or "Untitled track",
        "filename": filename,
        "mime": mimetypes.guess_type(filename)[0] or "audio/mpeg",
        "size": target.stat().st_size,
        "created_at": datetime.datetime.utcnow().isoformat() + "Z",
    }


def _append_track(discussion, settings: Dict[str, Any], track: Dict[str, Any]) -> None:
    tracks = list(settings.get("tracks") or [])
    tracks.append(track)
    settings["tracks"] = tracks
    _write_settings(discussion, settings)


# --------------------------------------------------------------------------- #
# Request models
# --------------------------------------------------------------------------- #
class CreateProjectRequest(BaseModel):
    title: str = Field(default="New Song", min_length=1)
    description: str = ""
    genre: str = ""
    preset: str = "stable_audio_open"


class UpdateProjectRequest(BaseModel):
    title: Optional[str] = None
    description: Optional[str] = None
    genre: Optional[str] = None
    style_prompt: Optional[str] = None
    lyrics: Optional[str] = None
    duration: Optional[int] = None
    preset: Optional[str] = None
    binding_name: Optional[str] = None
    model_name: Optional[str] = None
    video_prompt: Optional[str] = None


class GenerateRequest(BaseModel):
    mode: str = Field(default="music")  # music | song | song_from_lyrics
    prompt: str = ""
    lyrics: str = ""
    description: str = ""
    duration: Optional[int] = None
    binding_name: Optional[str] = None
    model_name: Optional[str] = None
    preset: Optional[str] = None
    title: str = ""
    persist: bool = True


class AssistRequest(BaseModel):
    task: str = Field(default="lyrics")  # lyrics | prompt | describe
    idea: str = ""
    title: str = ""
    genre: str = ""
    language: str = "English"


class GenerateVideoRequest(BaseModel):
    prompt: str = ""
    duration: Optional[int] = None
    num_frames: int = 0
    fps: int = 8
    binding_name: Optional[str] = None
    model_name: Optional[str] = None
    title: str = ""


# --------------------------------------------------------------------------- #
# Project CRUD
# --------------------------------------------------------------------------- #
def _presets_as_list(binding) -> List[Dict[str, Any]]:
    """Normalise a binding's ``presets`` mapping into a list of {name, ...} dicts."""
    raw = getattr(binding, "presets", None) or {}
    if isinstance(raw, list):
        return [p for p in raw if isinstance(p, dict) and p.get("name")]
    result: List[Dict[str, Any]] = []
    for name, cfg in raw.items():
        entry: Dict[str, Any] = {"name": name}
        if isinstance(cfg, dict):
            entry.update(cfg)
        elif cfg is not None:
            entry["value"] = cfg
        result.append(entry)
    return result


def _enrich_bindings(manager) -> List[Dict[str, Any]]:
    """Normalise manager.get_available_bindings() into UI-friendly dicts.

    The manager may return plain names or dicts; the WebUI needs a stable
    {name, generate_video, capabilities} shape so it can feature-detect.
    """
    try:
        raw = manager.get_available_bindings()
    except Exception as exc:
        trace_exception(exc)
        return []

    enriched: List[Dict[str, Any]] = []
    for entry in raw:
        name = entry.get("name") if isinstance(entry, dict) else str(entry)
        if not name:
            continue
        info: Dict[str, Any] = {"name": name, "generate_video": False, "capabilities": {}}
        if isinstance(entry, dict):
            info.update({k: v for k, v in entry.items() if k != "name"})
        try:
            binding = manager.create_binding(name)
            supports_video = hasattr(binding, "generate_video") and not getattr(
                binding, "generate_video", None
            ) is None and getattr(type(binding), "generate_video", None) is not getattr(
                object, "generate_video", None
            )
            info["generate_video"] = bool(supports_video)
            info["capabilities"] = getattr(binding, "capabilities", {}) or {}
        except Exception:
            pass
        enriched.append(info)
    return enriched


@router.get("/bindings")
def _normalize_binding_entry(manager: Any, entry: Any) -> Dict[str, Any]:
    """Turn a binding listing entry (string name or dict) into the flat shape the
    WebUI store consumes: {name, models[], generate_video, capabilities{}}."""
    if isinstance(entry, str):
        name = entry
        raw: Dict[str, Any] = {}
    elif isinstance(entry, dict):
        name = entry.get("name") or entry.get("binding_name") or ""
        raw = entry
    else:
        name = getattr(entry, "name", "") or ""
        raw = {}
    models: List[str] = list(raw.get("models") or [])
    generate_video = bool(raw.get("generate_video") or raw.get("supports_video"))
    capabilities: Dict[str, Any] = dict(raw.get("capabilities") or {})
    # Best-effort enrichment: read capability flags straight from the binding's
    # description.yaml-driven attributes without instantiating heavy backends.
    if name and (not models or "generate_video" not in capabilities):
        try:
            binding = manager.create_binding(name)
            if not models:
                for attr in ("models", "available_models", "model_list"):
                    value = getattr(binding, attr, None)
                    if isinstance(value, (list, tuple)) and value:
                        models = [str(m) for m in value]
                        break
            if getattr(binding, "generate_video", None) is not None:
                generate_video = bool(getattr(binding, "generate_video"))
            capabilities.setdefault("video", generate_video)
            if hasattr(binding, "capabilities") and isinstance(binding.capabilities, dict):
                capabilities.update(binding.capabilities)
        except Exception:
            capabilities.setdefault("video", generate_video)
    capabilities.setdefault("video", generate_video)
    return {
        "name": name,
        "models": models,
        "generate_video": generate_video,
        "capabilities": capabilities,
    }


@router.get("/bindings")
def list_ttm_bindings(current_user=Depends(get_current_active_user)):
    manager = LollmsTTMBindingManager()
    try:
        raw_bindings = manager.list_bindings()
    except Exception as exc:
        trace_exception(exc)
        raw_bindings = []
    bindings = [_normalize_binding_entry(manager, entry) for entry in raw_bindings]
    names = [b["name"] for b in bindings if b.get("name")]
    default = os.environ.get("MUSIC_STUDIO_DEFAULT_BINDING") or (names[0] if names else "")
    default_model = os.environ.get("MUSIC_STUDIO_DEFAULT_MODEL", "")
    if not default_model:
        for b in bindings:
            if b["name"] == default and b.get("models"):
                default_model = b["models"][0]
                break
    return {
        "bindings": bindings,
        "default": default,
        "default_binding": default,
        "default_model": default_model,
    }
@router.get("/presets")
def list_presets(current_user=Depends(get_current_active_user)):
    """Return the presets of the configured default binding, if available."""
    default = os.environ.get("MUSIC_STUDIO_DEFAULT_BINDING")
    manager = LollmsTTMBindingManager()
    try:
        bindings = manager.get_available_bindings()
    except Exception:
        bindings = []
    raw_names = [b if isinstance(b, str) else getattr(b, "name", str(b)) for b in bindings]
    name = default or (raw_names[0] if raw_names else "")
    preset_list: List[Dict[str, Any]] = []
    if name:
        try:
            binding = manager.create_binding(name)
            raw_presets = getattr(binding, "presets", {}) or {}
            if isinstance(raw_presets, dict):
                for key, cfg in raw_presets.items():
                    item = {"id": key, "name": key}
                    if isinstance(cfg, dict):
                        item.update(cfg)
                    preset_list.append(item)
            elif isinstance(raw_presets, list):
                for idx, cfg in enumerate(raw_presets):
                    if isinstance(cfg, dict):
                        item = dict(cfg)
                        item.setdefault("id", cfg.get("name", f"preset_{idx}"))
                        item.setdefault("name", item["id"])
                        preset_list.append(item)
        except Exception:
            preset_list = []
    return {"binding": name, "presets": preset_list}


@router.get("/projects")
def list_projects(current_user=Depends(get_current_active_user)):
    projects = []
    try:
        discussions = get_user_discussions(current_user.username)
    except Exception as exc:
        trace_exception(exc)
        discussions = []
    for discussion in discussions:
        metadata = discussion.metadata or {}
        if metadata.get(PROJECT_KIND_KEY) != PROJECT_KIND:
            continue
        settings = _read_settings(discussion)
        projects.append({
            "id": str(discussion.id),
            "title": settings["title"],
            "description": settings["description"],
            "genre": settings["genre"],
            "track_count": len(settings.get("tracks") or []),
            "updated_at": metadata.get("updated_at") or "",
        })
    projects.sort(key=lambda p: p.get("updated_at") or "", reverse=True)
    return {"projects": projects}


@router.post("/projects")
def create_project(
    payload: CreateProjectRequest,
    current_user=Depends(get_current_active_user),
):
    username = current_user.username
    project_id = str(uuid.uuid4())
    discussion = get_user_discussion(username, project_id, create_if_missing=True)
    if not discussion:
        raise HTTPException(status_code=500, detail="Failed to create the music project.")

    clean_title = payload.title.strip() or "New Song"
    settings = _normalize_settings({
        "title": clean_title,
        "description": payload.description or "",
        "genre": payload.genre or "",
        "preset": payload.preset or "stable_audio_open",
    })
    try:
        _ensure_project_workspace(username, discussion, project_id)
    except Exception as exc:
        trace_exception(exc)

    discussion.set_metadata_item("title", clean_title)
    discussion.set_metadata_item(PROJECT_KIND_KEY, PROJECT_KIND)
    discussion.set_metadata_item(PROJECT_OWNER_KEY, username)
    _write_settings(discussion, settings)
    discussion.commit()

    return {"id": project_id, "owner": username, **settings}


@router.get("/projects/{project_id}")
def get_project(project_id: str, current_user=Depends(get_current_active_user)):
    discussion = _load_project(current_user.username, project_id)
    settings = _read_settings(discussion)
    return {"id": project_id, "owner": current_user.username, **settings}


@router.put("/projects/{project_id}")
def update_project(
    project_id: str,
    payload: UpdateProjectRequest,
    current_user=Depends(get_current_active_user),
):
    discussion = _load_project(current_user.username, project_id)
    settings = _read_settings(discussion)
    for field, value in payload.dict(exclude_unset=True).items():
        if value is not None:
            settings[field] = value
    if payload.title:
        discussion.set_metadata_item("title", payload.title.strip() or settings["title"])
    _write_settings(discussion, settings)
    discussion.commit()
    return {"id": project_id, "owner": current_user.username, **settings}


@router.delete("/projects/{project_id}")
def delete_project(project_id: str, current_user=Depends(get_current_active_user)):
    discussion = _load_project(current_user.username, project_id)
    workspace = get_user_data_root(current_user.username) / "discussions_assets" / project_id
    try:
        delete_user_discussion(current_user.username, project_id)
    except Exception as exc:
        trace_exception(exc)
        raise HTTPException(status_code=500, detail="Failed to delete the project.")
    # Best-effort cleanup of the on-disk workspace.
    try:
        import shutil
        if workspace.exists():
            shutil.rmtree(workspace, ignore_errors=True)
    except Exception as exc:
        trace_exception(exc)
    return {"deleted": project_id}


# --------------------------------------------------------------------------- #
# Track access
# --------------------------------------------------------------------------- #
@router.get("/projects/{project_id}/tracks/{filename}")
def serve_track(
    project_id: str,
    filename: str,
    current_user=Depends(get_current_active_user),
):
    _load_project(current_user.username, project_id)
    safe = os.path.basename(filename or "")
    if not safe or safe != filename:
        raise HTTPException(status_code=403, detail="Invalid track filename.")
    target = _tracks_root(current_user.username, project_id) / safe
    if not target.exists() or not target.is_file():
        raise HTTPException(status_code=404, detail="Track not found.")
    media_type = mimetypes.guess_type(safe)[0] or "audio/mpeg"
    # Header sink: never let the user-controlled title reach Content-Disposition
    # unsanitised (a CR/LF in a display name could inject response headers).
    safe_title = secure_filename(os.path.splitext(safe)[0] or "track") or "track"
    return FileResponse(str(target), media_type=media_type, filename=f"{safe_title}{os.path.splitext(safe)[1]}")


@router.delete("/projects/{project_id}/tracks/{track_id}")
def delete_track(
    project_id: str,
    track_id: str,
    current_user=Depends(get_current_active_user),
):
    discussion = _load_project(current_user.username, project_id)
    settings = _read_settings(discussion)
    tracks = list(settings.get("tracks") or [])
    remaining, removed = [], None
    for track in tracks:
        if track.get("id") == track_id:
            removed = track
        else:
            remaining.append(track)
    if not removed:
        raise HTTPException(status_code=404, detail="Track not found.")
    try:
        path = _tracks_root(current_user.username, project_id) / removed.get("filename", "")
        if path.is_file():
            path.unlink()
    except Exception as exc:
        trace_exception(exc)
    settings["tracks"] = remaining
    _write_settings(discussion, settings)
    discussion.commit()
    return {"deleted": track_id}


# --------------------------------------------------------------------------- #
# Generation
# --------------------------------------------------------------------------- #
@router.post("/projects/{project_id}/generate")
def generate(
    project_id: str,
    payload: GenerateRequest,
    current_user=Depends(get_current_active_user),
):
    username = current_user.username
    discussion = _load_project(username, project_id)
    settings = _read_settings(discussion)

    binding_name = payload.binding_name or settings.get("binding_name") or None
    model_name = payload.model_name or settings.get("model_name") or None
    ttm = _create_ttm_binding(binding_name, model_name)
    caps = _binding_capabilities(ttm)

    duration = payload.duration or settings.get("duration") or 30
    display_title = payload.title or settings.get("title") or "Untitled track"

    try:
        if payload.mode == "song":
            if not caps["generate_song"]:
                raise HTTPException(
                    status_code=400,
                    detail="The active TTM binding cannot generate full songs with vocals.",
                )
            description = payload.description or payload.prompt or settings.get("style_prompt")
            result = ttm.generate_song(
                description=description,
                lyrics=payload.lyrics or settings.get("lyrics") or "",
                duration=duration,
            )
        elif payload.mode == "song_from_lyrics":
            if not caps["generate_song_from_lyrics"]:
                raise HTTPException(
                    status_code=400,
                    detail="The active TTM binding cannot infer a song from lyrics.",
                )
            result = ttm.generate_song_from_lyrics(
                lyrics=payload.lyrics or settings.get("lyrics") or "",
            )
        else:
            if not caps["generate_music"]:
                raise HTTPException(
                    status_code=400,
                    detail="The active TTM binding cannot generate instrumental music.",
                )
            prompt = payload.prompt or settings.get("style_prompt") or display_title
            result = ttm.generate_music(prompt=prompt, duration=duration)
    except HTTPException:
        raise
    except Exception as exc:
        trace_exception(exc)
        raise HTTPException(status_code=502, detail=f"Music generation failed: {exc}")

    if not payload.persist:
        # Return audio inline for a quick preview without saving a track.
        if isinstance(result, (str, os.PathLike)) and Path(result).is_file():
            data = Path(result).read_bytes()
        elif isinstance(result, (bytes, bytearray)):
            data = bytes(result)
        else:
            track = _persist_generated_audio(username, project_id, result, display_title)
            data = (_tracks_root(username, project_id) / track["filename"]).read_bytes()
        return StreamingResponse(io.BytesIO(data), media_type="audio/mpeg")

    track = _persist_generated_audio(username, project_id, result, display_title)
    _append_track(discussion, settings, track)
    discussion.commit()
    return {"track": track, "project_id": project_id}


@router.post("/projects/{project_id}/generate-video")
def generate_video(
    project_id: str,
    payload: GenerateVideoRequest,
    current_user=Depends(get_current_active_user),
):
    discussion = _load_project(current_user.username, project_id)
    settings = _read_settings(discussion)
    binding_name = payload.binding_name or settings.get("binding_name") or None
    model_name = payload.model_name or settings.get("model_name") or None
    ttm = _create_ttm_binding(binding_name, model_name)
    caps = _binding_capabilities(ttm)
    if not caps["generate_video"]:
        raise HTTPException(
            status_code=400,
            detail="The active TTM binding cannot generate audio-visual clips.",
        )
    duration = payload.duration or settings.get("duration") or 30
    num_frames = payload.num_frames or max(1, duration * payload.fps)
    try:
        result = ttm.generate_video(
            prompt=payload.prompt or settings.get("video_prompt") or settings.get("style_prompt"),
            duration=duration,
            num_frames=num_frames,
            fps=payload.fps,
        )
    except Exception as exc:
        trace_exception(exc)
        raise HTTPException(status_code=502, detail=f"Video generation failed: {exc}")

    if isinstance(result, (str, os.PathLike)) and Path(result).is_file():
        data = Path(result).read_bytes()
    elif isinstance(result, (bytes, bytearray)):
        data = bytes(result)
    else:
        raise HTTPException(status_code=502, detail="TTM binding returned no video.")
    return StreamingResponse(io.BytesIO(data), media_type="video/mp4")


# --------------------------------------------------------------------------- #
# AI assist — lyrics & style prompt writing through the platform LLM client
# --------------------------------------------------------------------------- #
ASSIST_MODES = {"lyrics", "prompt"}


class AssistRequest(BaseModel):
    mode: str = Field(default="lyrics", description="'lyrics' or 'prompt'.")
    brief: str = Field(default="", description="User idea / description to expand.")
    genre: str = Field(default="")
    existing: str = Field(default="")


def _build_assist_prompt(mode: str, brief: str, genre: str, existing: str) -> str:
    if mode == "lyrics":
        return (
            "You are a professional songwriter. Write complete song lyrics "
            "with clear section tags ([Verse], [Chorus], [Bridge]).\n"
            f"Genre: {genre or 'open'}\n"
            f"Idea: {brief or 'an evocative, original song'}\n"
            + (f"\nExisting draft to improve:\n{existing}\n" if existing else "")
            + "\nReturn ONLY the lyrics, no commentary."
        )
    return (
        "You are a music generation prompt engineer. Write a concise, "
        "descriptive style prompt for a text-to-music model (instruments, "
        "mood, tempo, production). No lyrics, no commentary.\n"
        f"Genre: {genre or 'open'}\n"
        f"Idea: {brief or 'an evocative original instrumental'}\n"
        + (f"\nExisting draft:\n{existing}\n" if existing else "")
    )


@router.post("/projects/{project_id}/assist")
def assist(project_id: str, payload: AssistRequest,
           current_user=Depends(get_current_active_user)):
    discussion = _load_project(current_user, project_id)
    mode = (payload.mode or "lyrics").strip().lower()
    if mode not in ASSIST_MODES:
        raise HTTPException(status_code=400, detail=f"Unknown assist mode: {mode}")

    settings = _read_settings(discussion)
    brief = payload.brief or settings.get("description") or settings.get("title") or ""
    genre = payload.genre or settings.get("genre") or ""
    existing = payload.existing
    if not existing:
        existing = settings.get("lyrics") if mode == "lyrics" else settings.get("style_prompt")

    try:
        client = get_user_lollms_client(current_user.username)
        prompt = _build_assist_prompt(mode, brief, genre, existing or "")
        text = client.generate_text(prompt)
    except Exception as exc:
        trace_exception(exc)
        raise HTTPException(status_code=502, detail=f"LLM assist failed: {exc}")

    text = (text or "").strip()
    if mode == "lyrics":
        settings["lyrics"] = text
    else:
        settings["style_prompt"] = text
    _write_settings(discussion, settings)
    return {"mode": mode, "text": text, "settings": settings}
