
# backend/routers/apps_studio.py
"""
Apps Studio backend.

An **app** is a ``LollmsDiscussion`` tagged with ``app_project_kind == "app"``
in its metadata. The discussion carries the *chat about the code* and its
**artefacts** are the app's files (``index.html`` plus optional data/assets
files), giving every app free versioning, history and revert through the
existing ``LollmsArtefact`` system.

Apps are plain HTML/CSS/JS bundles. They are **not** executed on a per-app
server port anymore: every app is served by the platform's single HTTP server
under its own sub-path,

    /api/apps-studio/serve/<owner>/<slug>/

so an app is reachable in an iframe (or a new tab) with no extra process,
no port allocation and no virtualenv.

Two kinds of projects coexist:

* ``user``  - created by any user, fully editable by its owner.
* ``zoo``   - materialised by an administrator from the Apps Zoo. Every
  authenticated user may *use* it, but only administrators may update it.
"""
import json
import mimetypes
import os
import re
import shutil
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional, Set
from urllib.parse import unquote

from ascii_colors import trace_exception
from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse
from pydantic import BaseModel
from sqlalchemy import func
from sqlalchemy.orm import Session

from backend.config import APPS_ZOO_ROOT_PATH
from backend.db import get_db
from backend.db.models.service import App as DBApp
from backend.discussion import get_user_discussion
from backend.discussion_manager import get_user_discussion_manager
from backend.models import UserAuthDetails
from backend.routers.discussion.artefacts import _normalize_visibility, _resolve_asset_user
from backend.session import (
    get_current_active_user,
    get_current_admin_user,
    get_user_discussion_assets_path,
)

apps_studio_router = APIRouter(
    prefix="/api/apps-studio",
    tags=["Apps Studio"],
)

# The data service (per-app SQLite backend) lives in its own module and mounts
# on the same prefix, so an app's JS uses one base path for everything.
from backend.routers.apps_studio_data import (  # noqa: E402  (circular-safe late import)
    BACKEND_SCHEMA_FILENAME,
    apps_studio_data_router,
)

apps_studio_router.include_router(apps_studio_data_router)

from backend.routers.apps_studio_sharing import build_app_sharing_router  # noqa: E402
from backend.routers.apps_studio_publish import build_app_publish_router  # noqa: E402
from backend.routers.apps_studio_github import build_app_github_router  # noqa: E402
from backend.routers.apps_studio_test import build_app_test_router  # noqa: E402
from backend.routers.apps_studio_console import build_app_console_router  # noqa: E402
from backend.routers.apps_studio_interact import build_app_interact_router  # noqa: E402
from backend.routers.apps_studio_screenshot import build_app_screenshot_router  # noqa: E402
from backend.routers.apps_studio_assets import build_app_assets_router  # noqa: E402
from backend.routers.apps_studio_templates import build_app_templates_router  # noqa: E402
from backend.routers.apps_studio_powers import (  # noqa: E402
    build_app_powers_router,
    build_remote_powers_router,
)

build_app_sharing_router(apps_studio_router)
build_app_publish_router(apps_studio_router)
build_app_github_router(apps_studio_router)
build_app_test_router(apps_studio_router)
build_app_console_router(apps_studio_router)
build_app_screenshot_router(apps_studio_router)
build_app_interact_router(apps_studio_router)
build_app_assets_router(apps_studio_router)
build_app_templates_router(apps_studio_router)
build_app_powers_router(apps_studio_router)
build_remote_powers_router(apps_studio_router)

from backend.routers.apps_studio_multiplayer import build_app_multiplayer_router  # noqa: E402

build_app_multiplayer_router(apps_studio_router)

from backend.routers.apps_studio_export import build_app_export_router  # noqa: E402

build_app_export_router(apps_studio_router)

# Metadata keys.
PROJECT_KIND_KEY = "app_project_kind"
PROJECT_SETTINGS_KEY = "app_project_settings"

APP_FILES_DIRNAME = "app_files"
DEFAULT_ENTRY = "index.html"
TRASH_PREFIX = ".trash/"

# Extensions stored as text artefacts (everything else is a binary workspace asset).
TEXT_EXTENSIONS = {
    ".html", ".htm", ".css", ".js", ".mjs", ".cjs", ".ts", ".jsx", ".tsx", ".vue",
    ".json", ".md", ".txt", ".csv", ".xml", ".svg", ".yml", ".yaml", ".toml",
    ".py", ".sh", ".sql", ".map", ".webmanifest", ".gitignore", ".env",
}

# Extensions that are ALWAYS binary workspace assets, never text artefacts.
# The chat tool-result scanner turns every new file on disk into an artefact,
# including a binary one, whose payload is a human-readable "### Data File
# Generated" stub. Those stubs must never be treated as app files: listing,
# materialising or syncing them overwrites the real PNG/GLB/MP3 on disk with
# prose and breaks the served image.
BINARY_EXTENSIONS = {
    ".png", ".jpg", ".jpeg", ".gif", ".webp", ".avif", ".bmp", ".ico", ".svgz",
    ".mp3", ".wav", ".ogg", ".m4a", ".flac", ".aac", ".opus",
    ".mp4", ".webm", ".mov", ".mkv",
    ".woff", ".woff2", ".ttf", ".otf", ".eot",
    ".glb", ".gltf", ".bin", ".wasm",
    ".zip", ".gz", ".tar", ".7z", ".rar", ".pdf",
    ".docx", ".pptx", ".xlsx", ".odt", ".ods", ".odp",
    ".xlsm", ".sqlite", ".db",
}

# Leading prose markers the chat tool-result scanner writes as a binary stub.
_BINARY_STUB_MARKERS = (
    b"### Data File Generated:",
    b"### Data File Modified:",
    b"### Binary File Detected:",
    b"### Binary File Modified:",
    b"### File Error:",
    b"### Rich Document:",
)

# --------------------------------------------------------------------------- #
# App layout contract
#
# An app is a *single* ``index.html`` (styles and script inlined) plus an
# optional icon, README, license and backend declaration. Keeping the shape
# small is deliberate: the builder has one artefact to author, and the served
# bundle can never drift from what the studio shows.
#
# Files inside this allowlist are the app contract; anything else is a helper
# asset an author explicitly added (kept, but not part of the contract).
# --------------------------------------------------------------------------- #
ENTRY_FILENAME = DEFAULT_ENTRY

# Guardrail only (a warning, never a block): keeps an app lean enough to serve
# and to keep in sync with its artefacts.
MAX_APP_FILES = 200
CONTRACT_FILES = {
    DEFAULT_ENTRY,
    "icon.png",
    "icon.svg",
    "README.md",
    "LICENSE.md",
    "app.backend.json",
}



MIME_OVERRIDES = {
    ".webp": "image/webp",
    ".avif": "image/avif",
    ".wasm": "application/wasm",
    ".mjs": "text/javascript",
    ".js": "text/javascript",
    ".webmanifest": "application/manifest+json",
}


# --------------------------------------------------------------------------- #
# Settings helpers
# --------------------------------------------------------------------------- #
def _slugify(value: str) -> str:
    """Lowercase, dash-separated slug safe to use as a URL path segment."""
    slug = re.sub(r"[^a-z0-9]+", "-", (value or "").lower()).strip("-")
    return slug[:60] or "app"


def _normalize_folders(raw: Any) -> List[str]:
    """Normalise a folder list to sorted, unique, safe relative directories."""
    if not isinstance(raw, list):
        return []
    cleaned: List[str] = []
    for entry in raw:
        try:
            rel = _safe_rel_path(entry).strip("/")
        except HTTPException:
            continue
        if rel and rel not in cleaned:
            cleaned.append(rel)
    return sorted(cleaned)


def _normalize_settings(raw: Any) -> Dict[str, Any]:
    settings = raw if isinstance(raw, dict) else {}
    assets = settings.get("assets")
    return {
        "title": (settings.get("title") or "").strip(),
        "slug": _slugify(settings.get("slug") or settings.get("title") or "app"),
        "description": settings.get("description") or "",
        "entry": settings.get("entry") or DEFAULT_ENTRY,
        "source": "zoo" if settings.get("source") == "zoo" else "user",
        "zoo_repository": settings.get("zoo_repository"),
        "zoo_folder": settings.get("zoo_folder"),
        "version": settings.get("version"),
        "files_rev": settings.get("files_rev") or "",
        "assets": [str(a) for a in assets if str(a).strip()] if isinstance(assets, list) else [],
        # Empty folders the author created in the FILES tree. Folders that hold
        # at least one file are derived from the file paths; this list keeps the
        # *empty* ones alive across materialize/prune.
        "folders": _normalize_folders(settings.get("folders")),
        # Optional data-URI icon carried over from a zoo install / manual upload.
        # Kept as-is (already base64) so the studio card can render it directly.
        "icon": settings.get("icon") or None,
    }


def _read_settings(discussion) -> Dict[str, Any]:
    metadata = discussion.metadata or {}
    settings = _normalize_settings(metadata.get(PROJECT_SETTINGS_KEY))
    if not settings["title"]:
        settings["title"] = metadata.get("title") or f"App {str(discussion.id)[:8]}"
    # Binary assets also live in an on-disk manifest. The discussion metadata
    # blob is a JSON snapshot flushed by whichever discussion object commits
    # last: the companion's own discussion object can write a STALE
    # `app_project_settings` (assets: []) right after a tool registered a new
    # texture, silently un-registering it and letting the prune delete the PNG.
    # Unioning with the disk manifest makes asset registration durable.
    for asset in _read_asset_manifest(discussion):
        if asset not in settings["assets"]:
            settings["assets"].append(asset)
    for folder in _read_folder_manifest(discussion):
        if folder not in settings["folders"]:
            settings["folders"].append(folder)
    return settings


def _asset_manifest_path(discussion) -> Optional[Path]:
    """Absolute path of the app's on-disk asset manifest (outside the served root)."""
    try:
        owner = _owner_of(discussion)
        project_dir = get_user_discussion_assets_path(owner) / str(discussion.id)
        return (project_dir / ".app_assets.json").resolve()
    except Exception:
        return None


def _read_manifest_doc(discussion) -> Dict[str, Any]:
    """Read the durable manifest document (assets + empty folders). Never raises."""
    path = _asset_manifest_path(discussion)
    if path is None:
        return {"assets": [], "folders": []}
    try:
        if not path.is_file():
            return {"assets": [], "folders": []}
        raw = json.loads(path.read_text(encoding="utf-8") or "[]")
    except Exception:
        return {"assets": [], "folders": []}
    if isinstance(raw, list):
        # Legacy manifest: a bare asset list.
        return {"assets": raw, "folders": []}
    if not isinstance(raw, dict):
        return {"assets": [], "folders": []}
    return {"assets": raw.get("assets") or [], "folders": raw.get("folders") or []}


def _read_asset_manifest(discussion) -> List[str]:
    """Read the durable binary-asset list (best effort, never raises)."""
    cleaned = []
    for entry in _read_manifest_doc(discussion)["assets"]:
        rel = _normalize_asset_path(entry)
        if rel and rel not in cleaned:
            cleaned.append(rel)
    return cleaned


def _read_folder_manifest(discussion) -> List[str]:
    """Read the durable empty-folder list (best effort, never raises)."""
    return _normalize_folders(_read_manifest_doc(discussion)["folders"])


def _write_manifest_doc(discussion, assets: List[str], folders: List[str]) -> None:
    """Persist the durable manifest document (atomic, best effort)."""
    path = _asset_manifest_path(discussion)
    if path is None:
        return
    cleaned_assets: List[str] = []
    for entry in assets or []:
        rel = _normalize_asset_path(entry)
        if rel and rel not in cleaned_assets:
            cleaned_assets.append(rel)
    doc = {"assets": cleaned_assets, "folders": _normalize_folders(folders)}
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(doc, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, path)
    except OSError as exc:
        trace_exception(exc)


def _write_asset_manifest(discussion, assets: List[str]) -> None:
    """Persist the durable binary-asset list, keeping the folder list intact."""
    _write_manifest_doc(discussion, assets, _read_folder_manifest(discussion))


def _sync_asset_manifest(discussion, settings: Dict[str, Any]) -> None:
    """
    Fold settings["assets"] into the durable manifest (union, never shrink).

    A stale discussion snapshot can legitimately flush an older, shorter asset
    list; treating it as authoritative would re-open the lost-update hole. Only
    an explicit removal (``_remove_asset``) may drop an entry from the manifest.
    """
    merged = list(_read_asset_manifest(discussion))
    for asset in settings.get("assets") or []:
        rel = _normalize_asset_path(asset)
        if rel and rel not in merged:
            merged.append(rel)
    _write_asset_manifest(discussion, merged)


def _remove_asset(discussion, relative: str) -> None:
    """Explicitly drop an asset from the durable manifest (real deletion)."""
    rel = _normalize_asset_path(relative)
    if not rel:
        return
    current = _read_asset_manifest(discussion)
    remaining = [a for a in current if a != rel]
    _write_asset_manifest(discussion, remaining)


def _write_settings(discussion, settings: Dict[str, Any]) -> None:
    discussion.set_metadata_item(PROJECT_SETTINGS_KEY, settings)
    _sync_asset_manifest(discussion, settings)
    # Title/slug/entry live here, so the slug->project cache must not outlive a
    # settings change. Owned by the caller's user; a miss is harmless.
    try:
        _invalidate_project_cache(_owner_of(discussion))
    except Exception:
        _invalidate_project_cache()


def _bump_files_rev(settings: Dict[str, Any]) -> Dict[str, Any]:
    settings["files_rev"] = uuid.uuid4().hex
    return settings


# --------------------------------------------------------------------------- #
# Workspace / filesystem helpers
# --------------------------------------------------------------------------- #
def _files_root(username: str, project_id: str) -> Path:
    return get_user_discussion_assets_path(username) / project_id / APP_FILES_DIRNAME


def _ensure_project_workspace(username: str, discussion, project_id: str) -> Path:
    """Point the discussion at its dedicated workspace and return the files root."""
    workspace = get_user_discussion_assets_path(username) / project_id
    try:
        current = discussion.get_workspace_data_path()
        if not current or Path(current).resolve() != workspace.resolve():
            discussion.set_workspace_path(str(workspace))
            discussion.commit()
    except Exception as exc:
        trace_exception(exc)
    root = workspace / APP_FILES_DIRNAME
    root.mkdir(parents=True, exist_ok=True)
    return root


def _safe_rel_path(raw: str) -> str:
    """Reject traversal and absolute paths; return a normalized POSIX relative path."""
    decoded = unquote(unquote(raw or "")).replace("\\", "/").strip()
    if not decoded:
        raise HTTPException(status_code=400, detail="A file path is required.")
    if "\x00" in decoded or decoded.startswith("/") or re.match(r"^[A-Za-z]:", decoded):
        raise HTTPException(status_code=403, detail="Path traversal detected.")
    parts = [p for p in decoded.split("/") if p not in ("", ".")]
    if any(p == ".." for p in parts):
        raise HTTPException(status_code=403, detail="Path traversal detected.")
    if not parts:
        raise HTTPException(status_code=400, detail="Invalid file path.")
    normalised = "/".join(parts)
    return _normalise_artefact_path(normalised) or normalised


