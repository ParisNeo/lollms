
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
from typing import List, Optional, Dict, Any, Tuple

from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, Form
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from pydantic import BaseModel, Field

from lollms_client.lollms_ttm_binding import LollmsTTMBinding, LollmsTTMBindingManager

from backend.discussion_manager import (
    get_user_discussion,
    get_user_discussions,
    delete_user_discussion,
)
from backend.session import (
    build_lollms_client_from_params,
    get_current_active_user,
    get_user_data_root,
    get_user_lollms_client,
)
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
def _available_ttm_bindings() -> List[str]:
    """Installed TTM binding names (sub-directories of the TTM binding package)."""
    try:
        return list(LollmsTTMBindingManager().get_available_bindings())
    except Exception as exc:
        trace_exception(exc)
        return []


def _resolve_ttm_profile(username: str, binding_name: Optional[str],
                         model_name: Optional[str]) -> Tuple[Optional[str], Optional[str]]:
    """Resolve a (binding alias, model profile name) pair for this user.

    The session layer already resolves the user's active TTM profile (DB
    default + server defaults). Here we only fold in an explicit project /
    request override: names may arrive as a bare ``alias`` or ``alias/model``.
    """
    alias = (binding_name or "").strip() or None
    model = (model_name or "").strip() or None
    if alias and "/" in alias:
        alias, _, embedded = alias.partition("/")
        alias = alias.strip() or None
        if embedded and not model:
            model = embedded.strip() or None
    if not alias and model and "/" in model:
        alias, _, model = model.partition("/")
        alias = alias.strip() or None
    return alias, model


def _get_ttm_binding(username: str, binding_name: Optional[str], model_name: Optional[str]):
    """Return the user's TTM binding through the unified LollmsClient profiles.

    Mirrors Voice Studio (``lc.tts``) and Video Studio (``lc.ttv``): the
    binding is mounted from the two-tier ``ttm_binding_profiles`` /
    ``ttm_model_profiles`` registry, so connection settings, defaults and
    per-user overrides come from the shared session builder rather than from
    an ad-hoc ``LollmsTTMBindingManager`` call.
    """
    available = _available_ttm_bindings()
    if not available:
        raise HTTPException(
            status_code=503,
            detail="No Text-To-Music binding is installed on this server.",
        )
    alias, model = _resolve_ttm_profile(username, binding_name, model_name)
    if alias and alias not in available:
        raise HTTPException(
            status_code=400,
            detail=f"Unknown TTM binding '{alias}'. Available: {', '.join(available)}",
        )
    try:
        client = build_lollms_client_from_params(
            username=username,
            load_llm=False,
            load_ttm=True,
            ttm_binding_alias=alias,
            ttm_model_name=model,
        )
    except HTTPException:
        raise
    except Exception as exc:
        trace_exception(exc)
        raise HTTPException(status_code=500, detail=f"Failed to start TTM binding: {exc}")
    ttm = getattr(client, "ttm", None)
    if ttm is None:
        raise HTTPException(
            status_code=503,
            detail="No Text-To-Music binding is configured for your account.",
        )
    return ttm


def _binding_capabilities(ttm) -> Dict[str, bool]:
    """Report which TTM capabilities a binding *really* implements.

    ``LollmsTTMBinding`` defines default implementations for ``generate_song``,
    ``generate_song_from_lyrics`` and ``generate_video`` (song variants delegate
    to ``generate_music``; video raises ``NotImplementedError``), so a plain
    ``hasattr`` probe reports everything as supported. We compare the bound
    method with the base class definition to detect genuine overrides.
    """
    def overridden(name: str) -> bool:
        method = getattr(type(ttm), name, None)
        base = getattr(LollmsTTMBinding, name, None)
        if method is None or base is None or not callable(method):
            return False
        return method is not base

    generate_music = callable(getattr(ttm, "generate_music", None))
    return {
        "generate_music": generate_music,
        # The base song helpers delegate to generate_music, so they remain
        # usable whenever instrumental generation is available.
        "generate_song": generate_music and (
            overridden("generate_song") or callable(getattr(ttm, "generate_music", None))
        ),
        "generate_song_from_lyrics": generate_music,
        "generate_video": overridden("generate_video"),
    }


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


def _capabilities_for_class(binding_cls: Any) -> Dict[str, bool]:
    """Capability map for a binding *class* (no instantiation)."""
    def overridden(name: str) -> bool:
        method = getattr(binding_cls, name, None)
        base = getattr(LollmsTTMBinding, name, None)
        return method is not None and base is not None and callable(method) and method is not base

    generate_music = callable(getattr(binding_cls, "generate_music", None))
    return {
        "generate_music": generate_music,
        "generate_song": generate_music,
        "generate_song_from_lyrics": generate_music,
        "generate_video": overridden("generate_video"),
    }