def _is_text_path(path: str) -> bool:
    suffix = Path(path).suffix.lower()
    if not suffix:
        return True
    return suffix in TEXT_EXTENSIONS


def _is_binary_extension(path: str) -> bool:
    """True when ``path`` names a binary asset (never a text artefact)."""
    return Path(path or "").suffix.lower() in BINARY_EXTENSIONS


def _looks_like_binary_stub(data: bytes) -> bool:
    """True when ``data`` is the prose placeholder written for a binary file.

    The chat scanner records a text stub such as ``### Data File Generated:
    `textures/a.png``` for every binary it discovers. That text must never be
    served in place of the real bytes.
    """
    if not data:
        return False
    head = data[:96].lstrip()
    return any(head.startswith(marker) for marker in _BINARY_STUB_MARKERS)


def _purge_binary_artefacts(discussion) -> int:
    """
    Drop binary-extension artefacts (chat-tool stubs) from the app's store.

    App binaries are workspace assets tracked in ``settings["assets"]``; an
    artefact bearing a binary extension is always a scanner-produced stub whose
    only effect is to overwrite the real file on the next workspace sync. They
    are removed so they can never be materialised, listed or synced again.

    Returns the number of removed artefacts.
    """
    removed = 0
    try:
        artefacts = discussion.list_artefacts() or []
    except Exception as exc:
        trace_exception(exc)
        return 0
    seen_titles = set()
    text_candidates = []
    for art in artefacts:
        title = str(art.get("title") or "")
        if not title or title.startswith(TRASH_PREFIX) or title in seen_titles:
            continue
        path = _normalise_artefact_path(title)
        if not path or not _is_binary_extension(path):
            continue
        seen_titles.add(title)
        # The stub is only junk: a text artefact with a binary extension. A
        # legitimately stored text file (e.g. an entry whose extension is not
        # binary at all) is never touched.
        text_candidates.append((title, path))
    for title, path in text_candidates:
        try:
            # Get the artefact by its stored title (may carry an `app_files/`
            # prefix) and drop it from the live tree.
            live = None
            try:
                live = discussion.get_artefact(title=title)
            except Exception:
                live = None
            if live is None:
                # Try the normalised path too (older records).
                try:
                    live = discussion.get_artefact(title=path)
                except Exception:
                    live = None
            if live is not None and not _artefact_is_binary_stub(live):
                # A binary artefact that carries a real image payload (e.g. a
                # generation the LLM should see) is kept; only prose stubs go.
                continue
            discussion.artefacts.remove(title)
            if path != title:
                try:
                    discussion.artefacts.remove(path)
                except Exception:
                    pass
            removed += 1
        except Exception as exc:
            trace_exception(exc)
    return removed


def _artefact_is_binary_stub(art: Dict[str, Any]) -> bool:
    """True when a binary-extension artefact only holds a scanner prose stub."""
    content = art.get("content")
    if isinstance(content, str) and content.strip().startswith(tuple(
        m.decode("utf-8", "ignore") for m in _BINARY_STUB_MARKERS
    )):
        return True
    # No textual stub → inspect any attached base64 image payloads. A real
    # image starts with its magic bytes; a stub image is base64 of the prose.
    images = art.get("images") or []
    if images:
        try:
            import base64
            raw = base64.b64decode(str(images[0])[:256] + "=" * (-len(str(images[0])[:256]) % 4), validate=False)
        except Exception:
            raw = b""
        if not raw or _looks_like_binary_stub(raw):
            return True
        # Real image magic: PNG / JPEG / GIF / WEBP / BMP.
        if raw.startswith(b"\x89PNG") or raw.startswith(b"\xff\xd8\xff") or raw.startswith(b"GIF8") or raw[:4] == b"RIFF" or raw.startswith(b"BM"):
            return False
        return True
    # No content and no payload — harmless either way, purge so the listing is clean.
    return True


def _artefact_type_for(path: str) -> str:
    return "code" if Path(path).suffix.lower() in {
        ".html", ".htm", ".css", ".js", ".mjs", ".ts", ".jsx", ".tsx", ".vue",
        ".py", ".sh", ".sql", ".json", ".xml",
    } else "document"


def _is_contract_file(path: str) -> bool:
    """True for the files that make up the documented app contract."""
    return path in CONTRACT_FILES


def validate_app_layout(paths: List[str]) -> List[str]:
    """
    Check an app's file set against the contract.

    Multi-file apps are allowed â€” ``index.html`` may reference sibling
    ``.css``/``.js`` files and further ``.html`` documents â€” because every request
    is confined to the app's own served root (see ``_resolve_within_root``). The
    only hard requirement is a resolvable entry document; everything else is a
    warning so a half-built app stays editable.
    """
    warnings: List[str] = []
    normalised = {p.replace("\\", "/").lstrip("./") for p in paths}

    if ENTRY_FILENAME not in normalised:
        warnings.append(
            f"Missing '{ENTRY_FILENAME}': an app needs an entry document."
        )

    if len(normalised) > MAX_APP_FILES:
        warnings.append(
            f"This app has {len(normalised)} files; keep it lean "
            f"(limit {MAX_APP_FILES})."
        )

    return warnings


# --------------------------------------------------------------------------- #
# Artefact (file) helpers
# --------------------------------------------------------------------------- #
def _normalise_artefact_path(title: str) -> str:
    """
    Canonicalise an app-file artefact title.

    The app's files are named by their app-relative path (``index.html``), while
    the files root on disk is ``<project>/app_files``. The builder model sees
    that folder name and now and then prefixes its artefact ids with it
    (``app_files/index.html``), so the same file ends up stored twice under two
    titles and the Files panel lists a phantom ``app_files/`` subfolder. Strip
    the storage prefix so every consumer works on one canonical path.
    """
    raw = str(title or "").replace("\\", "/").strip()
    while raw.startswith("./"):
        raw = raw[2:]
    while True:
        previous = raw
        for prefix in (f"{APP_FILES_DIRNAME}/", f"/{APP_FILES_DIRNAME}/"):
            if raw.startswith(prefix):
                raw = raw[len(prefix):]
            elif raw == APP_FILES_DIRNAME:
                raw = ""
        if raw == previous:
            break
    return raw.strip("/")


def _list_file_artefacts(discussion) -> Dict[str, Dict[str, Any]]:
    files: Dict[str, Dict[str, Any]] = {}
    try:
        for art in discussion.list_artefacts() or []:
            title = str(art.get("title") or "")
            if not title or title.startswith(TRASH_PREFIX):
                continue
            path = _normalise_artefact_path(title)
            if not path:
                continue
            # Binaries are workspace assets (settings["assets"]), never files.
            # A binary-extension artefact is a chat-tool stub: ignore it.
            if not _is_text_path(path):
                continue
            existing = files.get(path)
            if existing is None or (art.get("version") or 0) > (existing.get("version") or 0):
                files[path] = art
    except Exception as exc:
        trace_exception(exc)
    return files


def _write_text_file(
    discussion, path: str, content: str, author: str, active: bool = False
) -> None:
    """
    Create or update one text artefact, keeping the artefact history.

    ``active=True`` loads the file into the discussion's context, which is how
    the app's own chat receives the app it is working on: the builder must see
    ``index.html`` (and the backend declaration) to change them coherently.
    """
    path = _normalise_artefact_path(path) or path
    existing = None
    try:
        existing = discussion.get_artefact(title=path)
    except Exception:
        existing = None
    if existing:
        discussion.artefacts.update(
            title=path,
            new_content=content,
            bump_version=True,
            active=active,
        )
    else:
        discussion.add_artefact(
            path,
            content,
            author=author,
            active=active,
            artefact_type=_artefact_type_for(path),
        )


# Files the app-builder chat must always see: the entry document it edits and
# the backend declaration it must respect.
_CONTEXT_FILES = {
    DEFAULT_ENTRY,
    "app.backend.json",
    "BACKEND.md",
    "ASSETS.md",
    "README.md",
}


def _is_context_file(path: str) -> bool:
    """True for files that must always be loaded into the app-builder context."""
    return path in _CONTEXT_FILES






def _soft_delete_file(discussion, path: str) -> bool:
    """
    Archive one file artefact under ``.trash/`` and drop it from the live tree.

    The archived copy keeps the last content (and therefore its version chain),
    so an accidental deletion stays recoverable from the discussion history.
    """
    try:
        live = discussion.get_artefact(title=path)
    except Exception:
        live = None
    if not live:
        return False

    try:
        _write_text_file(discussion, f"{TRASH_PREFIX}{path}", live.get("content") or "", "system")
        discussion.artefacts.remove(path)
    except Exception as exc:
        trace_exception(exc)
        return False
    return True


def _files_fingerprint(settings: Dict[str, Any], artefacts: Dict[str, Dict[str, Any]]) -> str:
    """
    Identity of the file set currently backing an app.

    Derived from artefact **versions** (not from a manually bumped revision):
    the project companion writes through the artefact system directly, so only
    the version chain is guaranteed to move whenever the agent edits a file. A
    revision-only marker would keep serving the pre-generation tree.
    """
    parts = [f"rev={settings.get('files_rev') or ''}"]
    for path in sorted(artefacts):
        art = artefacts.get(path) or {}
        parts.append(f"{path}@{art.get('version')}")
    for asset in sorted(settings.get("assets") or []):
        parts.append(f"asset:{asset}")
    for folder in sorted(settings.get("folders") or []):
        parts.append(f"folder:{folder}")
    return "\n".join(parts)


def _materialize_files(username: str, discussion, project_id: str, force: bool = False) -> Path:
    """
    Mirror the project's text artefacts onto disk so the static server (and any
    relative ``src``/``href`` in the app) can read them.

    A ``.files_rev`` marker stores the fingerprint of the tree it produced;
    a matching fingerprint skips the copy entirely, so serving stays cheap.
    """
    settings = _read_settings(discussion)
    root = _ensure_project_workspace(username, discussion, project_id)
    marker = root / ".files_rev"

    # Fast path: a burst of concurrent sub-resource requests (the preview iframe
    # fires the entry + every asset + the icon at once) all land here within a
    # few milliseconds. If this project was materialised moments ago and the
    # root still exists, trust it verbatim instead of re-listing the artefacts
    # for each request.
    if not force and root.is_dir() and _materialized_recently(project_id):
        return root

    # Hot path (every asset request: icon, textures, scripts): build the file
    # fingerprint from ONE artefact listing and, when it matches the last
    # materialisation we performed for this project, return immediately. The
    # previous code also ran `_purge_binary_artefacts` (a second `list_artefacts`
    # plus a per-binary `get_artefact`), re-stat\'d every asset and re-read the
    # marker on *every* request, which is exactly what made a local icon load
    # crawl. Binary-stub artefacts are skipped by `_list_file_artefacts`, so they
    # never alter the fingerprint; purge only needs to run on the cold path.
    artefacts = _list_file_artefacts(discussion)
    fingerprint = _files_fingerprint(settings, artefacts)

    if not force:
        memo = _materialized_signature(project_id)
        if memo == fingerprint and root.is_dir():
            return root
        try:
            if marker.read_text(encoding="utf-8").strip() == fingerprint:
                # A matching fingerprint only proves the *set* is unchanged; it
                # says nothing about the registered binaries still being on disk.
                # Re-materialise when any registered asset is missing so a lost
                # PNG is healed (and reported) instead of served as a 404.
                missing = [
                    a for a in (settings.get("assets") or [])
                    if not (root / a).resolve().is_file()
                ]
                if not missing:
                    _remember_materialized(project_id, fingerprint)
                    return root
        except OSError:
            pass

    # Cold path: drop any chat-tool binary stub BEFORE writing files, otherwise a
    # stub artefact would be re-materialised over the real PNG/GLB/MP3.
    if _purge_binary_artefacts(discussion):
        try:
            discussion.commit()
        except Exception:
            pass

    # Empty folders the author created: make them on disk and keep them in the
    # prune set so the tree survives a re-materialise.
    keep_folders: Set[Path] = set()
    for folder in settings.get("folders") or []:
        folder_path = (root / folder).resolve()
        if not folder_path.is_relative_to(root.resolve()):
            continue
        try:
            folder_path.mkdir(parents=True, exist_ok=True)
            keep_folders.add(folder_path)
        except OSError as exc:
            trace_exception(exc)

    keep: Set[Path] = set()
    for path, art in artefacts.items():
        # Binary files (png/jpg/webp/glb/mp3/...) are stored as workspace assets,
        # never as text artefacts. A stray text artefact carrying a binary
        # extension (e.g. a tool-result "### Data File Generated" stub) must not
        # be written to disk: doing so overwrites the real binary with prose and
        # breaks the served image. Skip anything that is not a text path.
        if not _is_text_path(path):
            continue
        try:
            payload = discussion.get_artefact(title=path)
        except Exception:
            payload = None
        content = (payload or art or {}).get("content")
        if content is None:
            continue
        target = (root / path).resolve()
        if not target.is_relative_to(root.resolve()):
            continue
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content, encoding="utf-8")
            keep.add(target)
        except OSError as exc:
            trace_exception(exc)

    # Uploaded binary assets are not artefacts: they are tracked by settings and
    # must survive pruning, so add every existing asset path to the keep set.
    assets = list(settings.get("assets") or [])
    assets_changed = False
    surviving_assets = []
    for asset in assets:
        asset_path = (root / asset).resolve()
        if not asset_path.is_relative_to(root.resolve()):
            continue
        if not asset_path.is_file():
            # A registered asset whose bytes are gone would 404 forever (and the
            # game silently renders a broken sprite). Heal it first: a real image
            # may have been parked in the quarantine folder by an earlier prune,
            # or may still live elsewhere in the project workdir.
            healed = _heal_missing_asset(root, asset_path, asset)
            if healed is None:
                surviving_assets.append(asset)
                continue
            asset_path = healed
        try:
            head = asset_path.read_bytes()[:128]
        except OSError:
            head = b""
        if _looks_like_binary_stub(head):
            # The real bytes were overwritten by a chat-tool stub (prose, not an
            # image). Never DELETE a user-visible file here: move it to the
            # quarantine folder inside the project so it is out of the served
            # tree but still recoverable, and keep the asset entry so the author
            # knows the file still needs regenerating.
            _quarantine_stub_file(root, asset_path, asset)
            assets_changed = True
            continue
        keep.add(asset_path)
        surviving_assets.append(asset)

    if assets_changed:
        settings["assets"] = surviving_assets
        _write_settings(discussion, settings)
        try:
            discussion.commit()
        except Exception:
            pass

    _prune_stale_files(root, keep, keep_folders)

    try:
        marker.write_text(fingerprint, encoding="utf-8")
    except OSError:
        pass
    _remember_materialized(project_id, fingerprint)
    return root


def _stub_quarantine_dir(root: Path) -> Path:
    """Where corrupt (stub-overwritten) binaries are parked instead of deleted."""
    return (root.parent / ".stub_quarantine").resolve()


def _quarantine_stub_file(root: Path, asset_path: Path, relative: str) -> Optional[Path]:
    """
    Move a stub-overwritten binary out of the served tree, never deleting it.

    A file whose bytes are a prose stub is unusable as an image, but removing it
    outright is destructive. It is relocated under ``<project>/.stub_quarantine``
    (outside the served root) so the serve path 404s honestly while the bytes
    remain on disk for inspection/recovery.
    """
    try:
        quarantine = _stub_quarantine_dir(root)
        target = (quarantine / relative).resolve()
        if not target.is_relative_to(quarantine):
            return None
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.exists():
            # Unique suffix so repeated quarantines never clobber each other.
            target = target.with_name(f"{target.stem}.{uuid.uuid4().hex[:8]}{target.suffix}")
        shutil.move(str(asset_path), str(target))
        return target
    except Exception as exc:
        trace_exception(exc)
        return None


def _resolve_quarantined_asset(root: Path, requested: str) -> Optional[Path]:
    """
    Recover a binary that was parked in the project's quarantine folder.

    ``_prune_stale_files`` and the stub check move a binary out of the served
    tree when they cannot prove it is still registered. A real image that was
    quarantined a moment before its registration landed then 404s forever even
    though its bytes are still on disk. Before an honest 404, look for the
    requested file in ``<project>/.stub_quarantine`` -- first at the same
    relative path, then by basename -- and serve it back if it is a real image
    (a genuine PNG/JPEG/WebP/GIF, never a prose stub).
    """
    try:
        quarantine = _stub_quarantine_dir(root)
        if not quarantine.is_dir():
            return None
        wanted = Path(_safe_rel_path(requested))

        direct = (quarantine / wanted).resolve()
        if direct.is_relative_to(quarantine) and direct.is_file():
            return direct if not _looks_like_binary_stub(direct.read_bytes()[:96]) else None

        name = wanted.name
        for candidate in quarantine.rglob(name):
            if not candidate.is_file():
                continue
            resolved = candidate.resolve()
            if not resolved.is_relative_to(quarantine):
                continue
            try:
                head = resolved.read_bytes()[:96]
            except OSError:
                continue
            if not _looks_like_binary_stub(head):
                return resolved
    except HTTPException:
        return None
    except Exception as exc:
        trace_exception(exc)
    return None


def _heal_missing_asset(root: Path, asset_path: Path, relative: str) -> Optional[Path]:
    """
    Restore a registered asset whose bytes are no longer at its canonical path.

    Two recoverable sources are tried, in order:

    1. a genuinely-binary copy parked in the project's quarantine folder
       (``.stub_quarantine``) -- same relative path first, then same basename;
    2. a binary with the same basename anywhere else in the project workdir
       (e.g. the project root), copied into the canonical served path.

    Returns the healed path (now on disk at ``asset_path``) or ``None`` when no
    recoverable copy exists. A prose stub is never restored -- it is not an image.
    """
    try:
        quarantine = _stub_quarantine_dir(root)
        wanted = Path(_safe_rel_path(relative))
        sources: List[Path] = []
        if quarantine.is_dir():
            direct = (quarantine / wanted).resolve()
            if direct.is_relative_to(quarantine) and direct.is_file():
                sources.append(direct)
            sources.extend(
                c.resolve() for c in quarantine.rglob(wanted.name) if c.is_file()
            )
        # Fall back to the rest of the project workdir (root.parent): a generated
        # image may still sit beside the served root under the same basename.
        for candidate in root.parent.rglob(wanted.name):
            if candidate.is_file():
                sources.append(candidate.resolve())
        for source in sources:
            if not source.is_file():
                continue
            try:
                head = source.read_bytes()[:96]
            except OSError:
                continue
            if _looks_like_binary_stub(head):
                continue
            asset_path.parent.mkdir(parents=True, exist_ok=True)
            try:
                shutil.copyfile(str(source), str(asset_path))
            except OSError as exc:
                trace_exception(exc)
                continue
            # A healed asset is real again; drop the stale quarantined copy so a
            # later prune cannot resurrect/duplicate it.
            if quarantine.is_dir() and source.resolve().is_relative_to(quarantine):
                try:
                    source.unlink()
                except OSError:
                    pass
            return asset_path
    except HTTPException:
        return None
    except Exception as exc:
        trace_exception(exc)
    return None


def _prune_stale_files(root: Path, keep: Set[Path], keep_folders: Optional[Set[Path]] = None) -> None:
    """
    Remove on-disk files that no longer belong to the project.

    ``keep`` must list every path that is still valid: text artefacts that were
    just written plus the registered binary assets. Anything else under the
    served root is a leftover (a deleted file, or a file removed upstream in the
    zoo) and would otherwise keep being served from a stale copy.
    """
    marker = (root / ".files_rev").resolve()
    for candidate in root.rglob("*"):
        if not candidate.is_file():
            continue
        resolved = candidate.resolve()
        if resolved == marker or resolved in keep:
            continue
        if _is_binary_extension(candidate.name):
            # Never silently delete a binary (PNG/GLB/MP3/...): a binary may be
            # a user asset whose registration lagged behind the prune. Park it
            # in the quarantine folder so it is out of the served tree (so a
            # stale copy is not served) yet still recoverable on disk.
            try:
                _quarantine_stub_file(root, candidate, candidate.relative_to(root).as_posix())
            except Exception as exc:
                trace_exception(exc)
            continue
        try:
            candidate.unlink()
        except OSError as exc:
            trace_exception(exc)

    # Drop directories that became empty, deepest first, but never the root or
    # an author-created folder (which is legitimately allowed to be empty).
    kept_dirs = {d.resolve() for d in (keep_folders or set())}
    for directory in sorted(
        (p for p in root.rglob("*") if p.is_dir()),
        key=lambda p: len(p.parts),
        reverse=True,
    ):
        resolved_dir = directory.resolve()
        if resolved_dir in kept_dirs:
            continue
        if any(resolved_dir == kd or resolved_dir in kd.parents for kd in kept_dirs):
            continue
        try:
            if directory != root and not any(directory.iterdir()):
                directory.rmdir()
        except OSError:
            continue


# --------------------------------------------------------------------------- #
# Project discovery
# --------------------------------------------------------------------------- #
def _iter_metadata_by_id(dm) -> Dict[str, Dict[str, Any]]:
    """Read the app-relevant part of every discussion's row.

    Reading the whole ``discussion_metadata`` column and JSON-decoding it is
    prohibitively expensive: the column carries the complete ``_artefacts``
    payload (up to ~15 MB for a single discussion, ~133 MB for the admin
    account), and ``dm.list_discussions()`` ALSO JSON-decodes that column for
    every row — together that made the studio's app list take ~2.4 s before it
    could answer. Only ``app_project_kind`` / ``app_project_settings`` / title
    matter here, so they are projected with SQL ``json_extract`` (JSON1),
    together with the two timestamps the caller needs. When JSON1 is
    unavailable the old full read is kept as a fallback.
    """
    result: Dict[str, Dict[str, Any]] = {}
    try:
        with dm.get_session() as s_meta:
            model = dm.DiscussionModel
            cols = model.__table__.c
            try:
                rows = s_meta.query(
                    cols.id,
                    cols.created_at,
                    cols.updated_at,
                    func.json_extract(
                        cols.discussion_metadata,
                        "$." + PROJECT_KIND_KEY,
                    ).label("kind"),
                    func.json_extract(
                        cols.discussion_metadata,
                        "$.title",
                    ).label("title"),
                    func.json_extract(
                        cols.discussion_metadata,
                        "$." + PROJECT_SETTINGS_KEY,
                    ).label("settings"),
                ).all()
                for d_id, created, updated, kind, title, settings in rows:
                    parsed = {}
                    if isinstance(settings, str):
                        try:
                            parsed = json.loads(settings)
                        except Exception:
                            parsed = {}
                    result[d_id] = {
                        PROJECT_KIND_KEY: kind,
                        "title": title,
                        PROJECT_SETTINGS_KEY: parsed if isinstance(parsed, dict) else {},
                        "created_at": created,
                        "updated_at": updated,
                    }
                return result
            except Exception:
                # JSON1 unavailable (or the column is not valid JSON everywhere):
                # fall back to the full in-Python decode.
                result = {}
            for d_id, created, updated, raw_meta in s_meta.query(
                cols.id,
                cols.created_at,
                cols.updated_at,
                cols.discussion_metadata,
            ).all():
                if isinstance(raw_meta, str):
                    try:
                        raw_meta = json.loads(raw_meta)
                    except Exception:
                        raw_meta = {}
                entry = raw_meta if isinstance(raw_meta, dict) else {}
                entry["created_at"] = created
                entry["updated_at"] = updated
                result[d_id] = entry
    except Exception as exc:
        trace_exception(exc)
    return result


def _list_user_projects(username: str) -> List[Dict[str, Any]]:
    """Every app project owned by ``username`` (tagged discussions)."""
    projects: List[Dict[str, Any]] = []
    try:
        dm = get_user_discussion_manager(username)
        metadata_by_id = _iter_metadata_by_id(dm)
        for discussion_id, meta in metadata_by_id.items():
            if not isinstance(meta, dict) or meta.get(PROJECT_KIND_KEY) != "app":
                continue
            settings = _normalize_settings(meta.get(PROJECT_SETTINGS_KEY))
            if not settings["title"]:
                settings["title"] = meta.get("title") or f"App {str(discussion_id)[:8]}"
            created = meta.get("created_at")
            updated = meta.get("updated_at")
            projects.append({
                "id": discussion_id,
                "settings": settings,
                "created_at": str(created) if created else None,
                "updated_at": str(updated) if updated else None,
            })
    except Exception as exc:
        trace_exception(exc)
    return projects


# Slug resolution used to re-scan every discussion of the user on *every* data
# request (6 requests paid it 6 times, and each pass re-reads and JSON-decodes
# the metadata of the whole list). Entries are short-lived, a miss always
# refreshes before giving up, and settings writes drop the entry outright, so a
# stale hit can never hide an app the user just created or renamed.
import threading as _threading  # local alias: this module may not import it
import time as _time

_PROJECT_CACHE_TTL_SECONDS = 20.0
_PROJECT_CACHE: Dict[str, "tuple[float, List[Dict[str, Any]]]"] = {}
_PROJECT_CACHE_GUARD = _threading.Lock()

# Per-project memo of the last fingerprint actually materialised to disk.
# `_materialize_files` is hit for *every* sub-resource served (icon, textures,
# scripts), so re-deriving whether the disk tree is current used to cost two
# `list_artefacts()` passes, a per-binary `get_artefact()` and a stat of every
# asset on each request. The fingerprint is still recomputed cheaply from the
# single artefact listing the caller already needs; this memo only lets a
# matching fingerprint skip the marker read and the asset existence sweep.
_MATERIALIZE_MEMO: Dict[str, "tuple[str, float]"] = {}
_MATERIALIZE_MEMO_GUARD = _threading.Lock()
# A freshly materialised tree is trusted verbatim for a very short window so a
# burst of concurrent sub-resource requests (entry + N assets + icon, all fired
# at once when the preview iframe loads) does not each re-list the artefacts.
# Bounded to well under a second so a companion edit is still picked up on the
# next request after the window.
_MATERIALIZE_TRUST_SECONDS = 0.75


def _materialized_signature(project_id: str) -> Optional[str]:
    """Return the last fingerprint materialised for ``project_id`` (or None)."""
    with _MATERIALIZE_MEMO_GUARD:
        entry = _MATERIALIZE_MEMO.get(str(project_id))
        return entry[0] if entry else None


def _materialized_recently(project_id: str) -> bool:
    """True when ``project_id`` was materialised within the trust window."""
    now = _time.monotonic()
    with _MATERIALIZE_MEMO_GUARD:
        entry = _MATERIALIZE_MEMO.get(str(project_id))
        return bool(entry) and (now - entry[1]) < _MATERIALIZE_TRUST_SECONDS


def _remember_materialized(project_id: str, fingerprint: str) -> None:
    """Record that ``fingerprint`` is current for ``project_id``."""
    with _MATERIALIZE_MEMO_GUARD:
        _MATERIALIZE_MEMO[str(project_id)] = (fingerprint, _time.monotonic())


def _forget_materialized(project_id: str) -> None:
    """Invalidate the materialisation memo for ``project_id`` (best effort)."""
    with _MATERIALIZE_MEMO_GUARD:
        _MATERIALIZE_MEMO.pop(str(project_id), None)


def _invalidate_project_cache(username: Optional[str] = None) -> None:
    """Forget cached project lists (all users when ``username`` is None)."""
    with _PROJECT_CACHE_GUARD:
        if username is None:
            _PROJECT_CACHE.clear()
        else:
            _PROJECT_CACHE.pop(username, None)


def _cached_user_projects(username: str) -> List[Dict[str, Any]]:
    """``_list_user_projects`` with a short TTL, so hot paths stop re-scanning."""
    now = _time.monotonic()
    with _PROJECT_CACHE_GUARD:
        entry = _PROJECT_CACHE.get(username)
        if entry is not None and now - entry[0] < _PROJECT_CACHE_TTL_SECONDS:
            return entry[1]

    projects = _list_user_projects(username)
    with _PROJECT_CACHE_GUARD:
        _PROJECT_CACHE[username] = (now, projects)
    return projects


def _find_project_id_by_slug(username: str, slug: str) -> Optional[str]:
    for project in _cached_user_projects(username):
        if project["settings"]["slug"] == slug:
            return project["id"]

    # A miss can simply mean the cache predates a create or a slug change, so
    # refresh exactly once before reporting the app as absent.
    _invalidate_project_cache(username)
    for project in _cached_user_projects(username):
        if project["settings"]["slug"] == slug:
            return project["id"]
    return None


def _load_project(username: str, project_id: str):
    """Load an app-project discussion for ``username``, validating its kind."""
    discussion = get_user_discussion(username, project_id, create_if_missing=False)
    if not discussion:
        raise HTTPException(status_code=404, detail="App project not found.")
    if (discussion.metadata or {}).get(PROJECT_KIND_KEY) != "app":
        raise HTTPException(status_code=400, detail="Not an app project.")
    return discussion


def _is_zoo_source(discussion) -> bool:
    """True when this project is an admin-installed system (zoo) app."""
    try:
        return _read_settings(discussion).get("source") == "zoo"
    except Exception:
        return False