def _catalog_binding_entry(manager: LollmsTTMBindingManager, name: str) -> Dict[str, Any]:
    """Describe one installed binding for the WebUI binding picker.

    Reads the class (``description.yaml``-driven attributes) rather than
    instantiating the binding, so listing bindings never spawns an engine.
    """
    info: Dict[str, Any] = {
        "name": name,
        "models": [],
        "generate_video": False,
        "capabilities": {},
    }
    try:
        manager._load_binding(name)  # resolves target class into available_bindings
    except Exception:
        pass
    binding_cls = manager.available_bindings.get(name)
    if binding_cls is None:
        return info
    caps = _capabilities_for_class(binding_cls)
    info["generate_video"] = caps["generate_video"]
    # `video` mirrors `generate_video` — the WebUI store feature-detects via
    # `capabilities.video` as well as the top-level flag.
    info["capabilities"] = {
        **{k: bool(v) for k, v in caps.items()},
        "video": caps["generate_video"],
    }
    models = getattr(binding_cls, "models", None)
    if isinstance(models, (list, tuple)):
        info["models"] = [str(m) for m in models]
    return info


@router.get("/bindings")
def list_ttm_bindings(current_user=Depends(get_current_active_user)):
    """List installed TTM bindings + the user's active profile default."""
    manager = LollmsTTMBindingManager()
    bindings = [_catalog_binding_entry(manager, name) for name in _available_ttm_bindings()]
    names = [b["name"] for b in bindings if b.get("name")]
    default = os.environ.get("MUSIC_STUDIO_DEFAULT_BINDING") or (
        getattr(current_user, "ttm_binding_model_name", "") or ""
    ).split("/")[0]
    if default not in names:
        default = names[0] if names else ""
    default_model = os.environ.get("MUSIC_STUDIO_DEFAULT_MODEL", "")
    if not default_model:
        user_ttm = getattr(current_user, "ttm_binding_model_name", "") or ""
        if "/" in user_ttm and user_ttm.split("/", 1)[0] == default:
            default_model = user_ttm.split("/", 1)[1]
    return {
        "bindings": bindings,
        "default": default,
        "default_binding": default,
        "default_model": default_model,
    }
@router.get("/presets")
def list_presets(current_user=Depends(get_current_active_user)):
    """Return the presets of the configured default binding, if available.

    Reads the class-level ``presets`` mapping (no engine instantiation): the
    presets are declared in the binding's description/presets module and are
    static per binding.
    """
    manager = LollmsTTMBindingManager()
    names = _available_ttm_bindings()
    default = os.environ.get("MUSIC_STUDIO_DEFAULT_BINDING")
    if not default:
        default = (getattr(current_user, "ttm_binding_model_name", "") or "").split("/")[0]
    name = default if default in names else (names[0] if names else "")

    preset_list: List[Dict[str, Any]] = []
    if name:
        raw_presets: Any = None
        try:
            manager._load_binding(name)
            binding_cls = manager.available_bindings.get(name)
            raw_presets = getattr(binding_cls, "presets", None) if binding_cls else None
            if not raw_presets and binding_cls:
                # Presets may be registered on the instance by the constructor
                # (cheap for preset-only bindings); fall back to instantiation.
                binding = manager.create_binding(name)
                raw_presets = getattr(binding, "presets", None) if binding else None
        except Exception:
            raw_presets = None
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
    ttm = _get_ttm_binding(username, binding_name, model_name)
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
            prompt = (
                payload.description or payload.prompt or settings.get("style_prompt")
                or display_title
            )
            lyrics = payload.lyrics or settings.get("lyrics") or ""
            # LollmsTTMBinding.generate_song(prompt, **kwargs) — the prompt is
            # the musical/style description; lyrics travel as a kwarg.
            result = ttm.generate_song(prompt=prompt, lyrics=lyrics, duration=duration)
        elif payload.mode == "song_from_lyrics":
            if not caps["generate_song_from_lyrics"]:
                raise HTTPException(
                    status_code=400,
                    detail="The active TTM binding cannot infer a song from lyrics.",
                )
            prompt = (
                payload.description or payload.prompt or settings.get("style_prompt")
                or display_title
            )
            lyrics = payload.lyrics or settings.get("lyrics") or ""
            # generate_song_from_lyrics(prompt, lyrics, **kwargs) requires BOTH.
            result = ttm.generate_song_from_lyrics(prompt=prompt, lyrics=lyrics)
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
    ttm = _get_ttm_binding(current_user.username, binding_name, model_name)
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