def _unique_slug(username: str, base: str, ignore_id: Optional[str] = None) -> str:
    taken = {
        p["settings"]["slug"]
        for p in _list_user_projects(username)
        if p["id"] != ignore_id
    }
    slug = _slugify(base)
    candidate, counter = slug, 2
    while candidate in taken:
        candidate = f"{slug}-{counter}"
        counter += 1
    return candidate


# --------------------------------------------------------------------------- #
# Public view models
# --------------------------------------------------------------------------- #
def app_serve_url(owner: str, slug: str) -> str:
    """Canonical sub-path URL of an app (relative to the platform origin)."""
    return f"/api/apps-studio/serve/{owner}/{slug}/"


def _backend_summary(discussion) -> Dict[str, Any]:
    """Declared backend schema for the UI, or an empty shell when undeclared."""
    from backend.routers.apps_studio_data import parse_backend_schema
    from backend.routers.apps_studio_data import SchemaError

    try:
        artefact = discussion.get_artefact(title=BACKEND_SCHEMA_FILENAME)
    except Exception:
        artefact = None
    raw = (artefact or {}).get("content") or ""
    try:
        schema = parse_backend_schema(raw)
    except SchemaError as exc:
        return {"declared": False, "scope": "user", "tables": [], "error": str(exc)}
    return {
        "declared": bool(schema["tables"]),
        "scope": schema["scope"],
        "error": None,
        "tables": [
            {"name": table["name"], "columns": table["columns"]}
            for table in schema["tables"].values()
        ],
    }


def _asset_bytes_available(owner: str, discussion, asset: str) -> bool:
    """
    True when a registered binary asset can actually be served right now.

    Mirrors ``serve_app``'s exact resolution order -- canonical served path,
    the quarantine folder, then the project-workdir fallback -- so the file
    tree's MISSING flag agrees with what a request for the asset would really
    return. A nested asset that is only reachable through the workdir fallback
    is genuinely servable (the game renders it), so it must not be flagged.
    """
    try:
        root = _files_root(owner, str(discussion.id))
        relative = _safe_rel_path(asset)
        direct = (root / relative).resolve()
        if direct.is_relative_to(root.resolve()) and direct.is_file():
            return True
        if _resolve_quarantined_asset(root, relative) is not None:
            return True
        return _resolve_within_workdir(root.parent, relative) is not None
    except HTTPException:
        return False
    except Exception as exc:
        trace_exception(exc)
        return False


def _content_hash(art: Dict[str, Any]) -> str:
    """Short stable digest of an artefact's *served text*.

    The app preview only needs to reload when the bytes it serves actually
    change.  ``version`` is bumped by metadata-only edits too (e.g. unlocking a
    file for context), which used to force a pointless iframe reload at the end
    of every turn.  Hashing the content keeps that signal honest.
    """
    import hashlib
    text = art.get("logical_content")
    if text is None:
        text = art.get("content")
    if text is None:
        text = ""
    if not isinstance(text, (str, bytes)):
        text = str(text)
    if isinstance(text, str):
        text = text.encode("utf-8", "replace")
    return hashlib.sha1(text).hexdigest()[:16]


def _bundle(discussion, owner: str) -> Dict[str, Any]:
    settings = _read_settings(discussion)
    artefacts = _list_file_artefacts(discussion)
    files = [
        {
            "path": path,
            "version": art.get("version"),
            "content_hash": _content_hash(art),
            "artefact_type": art.get("artefact_type", "document"),
            "binary": False,
            # Visibility tier the companion/workspace can edit, so the file list
            # shows the same FULL / METADATA / TREE_UNLOCKABLE / TREE_LOCKED /
            # HIDDEN state as the main discussion artefacts panel.
            "visibility": _normalize_visibility(art),
        }
        for path, art in sorted(artefacts.items())
    ]
    files.extend(
        {
            "path": asset,
            "version": None,
            "artefact_type": "asset",
            "binary": True,
            "visibility": "FULL",
            # Honest inventory: a registered asset whose bytes are gone (never
            # written, or lost) must be visible as MISSING rather than listed
            # like a working image the studio then fails to preview.
            "available": _asset_bytes_available(owner, discussion, asset),
        }
        for asset in (settings.get("assets") or [])
    )
    slug = settings.get("slug") or "app"
    title = settings.get("title") or settings.get("name") or slug
    return {
        "id": discussion.id,
        "owner": owner,
        "title": title,
        "slug": slug,
        "description": settings.get("description", ""),
        "entry": settings.get("entry") or "index.html",
        "source": settings.get("source") or "user",
        "version": settings.get("version"),
        "zoo_repository": settings.get("zoo_repository"),
        "zoo_folder": settings.get("zoo_folder"),
        "files": files,
        "folders": settings.get("folders") or [],
        "url": app_serve_url(owner, slug),
        "data_url": f"/api/apps-studio/data/{owner}/{slug}",
        "backend": _backend_summary(discussion),
        "layout_warnings": validate_app_layout([entry["path"] for entry in files]),
        "created_at": discussion.created_at.isoformat() if discussion.created_at else None,
        "updated_at": discussion.updated_at.isoformat() if discussion.updated_at else None,
    }


def _project_summary(discussion_id: str, settings: Dict[str, Any], owner: str,
                     db_app: Optional[DBApp] = None) -> Dict[str, Any]:
    """Compact row for the studio sidebar.

    Legacy projects can carry an incomplete ``app_project`` blob (no ``title`` /
    ``slug`` written back). Every field is therefore read defensively and given
    a readable fallback so the sidebar renders instead of showing a blank line.
    """
    title = (settings.get("title") or "").strip()
    slug = (settings.get("slug") or "").strip()
    if not title:
        # Fall back to a humanised slug, then to the discussion id.
        title = slug.replace("-", " ").replace("_", " ").title() if slug else discussion_id
    source = settings.get("source") or ("zoo" if db_app and db_app.zoo_folder else "user")
    return {
        "id": discussion_id,
        "owner": owner,
        "title": title,
        "slug": slug,
        "description": settings.get("description") or "",
        "entry": settings.get("entry") or "index.html",
        "source": source,
        "is_system": source == "zoo",
        "version": settings.get("version") or (db_app.version if db_app else None),
        "zoo_repository": settings.get("zoo_repository") or "",
        "zoo_folder": settings.get("zoo_folder") or "",
        "url": app_serve_url(owner, slug) if slug else "",
        "icon": (db_app.icon if db_app and db_app.icon else None) or settings.get("icon"),
        "db_app_id": db_app.id if db_app else None,
    }
def _can_edit(project_source: str, is_admin: bool, is_owner: bool) -> bool:
    if project_source == "zoo":
        return bool(is_admin)
    return bool(is_owner)


def _assert_can_view_source(source: str, is_admin: bool, is_owner: bool) -> None:
    """
    System (zoo) app SOURCE is admin-only.

    Any authenticated user may *run* a zoo app through its serve URL, but the
    studio (file tree, bundle, companion tools) must not hand a non-admin the
    code. Raise 403 (not 404) so the UI can show a clear "admin only" state.
    """
    if source == "zoo" and not is_admin:
        raise HTTPException(
            status_code=403,
            detail="System app source code is restricted to administrators.",
        )


def _full_bundle(discussion, owner: str, current_user: UserAuthDetails) -> Dict[str, Any]:
    """
    Bundle plus the inlined text contents and the caller's edit rights.

    Every endpoint that hands a project to the studio UI returns this shape, so
    the editor never has to guess whether ``contents``/``can_edit`` are present.
    """
    bundle = _bundle(discussion, owner)
    is_admin = bool(getattr(current_user, "is_admin", False))
    is_owner = owner == current_user.username
    _assert_can_view_source(bundle["source"], is_admin, is_owner)
    bundle["can_edit"] = _can_edit(bundle["source"], is_admin, is_owner)

    # Build the contents map from ONE artefact listing. `list_artefacts()`
    # returns the full store (each entry carries `content`); the previous
    # per-file `get_artefact()` loop fired one lookup per file, which is what
    # made saving the app settings (which returns a full bundle) stall on a
    # large app. Entries whose content is absent (e.g. a lazy stub) fall back
    # to a targeted `get_artefact()` so the editor still gets the text.
    contents: Dict[str, str] = {}
    indexed: Dict[str, Dict[str, Any]] = {}
    try:
        for art in discussion.list_artefacts() or []:
            title = str(art.get("title") or "")
            if not title or title.startswith(TRASH_PREFIX):
                continue
            path = _normalise_artefact_path(title)
            if not path:
                continue
            existing = indexed.get(path)
            if existing is None or (art.get("version") or 0) > (existing.get("version") or 0):
                indexed[path] = art
    except Exception as exc:
        trace_exception(exc)

    for entry in bundle["files"]:
        if entry["binary"]:
            continue
        path = entry["path"]
        artefact = indexed.get(path)
        content = artefact.get("content") if artefact else None
        if content is None:
            try:
                fetched = discussion.get_artefact(title=path)
            except Exception:
                fetched = None
            content = (fetched or {}).get("content")
        if content is not None:
            contents[path] = content
    bundle["contents"] = contents
    return bundle


# --------------------------------------------------------------------------- #
# Reusable creation / sync helpers (also used by the Apps Zoo installer)
# --------------------------------------------------------------------------- #
def create_app_project(
    username: str,
    title: str,
    entry: str = DEFAULT_ENTRY,
    description: str = "",
    source: str = "user",
    zoo_repository: Optional[str] = None,
    zoo_folder: Optional[str] = None,
    version: Optional[str] = None,
    slug: Optional[str] = None,
    icon: Optional[str] = None,
) -> Dict[str, Any]:
    """Create a tagged discussion that acts as an app project."""
    project_id = str(uuid.uuid4())
    discussion = get_user_discussion(username, project_id, create_if_missing=True)
    if not discussion:
        raise HTTPException(status_code=500, detail="Failed to create the app project.")

    clean_title = (title or "New App").strip() or "New App"
    settings = _bump_files_rev({
        "title": clean_title,
        "slug": _unique_slug(username, slug or clean_title),
        "description": description or "",
        "entry": entry or DEFAULT_ENTRY,
        "source": "zoo" if source == "zoo" else "user",
        "zoo_repository": zoo_repository,
        "zoo_folder": zoo_folder,
        "version": version,
        "icon": icon or "",
        "files_rev": "",
        "assets": [],
    })

    try:
        _ensure_project_workspace(username, discussion, project_id)
    except Exception as exc:
        trace_exception(exc)

    discussion.set_metadata_item("title", clean_title)
    discussion.set_metadata_item(PROJECT_KIND_KEY, "app")
    discussion.set_metadata_item("app_project_owner", username)
    _write_settings(discussion, settings)
    discussion.commit()

    # The App Studio companion is a real personality handbag (SOUL + skills +
    # its own toolsets). Seed it here so the project has a working companion
    # from the very first turn — the generation loop only chats with the
    # personality the studio hands it.
    try:
        from backend.studio_companion import seed_studio_companion

        seed_studio_companion(discussion, "apps")
    except Exception as exc:
        trace_exception(exc)

    return {"id": project_id, "owner": username, **settings}


def sync_project_from_directory(
    username: str,
    project_id: str,
    source_dir: Path,
    author: Optional[str] = None,
    settings_overrides: Optional[Dict[str, Any]] = None,
) -> int:
    """
    Import every text file of ``source_dir`` into the project's artefacts and
    copy binary assets into the project workspace.

    Returns the number of files imported. Unreadable files are skipped (an app
    folder may legitimately contain compiled caches, venvs, or logs).
    """
    discussion = _load_project(username, project_id)
    settings = _read_settings(discussion)
    root = _ensure_project_workspace(username, discussion, project_id)
    imported = 0
    assets: List[str] = list(settings["assets"])
    source_text_files: Set[str] = set()
    source_binary_files: Set[str] = set()

    for path in sorted(Path(source_dir).rglob("*")):
        if not path.is_file():
            continue
        try:
            relative = path.relative_to(source_dir).as_posix()
        except ValueError:
            continue
        if any(part in _SYNC_SKIP_DIRS for part in Path(relative).parts):
            continue
        if path.name in _SYNC_SKIP_FILES:
            continue
        if relative.startswith(TRASH_PREFIX):
            continue

        if _is_text_path(relative):
            try:
                content = path.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            _write_text_file(discussion, relative, content, author or username)
            source_text_files.add(relative)
            imported += 1
        else:
            target = (root / relative).resolve()
            if not target.is_relative_to(root.resolve()):
                continue
            try:
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(path, target)
                source_binary_files.add(relative)
                if relative not in assets:
                    assets.append(relative)
            except OSError:
                continue

    if settings.get("source") == "zoo":
        # A zoo project mirrors its source: files deleted upstream must vanish
        # here too, otherwise the studio would serve code that no longer exists.
        _retire_missing_artefacts(discussion, source_text_files)
        assets = [asset for asset in assets if asset in source_binary_files]

    settings["assets"] = list(dict.fromkeys(assets))
    if settings_overrides:
        settings.update({k: v for k, v in settings_overrides.items() if v is not None})
    _bump_files_rev(settings)
    _write_settings(discussion, settings)
    discussion.commit()
    _materialize_files(username, discussion, project_id, force=True)
    _refresh_assets_doc(username, project_id)
    return imported


_SYNC_SKIP_DIRS = {"venv", "__pycache__", ".git", "node_modules", ".pytest_cache"}
_SYNC_SKIP_FILES = {"app.log", "log.log", "config.yaml", ".env", "config.toml"}


def _retire_missing_artefacts(discussion, keep: Set[str]) -> None:
    """Delete live file artefacts that no longer exist in the zoo source."""
    for path in list(_list_file_artefacts(discussion)):
        if path in keep:
            continue
        try:
            discussion.artefacts.remove(path)
        except Exception as exc:
            trace_exception(exc)


# --------------------------------------------------------------------------- #
# Pydantic payloads
# --------------------------------------------------------------------------- #
class ProjectSettingsPayload(BaseModel):
    title: Optional[str] = None
    slug: Optional[str] = None
    description: Optional[str] = None
    entry: Optional[str] = None


class FilePayload(BaseModel):
    path: str
    content: str = ""


# --------------------------------------------------------------------------- #
# Project CRUD
# --------------------------------------------------------------------------- #
@apps_studio_router.get("/apps", response_model=List[Dict[str, Any]])
async def list_apps(
    current_user: UserAuthDetails = Depends(get_current_active_user),
    db: Session = Depends(get_db),
):
    """List my app projects plus every admin-installed (zoo) app."""
    summaries: List[Dict[str, Any]] = []
    seen_ids = set()

    for project in _list_user_projects(current_user.username):
        settings = project["settings"]
        summaries.append(_project_summary(project["id"], settings, current_user.username))
        seen_ids.add(project["id"])

    # System (zoo) apps are public to USE via their serve URL, but their source
    # code must never leak to regular users: only admins see them in the studio
    # project list. Non-admins still open them through the apps launcher.
    is_admin = bool(getattr(current_user, "is_admin", False))
    zoo_apps = []
    if is_admin:
        zoo_apps = (
            db.query(DBApp)
            .filter(DBApp.is_installed.is_(True))
            .order_by(DBApp.updated_at.desc())
            .all()
        )
    for app in zoo_apps:
        metadata = app.app_metadata or {}
        project_id = metadata.get("studio_discussion_id")
        owner = metadata.get("studio_owner")
        slug = metadata.get("studio_slug")
        if not project_id or not owner or not slug:
            continue
        if project_id in seen_ids:
            continue
        summaries.append({
            "id": project_id,
            "owner": owner,
            "title": app.name,
            "slug": slug,
            "description": app.description or "",
            "entry": metadata.get("studio_entry") or DEFAULT_ENTRY,
            "source": "zoo",
            "version": app.version,
            "zoo_repository": metadata.get("repository"),
            "zoo_folder": metadata.get("folder_name"),
            "url": app_serve_url(owner, slug),
            "icon": app.icon,
            "db_app_id": app.id,
            "is_system": True,
        })
        seen_ids.add(project_id)

    summaries.sort(key=lambda item: (item["source"] != "zoo", (item["title"] or "").lower()))
    return summaries


@apps_studio_router.post("/apps", response_model=Dict[str, Any], status_code=201)
async def create_app(
    title: str = Form(default="New App"),
    description: str = Form(default=""),
    # Optional template picked in the new-app wizard. Chosen at CREATION time,
    # never applied over an existing app: once the companion has written real
    # code, restyling is a prompt-driven edit, not a file overwrite.
    #
    # `template_preset` is a named combination of the three axes. It only fills
    # the axes the caller left empty, so an explicit id always wins and a stale
    # preset can never override a deliberate choice.
    #
    # `template_features` is comma-separated because this endpoint consumes
    # multipart form data, and it is `Optional` so that "the field was not sent"
    # (None: inherit the preset's features) stays distinguishable from "the user
    # unticked every feature" ("" : a real, empty selection).
    template_blueprint: str = Form(default=""),
    template_theme: str = Form(default=""),
    template_device: str = Form(default=""),
    template_preset: str = Form(default=""),
    template_features: Optional[str] = Form(default=None),
    current_user: UserAuthDetails = Depends(get_current_active_user),
):
    created = create_app_project(
        username=current_user.username,
        title=title,
        description=description,
    )
    discussion = _load_project(current_user.username, created["id"])

    from backend.routers.apps_studio_template_presets import (
        normalize_feature_ids,
        preset_seed,
    )

    requested_preset = (template_preset or "").strip()
    preset = preset_seed(requested_preset) if requested_preset else {}
    if requested_preset and not preset:
        raise HTTPException(
            status_code=400,
            detail=f"Unknown template preset: '{requested_preset}'.",
        )

    blueprint = (template_blueprint or "").strip() or preset.get("blueprint", "")
    theme = (template_theme or "").strip() or preset.get("theme", "")
    device = (template_device or "").strip() or preset.get("device", "")
    # The wizard sends the preset's own features pre-filled, but a user may have
    # deselected some of them, so an explicit (even empty) list always wins and
    # only an absent field inherits the preset set.
    if template_features is None:
        features = normalize_feature_ids(preset.get("features"))
    else:
        features = normalize_feature_ids(template_features)

    # An empty template selection keeps the classic single-file starter, so the
    # wizard is genuinely optional and a plain "New App" behaves as before.
    use_template = bool(blueprint or theme or device or features)

    if use_template:
        from backend.routers.apps_studio_design_system import build_template_files
        from backend.routers.apps_studio_templates import write_design

        design_seed = {
            "blueprint": blueprint,
            "theme": theme,
            "device": device,
            "preset": preset.get("preset", ""),
            "features": features,
            # The template IS being written right now, so the project must be
            # recorded as "applied": that is what tells the build prompt these
            # files already exist and must be read and reused rather than
            # replaced. `write_design` normalises the empty ids onto defaults.
            "applied": True,
        }
        design = write_design(discussion, design_seed)
        files = build_template_files(
            design["blueprint"],
            design["theme"],
            design["device"],
            created["title"],
            preset_id=design["preset"] or None,
            feature_ids=design["features"],
        )
        for path, content in files.items():
            _write_text_file(
                discussion,
                path,
                content,
                current_user.username,
                active=_is_context_file(path),
            )
    else:
        _write_text_file(
            discussion,
            DEFAULT_ENTRY,
            _starter_html(created["title"]),
            current_user.username,
        )


    bootstrap_project_files(current_user.username, created["id"], current_user.username)
    discussion = _load_project(current_user.username, created["id"])
    return _full_bundle(discussion, current_user.username, current_user)


@apps_studio_router.get("/apps/{project_id}", response_model=Dict[str, Any])
async def get_app(
    project_id: str,
    current_user: UserAuthDetails = Depends(get_current_active_user),
):
    """Return settings + file list + contents (only app files are inlined)."""
    discussion = _load_project_for_any_user(project_id, current_user)
    owner = _owner_of(discussion)
    bundle = _full_bundle(discussion, owner, current_user)
    return bundle


@apps_studio_router.put("/apps/{project_id}/settings", response_model=Dict[str, Any])
async def update_app_settings(
    project_id: str,
    payload: ProjectSettingsPayload,
    current_user: UserAuthDetails = Depends(get_current_active_user),
):
    discussion = _load_project_editable(project_id, current_user)
    settings = _read_settings(discussion)

    if payload.title is not None:
        clean_title = payload.title.strip()
        if clean_title:
            settings["title"] = clean_title
            discussion.set_metadata_item("title", clean_title)
    if payload.slug is not None:
        candidate = _unique_slug(
            _owner_of(discussion), payload.slug, ignore_id=discussion.id
        )
        if candidate != settings["slug"]:
            settings["slug"] = candidate
    if payload.description is not None:
        settings["description"] = payload.description
    if payload.entry is not None and payload.entry.strip():
        settings["entry"] = _safe_rel_path(payload.entry.strip())

    _write_settings(discussion, settings)
    discussion.commit()
    # Settings drive the served bundle (entry document, title, slug routing):
    # drop the memo so the next serve re-materialises with the new state.
    _forget_materialized(project_id)
    return _full_bundle(discussion, _owner_of(discussion), current_user)


class DuplicateAppPayload(BaseModel):
    title: Optional[str] = None


@apps_studio_router.post("/apps/{project_id}/duplicate", response_model=Dict[str, Any], status_code=201)
async def duplicate_app(
    project_id: str,
    payload: Optional[DuplicateAppPayload] = None,
    current_user: UserAuthDetails = Depends(get_current_active_user),
):
    """
    Copy an app (every editable file plus its binary assets) into a new project.

    Duplication is a USE-then-CREATE operation: reading the source needs only
    view access (so a friend's shared app, or a zoo app, can be forked into
    something you own), while the copy itself is always owned by the caller and
    therefore fully editable — which is exactly how a user turns a read-only app
    into their own starting point.
    """
    source = _load_project_for_any_user(project_id, current_user)
    settings = _read_settings(source)
    source_owner = _owner_of(source)

    requested_title = (payload.title or "").strip() if payload else ""
    new_title = requested_title or f"{settings['title']} (copy)"

    created = create_app_project(
        username=current_user.username,
        title=new_title,
        description=settings["description"],
        entry=settings["entry"],
        # A duplicate is a plain user app: it keeps no zoo link, so the copy
        # stays editable by its owner instead of inheriting admin-only rights.
        source="user",
        version=settings["version"],
    )
    target = _load_project(current_user.username, created["id"])

    copied = _copy_project_files(source, target, current_user.username)

    fields = _read_settings(target)
    fields["files_rev"] = _bump_files_rev(fields)["files_rev"]
    _write_settings(target, fields)
    target.commit()

    discussion = _load_project(current_user.username, created["id"])
    bundle = _full_bundle(discussion, current_user.username, current_user)
    bundle["copied_files"] = copied
    return bundle


def _copy_project_files(source, target, author: str) -> List[str]:
    """
    Copy every text artefact and registered binary asset from one project to another.

    Text files go through `_write_text_file` so the copy starts with a real
    artefact (and therefore its own version history) rather than a bare file.
    """
    copied: List[str] = []
    for path in _list_file_artefacts(source):
        try:
            payload = source.get_artefact(title=path)
        except Exception as exc:
            trace_exception(exc)
            continue
        content = (payload or {}).get("content")
        if content is None:
            continue
        try:
            _write_text_file(target, path, content, author)
            copied.append(path)
        except Exception as exc:
            trace_exception(exc)

    copied.extend(_copy_binary_assets(source, target, author))
    return copied


def _copy_binary_assets(source, target, author: str) -> List[str]:
    """Copy uploaded (non-artefact) files, which live on disk and are tracked in settings."""
    source_settings = _read_settings(source)
    target_settings = _read_settings(target)
    source_root = _materialize_files(_owner_of(source), source, source.id)
    target_root = _ensure_project_workspace(author, target, target.id)

    copied: List[str] = []
    assets = list(target_settings["assets"])
    for relative in source_settings["assets"]:
        origin = (source_root / relative).resolve()
        if not origin.is_relative_to(source_root.resolve()) or not origin.is_file():
            continue
        destination = (target_root / relative).resolve()
        if not destination.is_relative_to(target_root.resolve()):
            continue
        try:
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(origin, destination)
            copied.append(relative)
            if relative not in assets:
                assets.append(relative)
        except OSError as exc:
            trace_exception(exc)

    if assets != target_settings["assets"]:
        target_settings["assets"] = assets
        _write_settings(target, target_settings)
        target.commit()
    return copied


@apps_studio_router.delete("/apps/{project_id}", status_code=200)
async def delete_app(
    project_id: str,
    current_user: UserAuthDetails = Depends(get_current_active_user),
):
    discussion = _load_project_editable(project_id, current_user)
    owner = _owner_of(discussion)
    purge_project_data(owner, project_id)
    return {"message": f"App project '{project_id}' deleted."}


def purge_project_data(owner: str, project_id: str) -> None:
    """
    Delete an app project's discussion store and every workspace directory it
    owns.

    The discussion manager keeps its own ``<project_id>_artefacts`` folder next
    to the materialised ``<project_id>/app_files`` tree, so both must go â€”
    deleting only one leaves an orphaned workspace that slowly fills the disk.
    """
    try:
        get_user_discussion_manager(owner).delete_discussion(project_id)
    except Exception as exc:
        trace_exception(exc)
        raise HTTPException(status_code=500, detail=f"Failed to delete the app project: {exc}")

    assets_root = get_user_discussion_assets_path(owner)
    for candidate in (assets_root / project_id, assets_root / f"{project_id}_artefacts"):
        if candidate.exists():
            shutil.rmtree(candidate, ignore_errors=True)
    _forget_materialized(project_id)


# --------------------------------------------------------------------------- #
# File management (artefact-backed)
# --------------------------------------------------------------------------- #
class FolderPayload(BaseModel):
    path: str


def _touch_folders(discussion, folders: List[str]) -> Dict[str, Any]:
    """Persist a folder list (settings + manifest) and bump the files revision."""
    settings = _bump_files_rev(_read_settings(discussion))
    settings["folders"] = _normalize_folders(folders)
    _write_settings(discussion, settings)
    _write_manifest_doc(
        discussion, list(settings.get("assets") or []), settings["folders"]
    )
    discussion.commit()
    return settings


@apps_studio_router.put("/apps/{project_id}/folders", response_model=Dict[str, Any])
async def create_app_folder(
    project_id: str,
    payload: FolderPayload,
    current_user: UserAuthDetails = Depends(get_current_active_user),
):
    """Create a (possibly empty) folder inside the app's file tree."""
    discussion = _load_project_editable(project_id, current_user)
    try:
        folder = _safe_rel_path(payload.path).strip("/")
    except HTTPException as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail)
    if not folder:
        raise HTTPException(status_code=400, detail="A folder path is required.")
    existing = list(_read_settings(discussion).get("folders") or [])
    if folder not in existing:
        existing.append(folder)
    settings = _touch_folders(discussion, existing)
    _materialize_files(_owner_of(discussion), discussion, project_id)
    return _full_bundle(discussion, _owner_of(discussion), current_user)


@apps_studio_router.delete("/apps/{project_id}/folders/{folder_path:path}", response_model=Dict[str, Any])
async def delete_app_folder(
    project_id: str,
    folder_path: str,
    current_user: UserAuthDetails = Depends(get_current_active_user),
):
    """Remove a folder entry from the tree (it must not contain files)."""
    discussion = _load_project_editable(project_id, current_user)
    folder = _safe_rel_path(folder_path).strip("/")
    settings = _read_settings(discussion)
    artefacts = _list_file_artefacts(discussion)
    prefix = folder + "/"
    if any(p.startswith(prefix) for p in artefacts) or any(
        a.startswith(prefix) for a in (settings.get("assets") or [])
    ):
        raise HTTPException(status_code=400, detail="Folder is not empty.")
    remaining = [f for f in (settings.get("folders") or []) if f != folder and not f.startswith(prefix)]
    _touch_folders(discussion, remaining)
    _materialize_files(_owner_of(discussion), discussion, project_id, force=True)
    return _full_bundle(discussion, _owner_of(discussion), current_user)


@apps_studio_router.put("/apps/{project_id}/files", response_model=Dict[str, Any])
async def write_app_file(
    project_id: str,
    payload: FilePayload,
    current_user: UserAuthDetails = Depends(get_current_active_user),
):
    """Create or update one text file of the app."""
    discussion = _load_project_editable(project_id, current_user)
    path = _safe_rel_path(payload.path)
    if not _is_text_path(path):
        raise HTTPException(
            status_code=400,
            detail="Binary files must be uploaded through the assets endpoint.",
        )

    _write_text_file(
        discussion,
        path,
        payload.content,
        current_user.username,
        active=_is_context_file(path),
    )
    settings = _bump_files_rev(_read_settings(discussion))
    _write_settings(discussion, settings)
    discussion.commit()
    # A file just changed: drop the materialisation memo so the next serve
    # cannot be answered from the short trust window with the old bytes.
    _forget_materialized(project_id)
    return _full_bundle(discussion, _owner_of(discussion), current_user)


@apps_studio_router.delete("/apps/{project_id}/files/{file_path:path}", response_model=Dict[str, Any])
async def delete_app_file(
    project_id: str,
    file_path: str,
    current_user: UserAuthDetails = Depends(get_current_active_user),
):
    discussion = _load_project_editable(project_id, current_user)
    path = _safe_rel_path(file_path)
    owner = _owner_of(discussion)
    settings = _read_settings(discussion)

    if _soft_delete_file(discussion, path):
        _bump_files_rev(settings)
        _write_settings(discussion, settings)
        discussion.commit()
        _materialize_files(owner, discussion, project_id, force=True)
        try:
            ( _files_root(owner, project_id) / path ).unlink(missing_ok=True)
        except OSError:
            pass
        return _full_bundle(discussion, owner, current_user)

    # Not a text artefact: maybe a binary asset.
    if path in settings["assets"]:
        settings["assets"] = [a for a in settings["assets"] if a != path]
        _bump_files_rev(settings)
        _write_settings(discussion, settings)
        # `_write_settings` merges (never shrinks) the manifest, so the explicit
        # removal must be recorded here.
        _remove_asset(discussion, path)
        discussion.commit()
        _materialize_files(owner, discussion, project_id, force=True)
        _refresh_assets_doc(owner, project_id)
        return _full_bundle(discussion, owner, current_user)

    raise HTTPException(status_code=404, detail=f"File '{path}' not found.")


# ─── File versions ────────────────────────────────────────────────────────────
# App files are discussion artefacts, so every save already stored a new
# version. These endpoints expose that history to the companion overlay:
# read = USE (owner, share recipient, zoo viewer), revert = EDIT.


class FileVersionPayload(BaseModel):
    version: int


def _require_file_artefact(discussion, path: str) -> Dict[str, Any]:
    """Return the live artefact for ``path`` or raise a clean 404."""
    try:
        artefact = discussion.get_artefact(title=path)
    except Exception as exc:
        trace_exception(exc)
        artefact = None
    if not artefact:
        raise HTTPException(status_code=404, detail=f"File '{path}' not found.")
    return artefact


def _normalize_version_history(raw_history) -> list:
    """Coerce the artefact manager's history into a newest-first JSON list."""
    entries: list = []
    for item in raw_history or []:
        is_mapping = isinstance(item, dict)
        version = item.get("version") if is_mapping else getattr(item, "version", None)
        if version is None:
            continue
        created = item.get("created_at") if is_mapping else getattr(item, "created_at", None)
        size = item.get("content_size") if is_mapping else getattr(item, "content_size", None)
        entries.append(
            {
                "version": int(version),
                "created_at": created.isoformat() if hasattr(created, "isoformat") else created,
                "content_size": size,
            }
        )
    entries.sort(key=lambda entry: entry["version"], reverse=True)
    return entries


@apps_studio_router.get(
    "/apps/{project_id}/files/{file_path:path}/history",
    response_model=Dict[str, Any],
)
async def get_app_file_history(
    project_id: str,
    file_path: str,
    current_user: UserAuthDetails = Depends(get_current_active_user),
):
    """Version history of one app file."""
    discussion = _load_project_for_any_user(project_id, current_user)
    path = _safe_rel_path(file_path)
    artefact = _require_file_artefact(discussion, path)
    try:
        raw_history = discussion.artefacts.get_version_history(path)
    except Exception as exc:
        trace_exception(exc)
        raw_history = []
    current_version = artefact.get("version")
    return {
        "path": path,
        "current_version": int(current_version) if current_version is not None else None,
        "versions": _normalize_version_history(raw_history),
    }


@apps_studio_router.get(
    "/apps/{project_id}/files/{file_path:path}/content",
    response_model=Dict[str, Any],
)
async def get_app_file_version_content(
    project_id: str,
    file_path: str,
    version: Optional[int] = None,
    current_user: UserAuthDetails = Depends(get_current_active_user),
):
    """Content of one file version (the live version when ``version`` is omitted)."""
    discussion = _load_project_for_any_user(project_id, current_user)
    path = _safe_rel_path(file_path)
    if version is None:
        artefact = _require_file_artefact(discussion, path)
    else:
        try:
            artefact = discussion.get_artefact(title=path, version=version)
        except Exception as exc:
            trace_exception(exc)
            artefact = None
        if not artefact:
            raise HTTPException(
                status_code=404, detail=f"Version {version} of '{path}' not found."
            )
    return {
        "path": path,
        "version": artefact.get("version"),
        "content": artefact.get("content") or "",
    }


@apps_studio_router.post(
    "/apps/{project_id}/files/{file_path:path}/revert",
    response_model=Dict[str, Any],
)
async def revert_app_file(
    project_id: str,
    file_path: str,
    payload: FileVersionPayload,
    current_user: UserAuthDetails = Depends(get_current_active_user),
):
    """Restore a previous version of one app file (recorded as a new version)."""
    discussion = _load_project_editable(project_id, current_user)
    path = _safe_rel_path(file_path)
    _require_file_artefact(discussion, path)
    owner = _owner_of(discussion)
    try:
        discussion.artefacts.revert(path, target_version=payload.version)
    except Exception as exc:
        trace_exception(exc)
        raise HTTPException(
            status_code=400,
            detail=f"Could not restore version {payload.version}: {exc}",
        )
    settings = _bump_files_rev(_read_settings(discussion))
    _write_settings(discussion, settings)
    discussion.commit()
    _materialize_files(owner, discussion, project_id, force=True)
    return _full_bundle(discussion, owner, current_user)


@apps_studio_router.post("/apps/{project_id}/assets", response_model=Dict[str, Any])
async def upload_app_asset(
    project_id: str,
    file: UploadFile = File(...),
    path: str = Form(default=""),
    current_user: UserAuthDetails = Depends(get_current_active_user),
):
    """Upload a binary asset (image/audio/font/data blob) into the app folder."""
    discussion = _load_project_editable(project_id, current_user)
    owner = _owner_of(discussion)
    relative = _safe_rel_path(path or (file.filename or "asset.bin"))
    root = _ensure_project_workspace(owner, discussion, project_id)
    target = (root / relative).resolve()
    if not target.is_relative_to(root.resolve()):
        raise HTTPException(status_code=403, detail="Path traversal detected.")

    target.parent.mkdir(parents=True, exist_ok=True)
    with open(target, "wb") as buffer:
        shutil.copyfileobj(file.file, buffer)

    # A chat-tool stub may already exist for this path; drop it so it cannot
    # be synced back over the bytes we just wrote.
    _purge_binary_artefacts(discussion)

    settings = _read_settings(discussion)
    if relative not in settings["assets"]:
        settings["assets"].append(relative)
    _bump_files_rev(settings)
    _write_settings(discussion, settings)
    discussion.commit()
    # Re-materialise so the pruning pass learns about the new asset and does
    # not remove it on the next serve.
    _materialize_files(owner, discussion, project_id, force=True)
    _refresh_assets_doc(owner, project_id)
    return _full_bundle(discussion, owner, current_user)


@apps_studio_router.post("/apps/{project_id}/sync-from-zoo", response_model=Dict[str, Any])
async def sync_from_zoo(
    project_id: str,
    current_user: UserAuthDetails = Depends(get_current_admin_user),
):
    """Re-import the project's files from its Apps Zoo source folder (admin only)."""
    owner = _owner_of_any(project_id, current_user)
    discussion = _load_project(owner, project_id)
    settings = _read_settings(discussion)
    if settings["source"] != "zoo" or not settings["zoo_repository"] or not settings["zoo_folder"]:
        raise HTTPException(status_code=400, detail="This app is not linked to an Apps Zoo source.")

    source_dir = APPS_ZOO_ROOT_PATH / settings["zoo_repository"] / settings["zoo_folder"]
    if not source_dir.is_dir():
        raise HTTPException(status_code=404, detail=f"Zoo source folder not found: {source_dir}")

    owner = _owner_of(discussion)
    imported = sync_project_from_directory(owner, project_id, source_dir, current_user.username)
    discussion = _load_project(owner, project_id)
    bundle = _bundle(discussion, owner)
    bundle["imported_files"] = imported
    return bundle


# --------------------------------------------------------------------------- #
# Ownership helpers
# --------------------------------------------------------------------------- #
def _owner_of(discussion) -> str:
    """Authoritative owner username of a project discussion (stored in metadata)."""
    metadata = discussion.metadata or {}
    owner = metadata.get("app_project_owner")
    if owner:
        return str(owner)
    raise HTTPException(status_code=500, detail="App project is missing its owner record.")


def _owner_of_any(project_id: str, current_user: UserAuthDetails) -> str:
    """Resolve the owner of a project the caller may not own (zoo apps)."""
    metadata_owner = _lookup_owner_in_db(project_id)
    if metadata_owner:
        return metadata_owner
    return current_user.username


def _lookup_owner_in_db(project_id: str) -> Optional[str]:
    """Owner of a zoo-backed project, resolved from the installed app's metadata."""
    from backend.db.session import SessionLocal

    db = SessionLocal()
    try:
        rows = db.query(DBApp).all()
        for row in rows:
            metadata = row.app_metadata or {}
            if metadata.get("studio_discussion_id") != project_id:
                continue
            # A zoo install is public by construction; a studio project only
            # becomes reachable by other accounts once an administrator has
            # published it publicly (see apps_studio_publish).
            if bool(row.is_installed) or bool(metadata.get("studio_public")):
                return metadata.get("studio_owner")
    except Exception as exc:
        trace_exception(exc)
    finally:
        db.close()
    return None


def _lookup_shared_owner_in_db(project_id: str, viewer: str) -> Optional[str]:
    """
    Owner of a project that is explicitly shared with ``viewer``.

    The grant list is checked here, against the requesting user, so an app that
    is merely shared with *somebody* never becomes readable by everybody.
    """
    from backend.db.models.user import User as DBUser
    from backend.db.session import SessionLocal
    from backend.routers.apps_studio_sharing import read_shares

    db = SessionLocal()
    try:
        usernames = [row[0] for row in db.query(DBUser.username).all()]
    except Exception as exc:
        trace_exception(exc)
        return None
    finally:
        db.close()

    for username in usernames:
        try:
            discussion = get_user_discussion(username, project_id, create_if_missing=False)
        except Exception:
            continue
        if not discussion:
            continue
        if (discussion.metadata or {}).get(PROJECT_KIND_KEY) != "app":
            continue
        if viewer in read_shares(discussion):
            return username
    return None


def _resolve_share_owner(project_id: str, viewer: str) -> Optional[str]:
    """
    Owner of a project the caller can *use* through a share grant or the zoo.

    Resolution is metadata-only on purpose: we must not open someone else's
    discussion to decide whether we are allowed to. A zoo linkage is checked
    first because such apps are public by construction.
    """
    owner = _lookup_owner_in_db(project_id)
    if owner:
        return owner
    return _lookup_shared_owner_in_db(project_id, viewer)


def _load_project_for_any_user(project_id: str, current_user: UserAuthDetails):
    """
    Load a project the caller may **use**: their own, a zoo app, or one shared
    with them by a friend. Never grants write access â€” that is ``_can_edit``.
    """
    owned = get_user_discussion(current_user.username, project_id, create_if_missing=False)
    if owned and (owned.metadata or {}).get(PROJECT_KIND_KEY) == "app":
        try:
            if _owner_of(owned):
                return owned
        except HTTPException:
            pass

    # Shared (friend-granted) apps stay reachable for every user; zoo (system)
    # apps do not — see the admin gate below.
    owner = _lookup_shared_owner_in_db(project_id, current_user.username)
    if owner:
        discussion = get_user_discussion(owner, project_id, create_if_missing=False)
        if discussion and (discussion.metadata or {}).get(PROJECT_KIND_KEY) == "app":
            return discussion

    # A system (zoo) app's source is admin-only: the studio exposes code, and
    # non-admins run these apps from the "Running Apps" menu instead.
    if not bool(getattr(current_user, "is_admin", False)):
        raise HTTPException(status_code=404, detail="App project not found.")

    owner = _lookup_owner_in_db(project_id)
    if not owner:
        raise HTTPException(status_code=404, detail="App project not found.")
    zoo_disc = get_user_discussion(owner, project_id, create_if_missing=False)
    if not zoo_disc:
        raise HTTPException(status_code=404, detail="App project not found.")
    return zoo_disc


def _load_project_editable(project_id: str, current_user: UserAuthDetails):
    """Load a project and enforce the edit policy (owner, or admin for zoo apps)."""
    discussion = _load_project_for_any_user(project_id, current_user)
    owner = _owner_of(discussion)
    settings = _read_settings(discussion)
    is_admin = bool(getattr(current_user, "is_admin", False))
    if not _can_edit(settings["source"], is_admin, owner == current_user.username):
        raise HTTPException(
            status_code=403,
            detail="Only an administrator can modify an app installed from the Apps Zoo.",
        )
    return discussion


# --------------------------------------------------------------------------- #
# Static app serving â€” one sub-path per app, no dedicated server port
# --------------------------------------------------------------------------- #
def _inject_base(html: str, base_href: str) -> str:
    """Inject/replace a ``<base href>`` so relative app assets resolve."""
    base_tag = f'<base href="{base_href}">'
    html = re.sub(r"<base\b[^>]*>", "", html, count=1, flags=re.IGNORECASE)
    if re.search(r"<head[^>]*>", html, re.IGNORECASE):
        return re.sub(r"(<head[^>]*>)", r"\1" + base_tag, html, count=1, flags=re.IGNORECASE)
    if re.search(r"<html[^>]*>", html, re.IGNORECASE):
        return re.sub(r"(<html[^>]*>)", r"\1<head>" + base_tag + "</head>", html, count=1, flags=re.IGNORECASE)
    return base_tag + html


def _inject_head_scripts(html: str, scripts: List[str]) -> str:
    """
    Insert ``scripts`` as early as possible in the document.

    Platform scripts MUST be installed *before* the app's own ``<script>`` tags.
    An app typically references ``window.appDB`` at the top level of its inline
    script or inside a DOMContentLoaded handler; if the SDK is appended before
    ``</body>`` it arrives after that code has already run, the guard sees
    ``undefined`` and the app bails out with a "this app must run inside the
    platform" banner even though it is served by the platform.

    ``<head>`` is the earliest safe insertion point (before ``<body>`` scripts,
    but with ``document`` already available).
    """
    payload = "".join(script for script in scripts if script)
    if not payload:
        return html

    head_match = re.search(r"<head[^>]*>", html, re.IGNORECASE)
    if head_match:
        return html[: head_match.end()] + payload + html[head_match.end():]

    html_match = re.search(r"<html[^>]*>", html, re.IGNORECASE)
    if html_match:
        return (
            html[: html_match.end()]
            + "<head>"
            + payload
            + "</head>"
            + html[html_match.end():]
        )

    return payload + html


def _normalize_asset_path(value) -> str:
    """
    Normalise one registered asset entry to a posix app-relative path.

    Assets share the app-root namespace with the text files, so a leading
    ``app_files/`` storage prefix (the builder model often adds it) must be
    stripped exactly like an artefact title — otherwise the write lands in a
    nested ``app_files/app_files/…`` folder and the served path 404s.
    """
    if isinstance(value, dict):
        value = value.get("path") or ""
    return _normalise_artefact_path(str(value or ""))


def _asset_url(relative: str) -> str:
    """Relative URL of an asset as seen from the served ``index.html``."""
    return "./" + urllib.parse.quote(relative, safe="/")


def _inject_assets_manifest(html: str, settings: dict) -> str:
    """
    Publish the app's asset list to the running document.

    Apps cannot list their own folder (there is no directory endpoint), so the
    serve path injects ``window.__APP_ASSETS__``: an array of ``{path, url}``
    objects built from the asset paths registered in ``settings["assets"]``.
    That is the contract ``ASSETS.md`` tells the builder to rely on, and it keeps
    texture/model URLs correct even for paths containing spaces.
    """
    entries = []
    for value in settings.get("assets") or []:
        relative = _normalize_asset_path(value)
        if relative:
            entries.append({"path": relative, "url": _asset_url(relative)})
    if not entries:
        return html
    payload = json.dumps(entries, ensure_ascii=False).replace("</", "<\\/")
    script = "<script>window.__APP_ASSETS__ = " + payload + ";</script>"
    return _inject_before_body_close(html, script)
def _inject_backend_sdk(html: str, owner: str, slug: str) -> str:
    """
    Add the platform clients to an app document.

    Apps get their backend (``window.appDB``) and their access to the platform's
    model powers (``window.lollmsPowers``) for free: the platform injects both
    SDKs so an app never has to know its own mount path, credentials, or model
    names -- and never has to embed an API key of its own.
    """
    from backend.routers.apps_studio_data import sdk_script
    from backend.routers.apps_studio_powers import powers_sdk_script

    return _inject_head_scripts(
        html,
        [
            f"<script>{sdk_script(owner, slug)}</script>",
            f"<script>{powers_sdk_script(owner, slug)}</script>",
        ],
    )


def _inject_console_bridge(html: str, owner: str, slug: str) -> str:
    """
    Add the runtime console capture bridge to an app document.

    The bridge reports JavaScript errors, uncaught exceptions, promise
    rejections and failed requests back to the platform, where the Studio
    assistant reads them through its ``read_app_console`` tool. It is injected
    in ``<head>`` so failures during the app's own bootstrap are captured too.
    """
    from backend.routers.apps_studio_console import console_bridge_script

    return _inject_head_scripts(html, [f"<script>{console_bridge_script(owner, slug)}</script>"])


#: Libraries an app document may pull through `__cdn__/<name>/…`.
#: Each maps to a package directory inside the WebUI's `node_modules`, so the
#: version that ships with the platform is the single source of truth.
APP_CDN_PACKAGES = {
    "three": "three",
}


def _serve_app_cdn_asset(relative: str):
    """
    Resolve `__cdn__/<package>/<path>` to a vendored npm asset.

    Returns ``None`` when the request does not address a known package so the
    caller can fall through to the normal app-file lookup (and its 404).
    """
    segments = [seg for seg in str(relative or "").split("/") if seg]
    if len(segments) < 2:
        return None
    package = APP_CDN_PACKAGES.get(segments[0])
    if not package:
        return None

    webui_root = (Path(__file__).resolve().parents[2] / "frontend" / "webui").resolve()
    package_root = (webui_root / "node_modules" / package).resolve()
    candidate = (package_root / Path(*segments[1:])).resolve()
    if not candidate.is_relative_to(package_root) or not candidate.is_file():
        raise HTTPException(status_code=404, detail="CDN asset not found.")

    media_type = (
        mimetypes.guess_type(candidate.name)[0]
        or MIME_OVERRIDES.get(candidate.suffix.lower())
        or "application/octet-stream"
    )
    return FileResponse(
        str(candidate),
        media_type=media_type,
        headers={"Cache-Control": "public, max-age=31536000, immutable"},
    )


def _resolve_served_app(owner: str, slug: str) -> str:
    project_id = _find_project_id_by_slug(owner, slug)
    if not project_id:
        raise HTTPException(status_code=404, detail=f"App '{slug}' not found for user '{owner}'.")
    return project_id


def _resolve_within_workdir(workdir: Path, requested: str) -> Optional[Path]:
    """
    Locate ``requested`` anywhere under ``workdir`` (the app's project workdir).

    A literal match at ``workdir / requested`` is tried first; otherwise the
    workdir is walked and the first file whose path *ends with* the requested
    relative path is returned. This serves assets whose on-disk location is one
    or more folders deep (legacy layout, repointed workspace, nested subdirs)
    while keeping every candidate confined to ``workdir``.
    """
    try:
        relative = _safe_rel_path(requested)
    except HTTPException:
        return None
    base = workdir.resolve()

    direct = (base / relative).resolve()
    if direct.is_relative_to(base) and direct.is_file():
        return direct

    wanted = Path(relative).as_posix().lstrip("/")
    target_suffix = "/" + wanted
    for candidate in base.rglob("*"):
        if not candidate.is_file():
            continue
        try:
            resolved = candidate.resolve()
        except OSError:
            continue
        if not resolved.is_relative_to(base):
            continue
        if resolved.as_posix().endswith(target_suffix):
            return resolved
    return None


def _resolve_within_root(root: Path, requested: str) -> Path:
    """
    Resolve ``requested`` inside ``root`` or refuse.

    Every app request — markup, stylesheet, script, image, download — goes
    through this single function, so containment is enforced in exactly one
    place. It rejects:

    * absolute paths and Windows drive letters,
    * ``..`` segments (also after double percent-decoding, which is why
      ``_safe_rel_path`` decodes twice),
    * NUL bytes and empty paths,
    * symlinks that escape the root (``resolve()`` + ``is_relative_to``).
    """
    relative = _safe_rel_path(requested)
    candidate = (root / relative).resolve()
    if not candidate.is_relative_to(root.resolve()):
        raise HTTPException(status_code=403, detail="Path traversal detected.")
    return candidate



@apps_studio_router.get("/serve/{owner_username}/{slug}")
@apps_studio_router.get("/serve/{owner_username}/{slug}/{file_path:path}")
async def serve_app(
    request: Request,
    owner_username: str,
    slug: str,
    file_path: str = "",
    current_user: UserAuthDetails = Depends(_resolve_asset_user),
    db: Session = Depends(get_db),
):
    """
    Serve one app over a per-app sub-path.

    Authenticates through the shared asset resolver (Bearer header, ``?token=``
    or the ``access_token`` cookie) because iframe/browser sub-resource requests
    cannot carry an Authorization header.
    """
    project_id = _resolve_served_app(owner_username, slug)
    enforce_app_scope(request, owner_username, slug)
    # Authorize before touching any file: serving is a USE operation, so the
    # caller must own the app, hold a share grant, or be reaching a zoo app.
    discussion = _load_project_for_any_user(project_id, current_user)
    if _owner_of(discussion) != owner_username:
        # The URL's owner must match the real one, otherwise `{owner}` in the
        # path would be meaningless for a shared app.
        raise HTTPException(status_code=404, detail="App project not found.")
    settings = _read_settings(discussion)
    root = _materialize_files(owner_username, discussion, project_id)

    requested = file_path or settings["entry"]

    # `__cdn__/*` exposes the platform's own vendored libraries to the app
    # document (today: three.js for 3D/game blueprints). Apps must never reach
    # out to a public CDN: this deployment is self-hosted and may be offline.
    if requested.startswith("__cdn__/"):
        cdn_response = _serve_app_cdn_asset(requested[len("__cdn__/"):])
        if cdn_response is not None:
            _attach_app_cookie(cdn_response, request, owner_username, slug)
            return cdn_response

    candidate = _resolve_within_root(root, requested)

    if not candidate.is_file():
        # Fall back to the whole project workdir (``app_files``'s parent) so files
        # that live beside the served root — or were placed in a nested subdir
        # that does not mirror the reference exactly — are still served. The
        # search stays confined to the workdir to preserve traversal protection.
        fallback = _resolve_within_workdir(root.parent, requested)
        if fallback is not None and fallback.is_file():
            candidate = fallback
        else:
            # Single-page apps: fall back to the entry document for unknown routes.
            entry_candidate = (root / settings["entry"]).resolve()
            if entry_candidate.is_file() and not Path(requested).suffix:
                candidate = entry_candidate
            else:
                registered = _normalize_asset_path(requested) in {
                    _normalize_asset_path(a) for a in (settings.get("assets") or [])
                }
                # Rescue path: a real binary may have been parked in the project's
                # quarantine folder (e.g. a prune that ran just before its asset
                # registration landed). Serve its bytes back rather than 404ing a
                # registered image the user can clearly see in the file tree.
                quarantined = _resolve_quarantined_asset(root, requested)
                if quarantined is not None:
                    candidate = quarantined
                elif registered:
                    # The asset is registered (manifest/settings) but its bytes are
                    # nowhere under the served root — an honest 404 that says so beats
                    # a generic "not found" and makes the loss diagnosable.
                    raise HTTPException(
                        status_code=404,
                        detail=(
                            f"Asset '{requested}' is registered for this app but its "
                            "file is missing on disk — regenerate or re-upload it."
                        ),
                    )
                else:
                    raise HTTPException(status_code=404, detail=f"App file not found: '{requested}'")

    base_href = f"/api/apps-studio/serve/{owner_username}/{slug}/"
    headers = {"Cache-Control": "no-cache, must-revalidate"}

    if candidate.suffix.lower() in (".html", ".htm"):
        try:
            raw = candidate.read_text(encoding="utf-8", errors="replace")
        except OSError as exc:
            raise HTTPException(status_code=500, detail=f"Could not read the app entry document: {exc}")
        document = _inject_console_bridge(
            _inject_backend_sdk(_inject_base(raw, base_href), owner_username, slug),
            owner_username,
            slug,
        )
        response = HTMLResponse(content=document, headers=headers)
        _attach_app_cookie(response, request, owner_username, slug)
        return response

    # SVG is text and frequently inlined by apps; serve it as an image without
    # passing it through the HTML base-injection path.

    media_type = (
        mimetypes.guess_type(candidate.name)[0]
        or MIME_OVERRIDES.get(candidate.suffix.lower())
        or "application/octet-stream"
    )
    response = FileResponse(str(candidate), media_type=media_type, headers=headers)
    _attach_app_cookie(response, request, owner_username, slug)
    return response


def _attach_app_cookie(response, request: Optional[Request], owner: str = "", slug: str = "") -> None:
    """
    Mint a path-scoped, app-scoped cookie so the app's child requests authenticate.

    The cookie carries a SHORT-LIVED APP-SCOPED capability token, never the full
    interactive session JWT: a hostile app document that reads the cookie still
    cannot use it to call any platform API. `enforce_app_scope` on every
    app-facing route rejects a token scoped to a different app.
    """
    if request is None:
        return
    token = getattr(request.state, "asset_token", None)
    if not token:
        return
    try:
        from backend.routers.apps_studio_security import app_cookie_flags
        from backend.security import create_app_scoped_token

        scoped = create_app_scoped_token(token, owner, slug) if owner and slug else None
        cookie_value = scoped or token
        response.set_cookie(
            key="access_token",
            value=cookie_value,
            **app_cookie_flags(request),
        )
    except Exception:
        pass


def enforce_app_scope(request: Optional[Request], owner: str, slug: str) -> None:
    """
    Reject an app-scoped capability token that does not match this app.

    Interactive session tokens (no `app_scope`) pass through untouched: the
    owner/admin using the Studio UI authenticates with a normal JWT. An
    app-scoped token may only reach the exact app it was minted for.
    """
    if request is None:
        return
    scope = getattr(request.state, "app_scope", None)
    if not scope:
        return
    if str(scope) != f"{owner}/{slug}":
        raise HTTPException(
            status_code=403,
            detail="This app credential is not valid for this app.",
        )


# --------------------------------------------------------------------------- #
# Starter template
# --------------------------------------------------------------------------- #
# An app is ONE self-contained index.html. Everything â€” markup, styles and
# script â€” lives in that file so the builder only has a single artefact to
# author, and the app never depends on sibling files that a build step could
# desynchronise.
_STARTER_INDEX = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>__TITLE__</title>
<style>
  :root { color-scheme: dark; }
  * { box-sizing: border-box; }
  body {
    margin: 0; min-height: 100vh; display: grid; place-items: center;
    font-family: system-ui, -apple-system, "Segoe UI", sans-serif;
    background: #0f172a; color: #e2e8f0;
  }
  main { width: min(34rem, 92vw); padding: 2rem; }
  h1 { margin: 0 0 .35rem; font-size: 1.5rem; }
  .hint { margin: 0 0 1.5rem; color: #94a3b8; font-size: .85rem; line-height: 1.5; }
  .who { display: inline-flex; align-items: center; gap: .4rem; padding: .25rem .6rem;
         border-radius: 999px; background: #1e293b; border: 1px solid #334155;
         font-size: .75rem; color: #cbd5e1; margin-bottom: 1.5rem; }
  .who b { color: #a5b4fc; }
  form { display: flex; gap: .5rem; }
  input { flex: 1; padding: .55rem .7rem; border-radius: .5rem;
          border: 1px solid #334155; background: #0f172a; color: inherit; font: inherit; }
  button { padding: .55rem .9rem; border-radius: .5rem; border: 0;
           background: #6366f1; color: #fff; font: inherit; cursor: pointer; }
  button:hover { background: #4f46e5; }
  ul { list-style: none; margin: 1rem 0 0; padding: 0; display: grid; gap: .4rem; }
  li { display: flex; justify-content: space-between; align-items: center; gap: .5rem;
       padding: .5rem .7rem; border-radius: .5rem; background: #1e293b;
       border: 1px solid #334155; font-size: .85rem; }
  li button { background: #dc2626; padding: .2rem .5rem; font-size: .75rem; }
  .empty { color: #64748b; font-size: .8rem; }
</style>
</head>
<body>
<main>
  <h1>__TITLE__</h1>
  <p class="hint">
    This whole app is a single <code>index.html</code>. Ask the Apps Studio to
    change it, or edit it directly.
  </p>
  <div class="who" id="who">identifyingâ€¦</div>

  <form id="note-form">
    <input id="note-title" placeholder="Note title" autocomplete="off" required>
    <button type="submit">Add</button>
  </form>
  <ul id="note-list"></ul>
</main>

<script>
// `window.appDB` is injected by the platform before this script runs. It talks
// to this app's own SQLite backend (declared in app.backend.json) and resolves
// the current viewer â€” the app never handles a JWT.
const list = document.getElementById('note-list');
const form = document.getElementById('note-form');
const titleInput = document.getElementById('note-title');
const who = document.getElementById('who');

function showEmpty(message) {
  list.innerHTML = '';
  const item = document.createElement('li');
  item.className = 'empty';
  item.textContent = message;
  list.appendChild(item);
}

function renderRow(row) {
  const item = document.createElement('li');

  const label = document.createElement('span');
  label.textContent = row.title;   // textContent: never inject HTML

  const remove = document.createElement('button');
  remove.textContent = 'Delete';
  remove.addEventListener('click', async () => {
    await appDB.table('notes').remove(row.id);
    refresh();
  });

  item.append(label, remove);
  return item;
}

async function refresh() {
  try {
    const page = await appDB.table('notes').list({ limit: 100, order: 'id' });
    if (!page.rows.length) {
      showEmpty('No notes yet.');
      return;
    }
    list.innerHTML = '';
    page.rows.forEach((row) => list.appendChild(renderRow(row)));
  } catch (error) {
    showEmpty('Backend unavailable: ' + error.message);
  }
}

form.addEventListener('submit', async (event) => {
  event.preventDefault();
  const title = titleInput.value.trim();
  if (!title) return;
  await appDB.table('notes').create({ title });
  titleInput.value = '';
  refresh();
});

(async () => {
  try {
    const me = await appDB.me();
    who.innerHTML = '';
    const dot = document.createElement('span');
    dot.textContent = 'â—';
    const name = document.createElement('b');
    name.textContent = me.username;
    who.append(dot, document.createTextNode(' signed in as '), name);
  } catch (error) {
    who.textContent = 'not signed in';
  }
  refresh();
})();
</script>
</body>
</html>
"""


def _starter_html(title: str) -> str:
    """
    The initial, working single-file app.

    The template lives in ``backend.routers.apps_studio_starter`` so the reference
    implementation of the UI standards (design tokens, in-app modal replacing
    ``confirm()``/``prompt()``, real empty/loading/error states) stays readable.
    """
    from backend.routers.apps_studio_starter import build_starter_html






_STARTER_SCHEMA = """{
  "scope": "user",
  "tables": {
    "notes": {
      "columns": {
        "title": { "type": "text", "notNull": true },
        "body": { "type": "text" },
        "done": { "type": "bool", "default": false }
      }
    }
  }
}
"""

_STARTER_ASSETS_DOC = """# Assets

Apps can ship real binary art: textures, 3D models, audio and fonts. The
platform serves them from the app's own sub-path and includes them in the
export bundle, so a relative path is all your code needs.

## Where assets live

```
/index.html
/app.backend.json
/textures/ground.png      <- generated or uploaded
/models/hero.glb          <- uploaded
/audio/theme.mp3
```

Reference them **relatively** from `index.html` — never absolute paths, never
the `/apps/...` browser URL (that path is rewritten by a proxy in production).
Every path in the inventory below is already relative to `index.html`, so pasting
it verbatim into `src`, `load()` or `url()` resolves correctly both in the studio
preview and once the app is published.

```html
<img src="textures/ground.png" alt="">
```

```css
.arena { background-image: url('textures/ground.png'); }
```

There is no directory listing and no 404 page: a wrong path fails **silently** as
a flat black surface (textures) or an empty scene (models). After wiring an asset,
verify it resolves:

```js
const res = await fetch('textures/ground.png', { method: 'HEAD' });
if (!res.ok) console.error('missing asset', res.status);
```

```js
const loader = new THREE.TextureLoader();
const ground = loader.load('textures/ground.png');
ground.colorSpace = THREE.SRGBColorSpace;     // colour maps only
ground.wrapS = ground.wrapT = THREE.RepeatWrapping;
ground.repeat.set(8, 8);
ground.anisotropy = renderer.capabilities.getMaxAnisotropy();
```

## Generating textures

Ask the Apps Studio companion to generate one; it has a `generate_app_texture`
tool that runs the configured text-to-image binding and writes the result
straight into this app:

| kind | use it for |
| --- | --- |
| `tileable` | ground, walls, floors (seamless, flat lighting) |
| `sprite` | billboards, characters, icons |
| `skybox` | a 360 degree equirectangular panorama |
| `ui` | panel and surface textures |
| `concept` | art reference, not applied directly |

Sizes snap to **256 / 512 / 1024** because GPU sampling is defined for
power-of-two dimensions. A non-power-of-two texture cannot use repeat wrapping
and will lose its mipmaps.

## Wiring assets into a game

Asset type dictates how it enters the scene. These are the rules that decide
whether the app looks finished or broken:

| asset | how to use it |
| --- | --- |
| texture (`tileable`) | `THREE.TextureLoader` → material `map`; `colorSpace = SRGBColorSpace`; `wrapS = wrapT = RepeatWrapping`; `repeat.set(n, n)` to match world scale |
| texture (normal / roughness) | `material.normalMap` / `material.roughnessMap`; leave `colorSpace` at `NoColorSpace` (linear data, not colour) |
| texture (`skybox`) | `scene.background = skyTexture; skyTexture.mapping = THREE.EquirectangularReflectionMapping;` |
| texture (`sprite`) | `THREE.SpriteMaterial({ map })` on a `THREE.Sprite`, or a plane that faces the camera |
| model (`.glb`) | `new GLTFLoader().load('models/x.glb', gltf => { scene.add(gltf.scene); ... })` — add the callback, never drop the result |
| audio | `new Audio('audio/theme.ogg')`; browsers block autoplay — start playback from the first `click`/`keydown` handler, not on load |
| font | `@font-face { font-family: X; src: url('fonts/x.woff2'); }` in the inlined `<style>`, then `font-family: X` |

Model orientation: glTF/GLB is **Y-up, right-handed, metres**. If a model faces
away or sits in the floor, fix it with `scale`/`rotation` on the loaded
`gltf.scene` — never regenerate the asset to work around an orientation bug.

If a texture or model is missing, load it lazily and fall back to a designed
state (`scene.background = new THREE.Color(0x101418)`), so the game stays
playable while the companion generates the real art.

## Inspecting assets

The companion has `list_app_assets` and `inspect_asset`. They report, for every
file: byte size, image dimensions, power-of-two and squareness, glTF mesh /
material / texture / animation counts and animation names, whether the file is
actually referenced by your code, and any concrete problem (empty file, model
with no meshes, image with unreadable dimensions).

Use them instead of assuming: a 0-byte write and a model with no animations both
look fine in source review and both ship as a bug.

> ## THIS APP'S ASSETS (auto-generated — do not edit this section)
>
> The block below is rewritten by the platform every time an asset is added or
> removed. It is the authoritative inventory of art already in this app. Any
> texture or model this game needs and that is NOT listed here must be generated
> (`generate_app_texture`) or written as a binary asset — never referenced by a
> URL that does not exist, and never replaced by a flat colour.
>
> Paths below are relative to `index.html`; use them verbatim.
>
> <!-- ASSET_INVENTORY:START -->
> *(no assets yet)*
> <!-- ASSET_INVENTORY:END -->
"""


_ASSET_INVENTORY_START = "<!-- ASSET_INVENTORY:START -->"
_ASSET_INVENTORY_END = "<!-- ASSET_INVENTORY:END -->"


def _describe_asset_entry(relative: str, size: int) -> str:
    """One markdown bullet for the inventory: path, size, and usage hint."""
    lowered = relative.lower()
    if lowered.endswith((".png", ".jpg", ".jpeg", ".webp", ".gif")):
        usage = "image — `new THREE.TextureLoader().load('%s')`" % relative
    elif lowered.endswith((".glb", ".gltf")):
        usage = "model — `new GLTFLoader().load('%s', gltf => scene.add(gltf.scene))`" % relative
    elif lowered.endswith((".mp3", ".ogg", ".wav")):
        usage = "audio — `new Audio('%s')` (play from a user gesture)" % relative
    elif lowered.endswith((".ttf", ".woff", ".woff2")):
        usage = "font — `@font-face { src: url('%s') }`" % relative
    elif lowered.endswith((".json", ".bin")):
        usage = "data — `fetch('%s')`" % relative
    else:
        usage = "asset"
    return "- `{rel}` — {size} bytes — {usage}".format(
        rel=relative.lstrip("/"), size=size, usage=usage
    )


def _build_assets_doc(settings: dict) -> str:
    """Starter ASSETS.md: fold the preset asset list into the inventory block."""
    doc = _STARTER_ASSETS_DOC
    declared = settings.get("assets") if isinstance(settings, dict) else None
    if not declared:
        return doc
    lines = [_ASSET_INVENTORY_START]
    for entry in declared:
        if isinstance(entry, dict):
            rel = str(entry.get("path") or entry.get("name") or "").strip()
            size = int(entry.get("size") or 0)
        else:
            rel = str(entry or "").strip()
            size = 0
        if rel:
            lines.append(_describe_asset_entry(rel, size))
    lines.append(_ASSET_INVENTORY_END)
    inventory = "\n".join(lines)
    if _ASSET_INVENTORY_START in doc and _ASSET_INVENTORY_END in doc:
        head, _, rest = doc.partition(_ASSET_INVENTORY_START)
        _, _, tail = rest.partition(_ASSET_INVENTORY_END)
        return head + inventory + tail
    return doc.rstrip() + "\n\n" + inventory + "\n"


def _refresh_assets_doc(username: str, project_id: str) -> None:
    """Rewrite the ASSETS.md inventory block from the assets actually on disk."""
    root = _files_root(username, project_id)
    doc_path = root / "ASSETS.md"
    if not doc_path.exists():
        return
    try:
        current = doc_path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return

    asset_dir = root / "assets"
    entries = []
    if asset_dir.is_dir():
        for child in sorted(asset_dir.rglob("*")):
            if not child.is_file() or child.name.startswith("."):
                continue
            relative = "assets/" + child.relative_to(asset_dir).as_posix()
            try:
                size = child.stat().st_size
            except OSError:
                continue
            entries.append(_describe_asset_entry(relative, size))

    lines = [_ASSET_INVENTORY_START]
    lines.extend(entries or ["_No assets yet._"])
    lines.append(_ASSET_INVENTORY_END)
    inventory = "\n".join(lines)

    if _ASSET_INVENTORY_START in current and _ASSET_INVENTORY_END in current:
        head, _, rest = current.partition(_ASSET_INVENTORY_START)
        _, _, tail = rest.partition(_ASSET_INVENTORY_END)
        updated = head + inventory + tail
    else:
        updated = current.rstrip() + "\n\n" + inventory + "\n"

    if updated != current:
        try:
            doc_path.write_text(updated, encoding="utf-8")
        except OSError:
            pass



_STARTER_BACKEND_DOC = """# Backend

This app has a real SQLite database provided by the platform. Declare its shape
in `app.backend.json`; the platform creates the tables for you.

## app.backend.json

```json
{
  "scope": "user",
  "tables": {
    "notes": {
      "columns": {
        "title": { "type": "text", "notNull": true },
        "done": { "type": "bool", "default": false }
      }
    }
  }
}
```

* `scope` â€” `user` (default: one database **per viewer**, private) or `shared`
  (one database per app, visible to everyone, with `created_by` recorded).
* Column types â€” `text`, `int`, `float`, `bool`, `datetime`, `json`.
* Every table also gets `id`, `created_at`, `updated_at`
  (and `created_by` for shared tables). Never declare those yourself.

## Client API (`window.appDB`, injected automatically)

```js
await appDB.table('notes').list({ limit: 50, offset: 0, order: 'id', desc: true });
await appDB.table('notes').create({ title: 'Hello' });
await appDB.table('notes').get(1);
await appDB.table('notes').update(1, { done: true });
await appDB.table('notes').remove(1);
await appDB.schema();
await appDB.query('SELECT done, COUNT(*) AS n FROM notes GROUP BY done');
```

`list()` also accepts `filter`: a JSON object of equality matches, e.g.
`{ filter: { done: false } }`.

## Notes

* Tables and columns may be added at any time; existing rows are preserved.
  Removing a declaration never deletes stored data.
* `/query` is **read-only**: `SELECT` / `WITH ... SELECT` only.
* Identifiers must be lowercase `snake_case`.

## Identity

```js
const me = await appDB.me();   // { username, is_admin, viewer, data_scope }
```

The platform resolves the caller from its own session and hands the identity
back, so the app never stores or forwards a JWT. `me()` is cached; pass `true`
to refresh it.

## Rules of thumb

* One `index.html`, no build step.
* Never trust content you render: use `textContent`, not `innerHTML`, for user
  data.
* Declare a table before using it.
"""





_STARTER_README = """# __TITLE__

A **single-file** LoLLMs app: everything lives in `index.html`.

## Contract

| File | Required | Purpose |
| --- | --- | --- |
| `index.html` | yes | The whole app: markup, styles and script. |
| `icon.png` / `icon.svg` | no | App icon (PNG or SVG) shown in the Apps Studio, the sidebar and the published menu. |
| `README.md` | no | This file â€” what the app does. |
| `LICENSE.md` | no | License for the app. |
| `app.backend.json` | no | Database declaration (see `BACKEND.md`). |

The platform serves `index.html` from the app's own sub-path and injects
`window.appDB` before your script runs. No build step, no bundler, no port.

## Platform endpoints available to the app

These are already authenticated for the current user â€” the app never handles a
token itself.

| Endpoint | Purpose |
| --- | --- |
| `GET  /api/apps-studio/data/{owner}/{slug}/me` | Who is using the app (`username`, `is_admin`). |
| `GET  /api/apps-studio/data/{owner}/{slug}/schema` | The tables this app declared. |
| `CRUD /api/apps-studio/data/{owner}/{slug}/tables/{table}` | Rows of a declared table. |
| `POST /api/apps-studio/data/{owner}/{slug}/query` | Read-only `SELECT`. |

`window.appDB` wraps all of them:

```js
const me = await appDB.me();          // { username, is_admin, ... }
await appDB.table('notes').list();     // { rows, total }
await appDB.table('notes').create({ title: 'Hi' });
```

Identity is resolved from the platform session, so an app can safely render
"hello &lt;username&gt;" or gate features on `is_admin` without ever seeing a JWT.
"""

_STARTER_LICENSE = """MIT License

Copyright (c) __YEAR__ __OWNER__

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
"""


def bootstrap_project_files(username: str, project_id: str, author: str) -> None:
    """
    Seed a brand-new project with the single-file starter app and its docs.

    ``index.html`` is written by ``create_app`` (it carries the project title),
    so only the optional sidecar files are seeded here. ``app.backend.json`` is
    included so the app starts with a working database and a `notes` table.
    """
    discussion = _load_project(username, project_id)
    settings = _read_settings(discussion)
    title = settings["title"]
    year = str(__import__("datetime").date.today().year)

    for path, content in (
        ("README.md", _STARTER_README.replace("__TITLE__", title)),
        ("LICENSE.md", _STARTER_LICENSE.replace("__YEAR__", year).replace("__OWNER__", author)),
        (BACKEND_SCHEMA_FILENAME, _STARTER_SCHEMA),
        ("BACKEND.md", _STARTER_BACKEND_DOC),
        # The asset contract is a context file: the companion must know how to
        # generate, reference and verify art before it writes a game. It is
        # rendered from the live settings so an already-populated app lists its
        # real inventory instead of a stale empty manifest.
        ("ASSETS.md", _build_assets_doc(settings)),
    ):
        # Contract files are loaded into the chat context: the builder must see
        # the backend declaration it has to respect.
        _write_text_file(discussion, path, content, author, active=_is_context_file(path))

    settings = _bump_files_rev(_read_settings(discussion))
    _write_settings(discussion, settings)
    discussion.commit()







