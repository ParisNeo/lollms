# backend/routers/discussion/artefacts.py
import base64
import io
import time
import asyncio
import uuid
import requests
import re
import os
import mimetypes
from datetime import datetime
from pathlib import Path
from urllib.parse import urlparse, unquote
from typing import List, Optional, Dict, Any
import pipmaster as pm
import shutil
import tempfile
from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, Form, status, Body, Response, Request
from fastapi.responses import FileResponse

from sqlalchemy.orm import Session
from ascii_colors import trace_exception

from backend.config import SERVER_CONFIG
from backend.db import get_db
from backend.models import DiscussionInfo, UserAuthDetails, ArtefactInfo, ArtefactCreateManual, ArtefactUpdate, ExportContextRequest, LoadArtefactRequest, TaskInfo, UnloadArtefactRequest, UrlImportRequest, ArtefactAndDataZoneUpdateResponse
from backend.models.personality import PersonalitySendRequest
from backend.models.discussion import ArtefactUploadResponse
from backend.session import get_current_active_user, get_current_db_user_from_token, get_user_lollms_client, is_sentence_transformer_vectorizer
from backend.security import decode_main_access_token
from backend.discussion import get_user_discussion
from backend.routers.discussion.helpers import get_discussion_and_owner_for_request
from backend.task_manager import task_manager
from backend.tasks.artefact_tasks import _import_artefact_from_url_task, _import_artefact_task, _clean_url_to_title
from backend.tasks.utils import _to_task_info
from lollms_client.lollms_artefact import ArtefactVisibility

try:
    import extract_msg
except ImportError:
    extract_msg = None

try:
    from youtube_transcript_api import YouTubeTranscriptApi
except ImportError:
    YouTubeTranscriptApi = None

from backend.db import get_db
from backend.db.models.user import User as DBUser
from backend.db.models.saved_artefact import SavedArtefact, SharedArtefactLink
from pydantic import BaseModel

OFFICE_EXTENSIONS = {".pptx", ".docx", ".xlsx", ".xls"}
OFFICE_MIME_TYPES = {
    ".pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ".xls": "application/vnd.ms-excel",
}
IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp"}
IMAGE_MIME_TYPES = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".gif": "image/gif",
    ".webp": "image/webp",
    ".bmp": "image/bmp",
}
AUDIO_EXTENSIONS = {".mp3", ".wav", ".ogg", ".oga", ".m4a", ".flac", ".webm", ".aac", ".opus"}
AUDIO_MIME_TYPES = {
    ".mp3": "audio/mpeg", ".mpga": "audio/mpeg",
    ".wav": "audio/wav", ".wave": "audio/wav",
    ".ogg": "audio/ogg", ".oga": "audio/ogg",
    ".opus": "audio/ogg",
    ".m4a": "audio/mp4", ".aac": "audio/aac",
    ".flac": "audio/flac",
    ".webm": "audio/webm",
    ".wma": "audio/x-ms-wma",
}
BINARY_ASSET_MARKER = {"__binary_asset__": True}

# Extensions that MUST only ever be written as real binary bytes (never as the
# text of a discussion artefact). A text artefact carrying one of these suffixes
# — e.g. a "### Data File Generated" tool-result stub titled ``textures/a.png``
# — must never be synced/materialised onto disk, or it overwrites the genuine
# image/audio/font/model bytes with prose and breaks the served asset.
BINARY_ASSET_EXTENSIONS = IMAGE_EXTENSIONS | AUDIO_EXTENSIONS | {
    ".pdf", ".zip", ".gz", ".tgz", ".tar", ".7z", ".rar",
    ".glb", ".gltf", ".obj", ".fbx", ".stl",
    ".ttf", ".otf", ".woff", ".woff2", ".eot",
    ".mp4", ".webm", ".mov", ".mkv", ".avi",
    ".ico", ".psd", ".tiff", ".tif",
}


def _is_binary_asset_path(title: str) -> bool:
    return Path(title or "").suffix.lower() in BINARY_ASSET_EXTENSIONS


def _is_audio_filename(title: str) -> bool:
    return Path(title or "").suffix.lower() in AUDIO_EXTENSIONS

def _audio_media_type(title: str) -> str:
    return AUDIO_MIME_TYPES.get(Path(title or "").suffix.lower(), "application/octet-stream")

def _is_image_filename(title: str) -> bool:
    return Path(title or "").suffix.lower() in IMAGE_EXTENSIONS

def _image_media_type(title: str) -> str:
    return IMAGE_MIME_TYPES.get(Path(title or "").suffix.lower(), "application/octet-stream")

def _is_office_filename(title: str) -> bool:
    return Path(title or "").suffix.lower() in OFFICE_EXTENSIONS

def _office_media_type(title: str) -> str:
    return OFFICE_MIME_TYPES.get(Path(title or "").suffix.lower(), "application/octet-stream")

# ─── Data-grid / SQL-Sandbox helpers ──────────────────────────────────────────
# Max rows returned by grid-data and query endpoints to bound memory & payload.
MAX_GRID_ROWS = 10000

# Filename extensions treated as tabular data sources by the grid endpoints.
CSV_LIKE_EXTENSIONS = {".csv", ".tsv"}
EXCEL_EXTENSIONS = {".xlsx", ".xls", ".xlsm"}

def _parse_csv_like_to_table(text: str, delimiter: str) -> tuple:
    """Parse a CSV/TSV string into (columns, rows-of-dicts).

    First row = header. Short rows are padded with empty strings so that every
    row dict has every column key. Values cast to str for JSON safety.
    """
    import csv as _csv
    if not text:
        return [], []
    # Sniff-lite: strip BOM, normalise newlines; csv.reader handles quoting.
    if text.startswith("\ufeff"):
        text = text[1:]
    reader = _csv.reader(io.StringIO(text), delimiter=delimiter)
    try:
        header = next(reader)
    except StopIteration:
        return [], []
    header = [str(c or "").strip() or f"col_{i+1}" for i, c in enumerate(header)]
    # De-duplicate header names to keep dict keys unique.
    seen = {}
    for i, h in enumerate(header):
        base = h
        n = 1
        while h in seen.values():
            n += 1
            h = f"{base}_{n}"
        seen[i] = h
    header = [seen[i] for i in range(len(header))]
    rows = []
    for idx, raw in enumerate(reader):
        if idx >= MAX_GRID_ROWS:
            break
        padded = list(raw) + [""] * (len(header) - len(raw))
        rows.append({header[i]: str(padded[i]) for i in range(len(header))})
    return header, rows

def _parse_json_like_to_table(text: str) -> tuple:
    """Coerce a JSON list-of-objects / object-of-lists into (columns, rows)."""
    import json as _json
    try:
        data = _json.loads(text)
    except Exception:
        return [], []
    if isinstance(data, list) and data and isinstance(data[0], dict):
        keys = []
        for item in data:
            for k in item.keys():
                if k not in keys:
                    keys.append(k)
        rows = [{k: ("" if item.get(k) is None else str(item.get(k))) for k in keys} for item in data[:MAX_GRID_ROWS]]
        return keys, rows
    if isinstance(data, dict):
        # dict of lists → transpose
        keys = list(data.keys())
        if all(isinstance(v, list) for v in data.values()):
            length = max((len(v) for v in data.values()), default=0)
            rows = []
            for i in range(min(length, MAX_GRID_ROWS)):
                rows.append({k: ("" if i >= len(data[k]) else str(data[k][i])) for k in keys})
            return keys, rows
        # single object → one row
        return keys, [{k: ("" if data.get(k) is None else str(data.get(k))) for k in keys}]
    return [], []

def _parse_excel_to_sheets(raw_bytes: bytes) -> dict:
    """Parse an XLSX/XLS byte stream into {sheetName: {columns, rows}}. Requires openpyxl."""
    try:
        from openpyxl import load_workbook
    except ImportError as e:
        raise HTTPException(status_code=400, detail=f"Excel grid rendering requires openpyxl: {e}")
    wb = load_workbook(io.BytesIO(raw_bytes), data_only=True, read_only=True)
    payload = {}
    for sheet_name in wb.sheetnames:
        ws = wb[sheet_name]
        columns = []
        rows = []
        try:
            it = ws.iter_rows(values_only=True)
            header = next(it, None)
            if header is None:
                payload[sheet_name] = {"columns": [], "rows": []}
                continue
            columns = [str(c) if c is not None else f"col_{i+1}" for i, c in enumerate(header)]
            for idx, raw in enumerate(it):
                if idx >= MAX_GRID_ROWS:
                    break
                padded = list(raw) + [None] * (len(columns) - len(raw))
                rows.append({columns[i]: ("" if padded[i] is None else str(padded[i])) for i in range(len(columns))})
        finally:
            pass
        payload[sheet_name] = {"columns": columns, "rows": rows}
    wb.close()
    return payload

def _sanitize_sqlite_identifier(name: str, index: int) -> str:
    """Produce a valid, unambiguous SQLite column identifier from a raw header."""
    import re as _re
    base = _re.sub(r"[^A-Za-z0-9_]", "_", (name or "").strip())
    if not base:
        base = f"c_{index + 1}"
    if base[0].isdigit():
        base = f"c_{base}"
    return base

def _build_sqlite_from_table(columns: list, rows: list) -> tuple:
    """Build an in-memory SQLite DB with a single table `data`.

    Returns (connection, sanitized_columns, mapping sanitized→original).
    """
    import sqlite3 as _sqlite3
    sanitized = []
    mapping = {}
    used = set()
    for i, col in enumerate(columns):
        base = _sanitize_sqlite_identifier(col, i)
        candidate = base
        n = 1
        while candidate in used:
            n += 1
            candidate = f"{base}_{n}"
        used.add(candidate)
        sanitized.append(candidate)
        mapping[candidate] = col
    conn = _sqlite3.connect(":memory:")
    col_defs = ", ".join(f'"{c}" TEXT' for c in sanitized)
    conn.execute(f"CREATE TABLE data ({col_defs})")
    if rows and sanitized:
        placeholders = ", ".join("?" * len(sanitized))
        insert_sql = f"INSERT INTO data VALUES ({placeholders})"
        values = [tuple(str(r.get(orig, "")) for orig in columns) for r in rows]
        conn.executemany(insert_sql, values)
    conn.commit()
    return conn, sanitized, mapping

def _stream_audio_with_range(file_path: Path, request_range: Optional[str], filename: str, media_type: str):
    from fastapi import Request
    from starlette.responses import StreamingResponse
    file_size = file_path.stat().st_size
    start, end = 0, file_size - 1
    status_code = 200
    if request_range:
        import re as _re
        m = _re.match(r"bytes=(\d*)-(\d*)", request_range.strip())
        if m:
            if m.group(1):
                start = int(m.group(1))
            if m.group(2):
                end = min(int(m.group(2)), file_size - 1)
            if start <= end:
                status_code = 206
            else:
                start, end = 0, file_size - 1
    content_length = end - start + 1
    def _iter():
        with open(file_path, "rb") as f:
            f.seek(start)
            remaining = content_length
            while remaining > 0:
                chunk = f.read(min(64 * 1024, remaining))
                if not chunk:
                    break
                remaining -= len(chunk)
                yield chunk
    headers = {
        "Accept-Ranges": "bytes",
        "Content-Length": str(content_length),
        "Content-Disposition": f'inline; filename="{filename}"',
    }
    if status_code == 206:
        headers["Content-Range"] = f"bytes {start}-{end}/{file_size}"
    return StreamingResponse(_iter(), status_code=status_code, headers=headers, media_type=media_type)

class IndividualShareRequest(BaseModel):
    target_username: str
    permission_level: str = "interact"

class WikipediaSearchRequest(BaseModel):
    query: str

class WikipediaImportItem(BaseModel):
    title: str
    url: str

class WikipediaImportSelectedRequest(BaseModel):
    items: List[WikipediaImportItem]
    auto_load: bool = True

class ArxivSearchRequest(BaseModel):
    query: Optional[str] = None
    author: Optional[str] = None
    year: Optional[int] = None
    max_results: int = 5

class ArxivImportItem(BaseModel):
    id: str
    title: str
    mode: str = "abstract"

class ArxivImportSelectedRequest(BaseModel):
    items: List[ArxivImportItem]
    auto_load: bool = True

class WebSearchRequest(BaseModel):
    query: str
    provider: str

class WikipediaImportRequest(BaseModel):
    query: str
    auto_load: bool = True

class YoutubeTranscriptImportRequest(BaseModel):
    video_url: str
    language: str = "en"
    auto_load: bool = True

class GithubImportRequest(BaseModel):
    url: str
    auto_load: bool = True

class GithubSearchRequest(BaseModel):
    query: str

class StackOverflowImportRequest(BaseModel):
    url: str
    auto_load: bool = True

class StackOverflowSearchRequest(BaseModel):
    query: str

class ArtefactRenameRequest(BaseModel):
    new_title: str

class ArtefactSquashRequest(BaseModel):
    keep_versions: Optional[List[int]] = None
    keep_last_n: Optional[int] = None
    target_version: Optional[int] = None

class ArtefactCleanupRequest(BaseModel):
    keep_count: int = 5
    min_age_hours: Optional[float] = None

class SendArtefactToDatastoreRequest(BaseModel):
    datastore_id: str

class BatchSendArtefactsToDatastoreRequest(BaseModel):
    artefact_titles: List[str]
    datastore_id: str
    remove_from_discussion: bool = True

class CreateDataStoreFromArtefactsRequest(BaseModel):
    name: str
    description: Optional[str] = None
    vectorizer_name: Optional[str] = None
    vectorizer_config: Optional[Dict[str, Any]] = None
    chunk_size: Optional[int] = None
    chunk_overlap: Optional[int] = None
    chunking_strategy: Optional[str] = "recursive"
    chunking_kwargs: Optional[Dict[str, Any]] = None
    artefact_titles: List[str] = []
    remove_from_discussion: bool = True
    link_to_discussion: bool = True

class AudioExportRequest(BaseModel):
    title: str
    content: str

async def _resolve_asset_user(request: Request) -> UserAuthDetails:
    """Authenticate a browser-initiated sub-resource request (iframe/audio/img).

    Such requests cannot set an ``Authorization`` header, so we accept the JWT
    from (1) the standard Bearer header, (2) a ``token`` query parameter, or
    (3) an ``access_token`` / ``lollms_token`` cookie. We reuse the canonical
    ``get_current_db_user_from_token`` validation so expiry / password-change /
    account-type checks stay identical to header auth.
    """
    token = None
    auth_header = request.headers.get("Authorization") or ""
    if auth_header.lower().startswith("bearer "):
        token = auth_header[7:].strip()
    if not token:
        token = request.query_params.get("token")
    if not token:
        token = request.cookies.get("access_token") or request.cookies.get("lollms_token")

    if not token:
        raise HTTPException(status_code=401, detail="Not authenticated", headers={"WWW-Authenticate": "Bearer"})

    # An app-scoped capability token is accepted here (this resolver serves
    # app documents + their sub-resources) but NOT as a full session. Validate
    # the underlying user directly, then record the scope on request.state so
    # each app-facing endpoint can confirm the token is scoped to *its* app.
    from backend.security import (
        APP_SCOPE_CLAIM,
        decode_main_access_token,
        is_app_scoped_payload,
    )

    decoded = decode_main_access_token(token)
    app_scope = decoded.get(APP_SCOPE_CLAIM) if is_app_scoped_payload(decoded) else None

    if app_scope:
        # An app-scoped token may only reach the app it was minted for. The
        # app-facing route family carries `{owner_username}/{slug}` in the path,
        # so match the scope against that pair — one check covers serve, data,
        # powers and console. A mismatch is a hard 403.
        _path = str(getattr(request.url, "path", "") or "")
        _expected = f"/{app_scope}/"
        _suffix = f"/{app_scope}"
        if _expected not in _path and not _path.endswith(_suffix):
            raise HTTPException(
                status_code=403,
                detail="This app credential is not valid for this app.",
            )

    db = next(get_db())
    try:
        if app_scope:
            # Do NOT route app-scoped tokens through the interactive session
            # validator (it rejects them). Validate the user without the session
            # cache/side effects instead.
            username = (decoded or {}).get("sub")
            if not username:
                raise HTTPException(status_code=401, detail="Not authenticated")
            from backend.db.models.user import User as DBUser
            db_user = db.query(DBUser).filter(DBUser.username == username).first()
            if not db_user or not db_user.is_active:
                raise HTTPException(status_code=401, detail="Not authenticated")
            user = get_current_active_user(db_user=db_user)
        else:
            db_user = get_current_db_user_from_token(token=token, db=db)
            # Build the detached pydantic user while the session is still open so
            # attribute access in get_current_active_user never touches a closed
            # connection.
            user = get_current_active_user(db_user=db_user)
    finally:
        db.close()
    # Stash the raw token so HTML-serving endpoints can mint a short-lived
    # cookie that authenticates the document's child asset requests (audio,
    # images, css, js) which cannot carry an Authorization header.
    try:
        request.state.asset_token = token
        request.state.app_scope = app_scope
    except Exception:
        pass
    return user


def _force_persist_artefact_metadata(discussion) -> None:
    """Persist artefact metadata after an in-place visibility change.

    lollms_client's ``ArtefactManager._save_all()`` short-circuits when handed
    the very list object already stored in ``discussion.metadata['_artefacts']``
    (``current is to_persist``), which is exactly what ``set_visibility()``
    passes (it mutates the stored list in place). The change then only lives in
    memory and is lost on the next reload. Re-assigning a fresh list makes the
    SQLAlchemy JSON column dirty so ``commit()`` actually writes it.
    """
    meta = dict(getattr(discussion, 'metadata', None) or {})
    arts = meta.get('_artefacts')
    if isinstance(arts, list):
        meta['_artefacts'] = [dict(a) if isinstance(a, dict) else a for a in arts]
        discussion.metadata = meta
    if hasattr(discussion, 'touch'):
        discussion.touch()
    discussion.commit()


def _normalize_visibility(art: dict) -> str:
    """Return the artefact visibility tier as a plain uppercase string.

    The lollms_client record may expose it as an enum (``ArtefactVisibility``),
    a plain string, or not at all (legacy records that only carry an
    ``active``/``is_active`` flag). The UI needs an explicit tier, so we derive
    one here rather than letting callers guess.
    """
    raw = art.get('visibility')
    if raw is None:
        raw = art.get('state')
    name = getattr(raw, 'name', None) or (raw if isinstance(raw, str) else None)
    if name:
        normalized = str(name).strip().upper()
        if normalized == 'LOCKED':
            normalized = 'TREE_LOCKED'
        if normalized in ('FULL', 'METADATA', 'TREE_UNLOCKABLE', 'TREE_LOCKED', 'HIDDEN', 'SINGLE_ROUND'):
            return normalized
    is_active = bool(art.get('active') or art.get('is_active'))
    return 'FULL' if is_active else 'TREE_UNLOCKABLE'


def sync_artefacts_preserving_visibility(discussion, titles=None) -> list:
    """Materialise artefacts to the workspace WITHOUT touching visibility.

    lollms_client's ``ArtefactManager.sync_to_workspace()`` is a pure
    disk-heal by default since the upstream fix: the implicit ``activate()``
    promotion is opt-in (``activate=True``) and ``_set_active()`` no longer
    rewrites the visibility tier. We therefore simply call it with default
    arguments — never ``activate=True`` — so the user's tier (TREE_UNLOCKABLE,
    METADATA, TREE_LOCKED, HIDDEN, …) survives the per-turn sync.

    Returns the list of synced titles.
    """
    art_store = getattr(discussion, 'artefacts', None)
    if art_store is None or not hasattr(art_store, 'sync_to_workspace'):
        return []

    if titles is None:
        titles = [a.get('title') for a in (art_store.list() or []) if isinstance(a, dict) and a.get('title')]
    # Never sync a binary-extension artefact: a text artefact titled e.g.
    # ``textures/chick.png`` would be written over the real binary asset in the
    # workspace, corrupting the served image. Binaries are owned by the asset
    # store, not by text artefacts.
    titles = [t for t in titles if t and not _is_binary_asset_path(t)]

    synced = []
    for title in titles:
        try:
            art_store.sync_to_workspace(title)
            synced.append(title)
        except Exception as sync_ex:
            print(f"[sync_artefacts_to_workspace] Failed to sync '{title}': {sync_ex}")
    return synced


def _map_artefact_for_ui(art: dict, discussion_id: str = None) -> dict:
    mapped = {k: v for k, v in art.items() if k not in ['content', 'images']}
    if 'discussion_id' not in mapped and discussion_id:
        mapped['discussion_id'] = discussion_id
    mapped_type = art.get('type', 'document')
    if mapped_type in ('document', 'file') and _is_audio_filename(mapped.get('title', '')):
        mapped_type = 'audio'
    mapped['artefact_type'] = mapped_type
    visibility = _normalize_visibility(art)
    mapped['visibility'] = visibility
    mapped['is_loaded'] = bool(
        art.get('active') or art.get('is_active') or visibility == 'FULL'
    )
    for date_key in ['created_at', 'updated_at']:
        if isinstance(mapped.get(date_key), datetime):
            mapped[date_key] = mapped[date_key].isoformat()
    return mapped

def _map_saved_artefact_for_ui(saved: SavedArtefact, current_user_id: Optional[int] = None) -> dict:
    author_val = "Me"
    if current_user_id is not None and saved.owner_user_id != current_user_id and saved.owner:
        author_val = f"Shared by {saved.owner.username}"
    elif saved.description:
        if saved.description.startswith("Shared by ") or saved.description == "Shared":
            author_val = saved.description
    saved_type = saved.artefact_type or "document"
    if saved_type in ('document', 'file') and _is_audio_filename(saved.title):
        saved_type = 'audio'
    return {
        "title": saved.title,
        "version": saved.version,
        "is_loaded": False,
        "author": author_val,
        "artefact_type": saved_type,
        "created_at": saved.created_at.isoformat() if saved.created_at else datetime.now().isoformat(),
        "updated_at": saved.updated_at.isoformat() if saved.updated_at else datetime.now().isoformat(),
        "content": saved.content,
        "discussion_id": "saved"
    }

def build_artefacts_router(router: APIRouter):
    try:
        import arxiv
    except ImportError:
        pm.ensure_packages("arxiv")
        import arxiv

    @router.post("/{discussion_id}/artefacts/web/search", response_model=List[Dict[str, Any]])
    async def search_web(
        discussion_id: str,
        request: WebSearchRequest,
        current_user: UserAuthDetails = Depends(get_current_active_user),
        db: Session = Depends(get_db)
    ):
        discussion, _, _, _ = await get_discussion_and_owner_for_request(discussion_id, current_user, db)
        try:
            results = discussion.search_web(request.query, request.provider)
            return results
        except Exception as e:
            trace_exception(e)
            raise HTTPException(status_code=500, detail=f"Search failed: {e}")

    @router.delete("/{discussion_id}/artefacts/{artefact_title:path}/version/{version}")
    async def delete_artefact_version(
        discussion_id: str,
        artefact_title: str,
        version: int,
        current_user: UserAuthDetails = Depends(get_current_active_user),
        db: Session = Depends(get_db)
    ):
        """
        Deletes a specific version of an artefact.
        If the deleted version was the active one, the system automatically 
        promotes the next highest available version to be the active one.
        """
        discussion, _, _, _ = await get_discussion_and_owner_for_request(discussion_id, current_user, db, 'interact')
        decoded_title = unquote(artefact_title)
        
        # 1. Determine if the version being deleted is currently active
        history = discussion.artefacts.get_version_history(decoded_title)
        target_version_record = next((v for v in history if v["version"] == version), None)
        is_deleting_active = target_version_record and target_version_record.get("is_active", False)

        # 2. Perform the deletion
        removed = discussion.artefacts.remove(decoded_title, version=version)
        if removed == 0:
            raise HTTPException(status_code=404, detail="Version not found.")
            
        # 3. Handle Active Fallback Promotion
        if is_deleting_active:
            # Filter out the deleted version and find the next highest version
            remaining_versions = [v for v in history if v["version"] != version]
            if remaining_versions:
                # Sort descending to get the highest remaining version
                remaining_versions.sort(key=lambda x: x["version"], reverse=True)
                new_active_version = remaining_versions[0]["version"]
                
                # Promote to FULL visibility
                discussion.artefacts.set_visibility(
                    decoded_title, 
                    ArtefactVisibility.FULL, 
                    version=new_active_version
                )
                print(f"INFO: Active version {version} deleted. Automatically promoted version {new_active_version} to active.")
            else:
                print(f"INFO: Deleted last remaining version of '{decoded_title}'.")

        _force_persist_artefact_metadata(discussion)
        return {"message": f"Version {version} deleted."}

    @router.delete("/{discussion_id}/artefacts/{artefact_title:path}/images/{index}")
    async def delete_binary_image_endpoint(
        discussion_id: str,
        artefact_title: str,
        index: int,
        current_user: UserAuthDetails = Depends(get_current_active_user),
        db: Session = Depends(get_db)
    ):
        discussion, _, _, _ = await get_discussion_and_owner_for_request(discussion_id, current_user, db, 'interact')
        decoded_title = unquote(artefact_title)

        try:
            for art in discussion.list_artefacts():
                if art.get("title", "").lower() == decoded_title.lower():
                    decoded_title = art["title"]
                    break
        except Exception:
            pass

        try:
            associated_images = discussion.artefacts.get_associated_images(decoded_title)
            if associated_images:
                sorted_images = sorted(associated_images, key=lambda x: x.get('index', 0))
                images = [img['data'] for img in sorted_images]
            else:
                comp_art = discussion.get_artefact(title=f"{decoded_title}::images")
                if comp_art and 'images' in comp_art:
                    images = comp_art['images']
                else:
                    images = []

            if not images or index < 0 or index >= len(images):
                raise HTTPException(status_code=404, detail="Image index out of range")

            images[index] = ""
            latest_art = discussion.get_artefact(title=decoded_title)
            existing_content = latest_art.get('content', '') if latest_art else ''
            existing_type = latest_art.get('artefact_type', 'document') if latest_art else 'document'

            escaped_title = re.escape(decoded_title)
            tag_pattern = re.compile(rf'<artefact_image\s+id=["\']{escaped_title}::{index}["\']\s*/?>', re.IGNORECASE)
            updated_content = tag_pattern.sub("", existing_content)

            discussion.artefacts.update(
                title=decoded_title,
                new_content=updated_content,
                new_type=existing_type,
                new_images=images,
                bump_version=False,
                active=True
            )

            comp_title = f"{decoded_title}::images"
            if discussion.get_artefact(title=comp_title):
                discussion.update_artefact(
                    title=comp_title,
                    content="",
                    images=images,
                    author=current_user.username
                )

            discussion.commit()
            return {"message": "Image deleted successfully", "remaining_count": len([img for img in images if img])}

        except HTTPException as he:
            raise he
        except Exception as e:
            trace_exception(e)
            raise HTTPException(status_code=500, detail=str(e))

    @router.get("/artefacts/all", response_model=List[ArtefactInfo])
    async def list_all_user_artefacts(
        current_user: UserAuthDetails = Depends(get_current_active_user),
        db: Session = Depends(get_db)
    ):
        from sqlalchemy import or_, and_

        shared_links = db.query(SharedArtefactLink).filter(
            SharedArtefactLink.shared_with_user_id == current_user.id
        ).all()

        shared_conditions = []
        for link in shared_links:
            shared_conditions.append(
                and_(
                    SavedArtefact.owner_user_id == link.owner_user_id,
                    SavedArtefact.title == link.artefact_title
                )
            )

        if shared_conditions:
            query = db.query(SavedArtefact).filter(
                or_(
                    SavedArtefact.owner_user_id == current_user.id,
                    *shared_conditions
                )
            )
        else:
            query = db.query(SavedArtefact).filter(SavedArtefact.owner_user_id == current_user.id)

        saved_list = query.order_by(SavedArtefact.updated_at.desc()).all()
        return [_map_saved_artefact_for_ui(s, current_user.id) for s in saved_list]

    @router.get("/{discussion_id}/artefacts", response_model=List[ArtefactInfo])
    async def list_discussion_artefacts(
        discussion_id: str,
        current_user: UserAuthDetails = Depends(get_current_active_user),
        db: Session = Depends(get_db)  
    ):
        discussion, _, _, _ = await get_discussion_and_owner_for_request(discussion_id, current_user, db)
        if not discussion:
            raise HTTPException(status_code=404, detail="Discussion not found")
        raw_artefacts = discussion.list_artefacts()
        return [_map_artefact_for_ui(art, discussion_id) for art in raw_artefacts]

    @router.post("/{discussion_id}/artefacts", response_model=TaskInfo, status_code=status.HTTP_202_ACCEPTED)
    async def add_discussion_artefact(
        discussion_id: str,
        file: UploadFile = File(...),
        extract_images: bool = Form(True),
        pdf_mode: str = Form("text_images"),
        auto_load: bool = Form(True),
        on_conflict: str = Form("suffix"),
        artefact_type: Optional[str] = Query(None),
        current_user: UserAuthDetails = Depends(get_current_active_user),
        db: Session = Depends(get_db) 
    ):
        _, owner_username, _, _ = await get_discussion_and_owner_for_request(discussion_id, current_user, db, 'interact')

        from backend.session import get_user_temp_uploads_path
        temp_dir = get_user_temp_uploads_path(current_user.username)
        temp_id = str(uuid.uuid4())
        suffix = Path(file.filename).suffix if file.filename else '.tmp'
        temp_file_path = temp_dir / f"{temp_id}_import{suffix}"

        try:
            with open(temp_file_path, "wb") as buffer:
                shutil.copyfileobj(file.file, buffer)
        except Exception as e:
            raise HTTPException(status_code=500, detail=f"Failed to write uploaded file to temp disk: {e}")

        task = task_manager.submit_task(
            name=f"Importing document: {file.filename or 'unnamed'}",
            target=_import_artefact_task,
            args=(owner_username, discussion_id, str(temp_file_path.resolve()), file.filename or 'unnamed', pdf_mode, auto_load, on_conflict),
            description=f"AI is ingesting '{file.filename or 'unnamed'}' (mode: {pdf_mode}) and building workspace context...",
            owner_username=current_user.username
        )
        return task

    @router.post("/{discussion_id}/artefacts/import_url", response_model=TaskInfo, status_code=status.HTTP_202_ACCEPTED)
    async def import_artefact_from_url(
        discussion_id: str,
        request: UrlImportRequest,
        current_user: UserAuthDetails = Depends(get_current_active_user),
        db: Session = Depends(get_db)
    ):
        """Scrapes a URL and imports it into the discussion workspace as an artefact."""
        _, owner_username, _, _ = await get_discussion_and_owner_for_request(discussion_id, current_user, db, 'interact')

        task = task_manager.submit_task(
            name=f"Import from URL: {request.url[:40]}",
            target=_import_artefact_from_url_task,
            args=(owner_username, discussion_id, request.url, request.depth, request.process_with_ai),
            description=f"Scraping {request.url} (depth={request.depth}) into workspace...",
            owner_username=current_user.username
        )
        return task

    @router.post("/{discussion_id}/artefacts/wikipedia/search", response_model=List[Dict[str, str]])
    async def search_wikipedia(
        discussion_id: str,
        request: WikipediaSearchRequest,
        current_user: UserAuthDetails = Depends(get_current_active_user),
        db: Session = Depends(get_db)
    ):
        discussion, _, _, _ = await get_discussion_and_owner_for_request(discussion_id, current_user, db)
        try:
            results = discussion.search_wikipedia(request.query)
            return results
        except Exception as e:
            trace_exception(e)
            raise HTTPException(status_code=500, detail=f"Wikipedia search failed: {e}")

    @router.post("/{discussion_id}/artefacts/sync", response_model=Dict[str, int])
    async def sync_discussion_workspace(
        discussion_id: str,
        current_user: UserAuthDetails = Depends(get_current_active_user),
        db: Session = Depends(get_db)
    ):
        """
        Runs a bidirectional sync scan between disk workspace_data/ and the database.
        Detects new tool-written files and restores accidentally deleted files.
        """
        discussion, _, _, _ = await get_discussion_and_owner_for_request(discussion_id, current_user, db, 'interact')
        try:
            report = discussion.sync_workspace_to_artefacts()
            discussion.commit()
            return report
        except Exception as e:
            trace_exception(e)
            raise HTTPException(status_code=500, detail=f"Workspace sync failed: {e}")

    @router.get("/{discussion_id}/artefacts/{artefact_title:path}/export_archive")
    async def export_standalone_archive(
        discussion_id: str,
        artefact_title: str,
        current_user: UserAuthDetails = Depends(get_current_active_user),
        db: Session = Depends(get_db)
    ):
        """Exports a single artefact along with its entire version history into a .laa archive."""
        discussion, _, _, _ = await get_discussion_and_owner_for_request(discussion_id, current_user, db)
        decoded_title = unquote(artefact_title)
        from werkzeug.utils import secure_filename
        safe_filename_stem = secure_filename(decoded_title) or "artefact"

        with tempfile.TemporaryDirectory() as temp_dir:
            temp_dir_path = Path(temp_dir).resolve()
            output_path = (temp_dir_path / f"{safe_filename_stem}.laa").resolve()
            if not output_path.is_relative_to(temp_dir_path):
                raise HTTPException(status_code=400, detail="Invalid artefact title for export.")
            try:
                discussion.artefacts.export_artefact_to_archive(decoded_title, str(output_path))
                return Response(
                    content=output_path.read_bytes(),
                    media_type="application/octet-stream",
                    headers={"Content-Disposition": f'attachment; filename="{safe_filename_stem}.laa"'}
                )
            except Exception as e:
                trace_exception(e)
                raise HTTPException(status_code=500, detail=f"Failed to export standalone archive: {e}")

    @router.post("/{discussion_id}/artefacts/import_archive", response_model=ArtefactInfo)
    async def import_standalone_archive(
        discussion_id: str,
        file: UploadFile = File(...),
        activate: bool = Query(True),
        current_user: UserAuthDetails = Depends(get_current_active_user),
        db: Session = Depends(get_db)
    ):
        """Imports an artefact with its complete history from a .laa archive."""
        discussion, _, _, _ = await get_discussion_and_owner_for_request(discussion_id, current_user, db, 'interact')

        with tempfile.NamedTemporaryFile(delete=False, suffix=".laa") as temp_file:
            shutil.copyfileobj(file.file, temp_file)
            temp_path = Path(temp_file.name)

        try:
            imported_record = discussion.artefacts.import_artefact_from_archive(str(temp_path), activate=activate)
            discussion.commit()
            return _map_artefact_for_ui(imported_record, discussion_id)
        except Exception as e:
            trace_exception(e)
            raise HTTPException(status_code=500, detail=f"Failed to import standalone archive: {e}")
        finally:
            temp_path.unlink(missing_ok=True)

    @router.post("/{discussion_id}/artefacts/export_bundle")
    async def export_linked_bundle(
        discussion_id: str,
        paths: List[str] = Body(..., description="Relative paths inside workspace_data to package"),
        include_versions: bool = Body(False),
        current_user: UserAuthDetails = Depends(get_current_active_user),
        db: Session = Depends(get_db)
    ):
        """Bundles multiple linked artefacts into a unified .lab package preserving folder structures."""
        discussion, _, _, _ = await get_discussion_and_owner_for_request(discussion_id, current_user, db)

        with tempfile.TemporaryDirectory() as temp_dir:
            output_path = Path(temp_dir) / "bundle.lab"
            try:
                discussion.artefacts.export_artefact_bundle(
                    paths=paths,
                    output_path=str(output_path),
                    include_versions=include_versions
                )
                return Response(
                    content=output_path.read_bytes(),
                    media_type="application/octet-stream",
                    headers={"Content-Disposition": 'attachment; filename="bundle.lab"'}
                )
            except Exception as e:
                trace_exception(e)
                raise HTTPException(status_code=500, detail=f"Failed to package linked bundle: {e}")

    @router.post("/{discussion_id}/artefacts/import_bundle", response_model=List[ArtefactInfo])
    async def import_linked_bundle(
        discussion_id: str,
        file: UploadFile = File(...),
        activate: bool = Query(True),
        current_user: UserAuthDetails = Depends(get_current_active_user),
        db: Session = Depends(get_db)
    ):
        """Ingests a .lab package, unzipping into workspace_data and auto-registering files."""
        discussion, _, _, _ = await get_discussion_and_owner_for_request(discussion_id, current_user, db, 'interact')

        with tempfile.NamedTemporaryFile(delete=False, suffix=".lab") as temp_file:
            shutil.copyfileobj(file.file, temp_file)
            temp_path = Path(temp_file.name)

        try:
            discussion.artefacts.import_artefact_bundle(str(temp_path), activate=activate)
            discussion.commit()
            return [_map_artefact_for_ui(art, discussion_id) for art in discussion.list_artefacts()]
        except Exception as e:
            trace_exception(e)
            raise HTTPException(status_code=500, detail=f"Failed to ingest linked bundle: {e}")
        finally:
            temp_path.unlink(missing_ok=True)

    @router.put("/{discussion_id}/artefacts/{artefact_title:path}/visibility", response_model=ArtefactInfo)
    async def update_artefact_visibility(
        discussion_id: str,
        artefact_title: str,
        visibility: str = Query(..., description="FULL, METADATA, TREE_UNLOCKABLE, LOCKED, HIDDEN"),
        version: Optional[int] = Query(None),
        current_user: UserAuthDetails = Depends(get_current_active_user),
        db: Session = Depends(get_db)
    ):
        """Updates the active visibility tier in the context state machine."""
        discussion, _, _, _ = await get_discussion_and_owner_for_request(discussion_id, current_user, db, 'interact')
        decoded_title = unquote(artefact_title)

        try:
            # Resolves string visibility keys directly to the ArtefactVisibility enum
            from lollms_client.lollms_artefact import ArtefactVisibility
            level = visibility.strip().upper()
            if level == 'LOCKED':
                level = 'TREE_LOCKED'
            target_visibility = getattr(ArtefactVisibility, level)

            discussion.artefacts.set_visibility(decoded_title, target_visibility, version=version)
            _force_persist_artefact_metadata(discussion)

            updated_record = discussion.get_artefact(title=decoded_title, version=version)
            return _map_artefact_for_ui(updated_record, discussion_id)
        except AttributeError:
            raise HTTPException(status_code=400, detail=f"Invalid visibility level: {visibility}")
        except ValueError as e:
            raise HTTPException(status_code=404, detail=str(e))

    @router.post("/{discussion_id}/artefacts/wikipedia/import", response_model=ArtefactAndDataZoneUpdateResponse)
    async def import_wikipedia_selected(
        discussion_id: str,
        request: WikipediaImportSelectedRequest,
        current_user: UserAuthDetails = Depends(get_current_active_user),
        db: Session = Depends(get_db)
    ):
        discussion, _, _, _ = await get_discussion_and_owner_for_request(discussion_id, current_user, db, 'interact')

        try:
            for item in request.items:
                discussion.import_wikipedia(item.title, item.url, request.auto_load)

            discussion.commit()
            artefacts = [
                _map_artefact_for_ui(art, discussion_id)
                for art in discussion.list_artefacts()
            ]
            all_images_info = discussion.get_discussion_images()

            return {
                "artefacts": artefacts,
                "discussion_images": [img['data'] for img in all_images_info],
                "active_discussion_images": [img['active'] for img in all_images_info]
            }
        except Exception as e:
            trace_exception(e)
            raise HTTPException(status_code=500, detail=f"Wikipedia import failed: {e}")

    @router.post("/{discussion_id}/artefacts/arxiv/search", response_model=List[Dict[str, Any]])
    async def search_arxiv(
        discussion_id: str,
        request: ArxivSearchRequest,
        current_user: UserAuthDetails = Depends(get_current_active_user),
        db: Session = Depends(get_db)
    ):
        discussion, _, _, _ = await get_discussion_and_owner_for_request(discussion_id, current_user, db)
        try:
            results = discussion.search_arxiv(request.query, request.author, request.year, request.max_results)
            return results
        except Exception as e:
            trace_exception(e)
            raise HTTPException(status_code=500, detail=f"Arxiv search failed: {e}")

    @router.post("/{discussion_id}/artefacts/arxiv/import", response_model=ArtefactAndDataZoneUpdateResponse)
    async def import_arxiv_selected(
        discussion_id: str,
        request: ArxivImportSelectedRequest,
        current_user: UserAuthDetails = Depends(get_current_active_user),
        db: Session = Depends(get_db)
    ):
        discussion, _, _, _ = await get_discussion_and_owner_for_request(discussion_id, current_user, db, 'interact')

        try:
            for item in request.items:
                discussion.import_arxiv(item.id, item.mode, request.auto_load)

            discussion.commit()
            artefacts = [
                _map_artefact_for_ui(art, discussion_id)
                for art in discussion.list_artefacts()
            ]
            all_images_info = discussion.get_discussion_images()

            return {
                "artefacts": artefacts,
                "discussion_images": [img['data'] for img in all_images_info],
                "active_discussion_images": [img['active'] for img in all_images_info]
            }
        except Exception as e:
            trace_exception(e)
            raise HTTPException(status_code=500, detail=f"Arxiv import failed: {e}")

    @router.post("/{discussion_id}/artefacts/github/search", response_model=List[Dict[str, str]])
    async def search_github(
        discussion_id: str,
        request: GithubSearchRequest,
        current_user: UserAuthDetails = Depends(get_current_active_user),
        db: Session = Depends(get_db)
    ):
        discussion, _, _, _ = await get_discussion_and_owner_for_request(discussion_id, current_user, db)
        try:
            results = discussion.search_github(request.query)
            return results
        except Exception as e:
            trace_exception(e)
            raise HTTPException(status_code=500, detail=f"GitHub search failed: {e}")

    @router.post("/{discussion_id}/artefacts/github", response_model=ArtefactAndDataZoneUpdateResponse)
    async def import_github(
        discussion_id: str,
        request: GithubImportRequest,
        current_user: UserAuthDetails = Depends(get_current_active_user),
        db: Session = Depends(get_db)
    ):
        discussion, _, _, _ = await get_discussion_and_owner_for_request(discussion_id, current_user, db, 'interact')
        try:
            from urllib.parse import urlparse
            from backend.routers.files import _validate_url

            url = request.url.strip()
            parsed_url = urlparse(url)
            hostname = parsed_url.hostname

            if not hostname:
                raise HTTPException(status_code=400, detail="Invalid URL format.")

            if hostname == "github.com":
                _validate_url(url)
            elif hostname == "raw.githubusercontent.com":
                _validate_url(url)
            else:
                raise HTTPException(status_code=400, detail="Not a valid GitHub URL.")

            clean_title = _clean_url_to_title(url)
            try:
                art = discussion.import_github(request.url, auto_load=request.auto_load, title=clean_title)
            except TypeError:
                art = discussion.import_github(request.url, auto_load=request.auto_load)

            if not art:
                raise HTTPException(status_code=400, detail="Failed to import GitHub content.")

            discussion.commit()
            artefacts = [
                _map_artefact_for_ui(a, discussion_id)
                for a in discussion.list_artefacts()
            ]
            all_images_info = discussion.get_discussion_images()

            return {
                "artefacts": artefacts,
                "discussion_images": [img['data'] for img in all_images_info],
                "active_discussion_images": [img['active'] for img in all_images_info]
            }
        except HTTPException:
            raise
        except Exception as e:
            trace_exception(e)
            raise HTTPException(status_code=500, detail=f"GitHub import failed: {e}")

    @router.post("/{discussion_id}/artefacts/stackoverflow/search", response_model=List[Dict[str, str]])
    async def search_stackoverflow(
        discussion_id: str,
        request: StackOverflowSearchRequest,
        current_user: UserAuthDetails = Depends(get_current_active_user),
        db: Session = Depends(get_db)
    ):
        discussion, _, _, _ = await get_discussion_and_owner_for_request(discussion_id, current_user, db)
        try:
            results = discussion.search_stackoverflow(request.query)
            return results
        except Exception as e:
            trace_exception(e)
            raise HTTPException(status_code=500, detail=f"StackOverflow search failed: {e}")

    @router.post("/{discussion_id}/artefacts/stackoverflow", response_model=ArtefactAndDataZoneUpdateResponse)
    async def import_stackoverflow(
        discussion_id: str,
        request: StackOverflowImportRequest,
        current_user: UserAuthDetails = Depends(get_current_active_user),
        db: Session = Depends(get_db)
    ):
        discussion, _, _, _ = await get_discussion_and_owner_for_request(discussion_id, current_user, db, 'interact')
        try:
            from backend.security import validate_url
            url = request.url.strip()
            try:
                validate_url(url)
            except ValueError as ve:
                raise HTTPException(status_code=400, detail=f"Invalid or forbidden URL: {ve}")

            art = discussion.import_stackoverflow(url, request.auto_load)
            if not art:
                raise HTTPException(status_code=400, detail="Failed to import StackOverflow content.")

            discussion.commit()
            artefacts = [
                _map_artefact_for_ui(a, discussion_id)
                for a in discussion.list_artefacts()
            ]
            all_images_info = discussion.get_discussion_images()

            return {
                "artefacts": artefacts,
                "discussion_images": [img['data'] for img in all_images_info],
                "active_discussion_images": [img['active'] for img in all_images_info]
            }
        except Exception as e:
            trace_exception(e)
            raise HTTPException(status_code=500, detail=f"StackOverflow import failed: {e}")

    @router.post("/{discussion_id}/artefacts/youtube", response_model=ArtefactAndDataZoneUpdateResponse)
    async def import_youtube_transcript(
        discussion_id: str,
        request: YoutubeTranscriptImportRequest,
        current_user: UserAuthDetails = Depends(get_current_active_user),
        db: Session = Depends(get_db)
    ):
        discussion, _, _, _ = await get_discussion_and_owner_for_request(discussion_id, current_user, db, 'interact')
        try:
            art = discussion.import_youtube_transcript(request.video_url, request.language, request.auto_load)
            if not art:
                raise HTTPException(status_code=400, detail="Failed to import YouTube video transcript.")

            discussion.commit()
            artefacts = [
                _map_artefact_for_ui(a, discussion_id)
                for a in discussion.list_artefacts()
            ]
            all_images_info = discussion.get_discussion_images()

            return {
                "artefacts": artefacts,
                "discussion_images": [img['data'] for img in all_images_info],
                "active_discussion_images": [img['active'] for img in all_images_info]
            }
        except Exception as e:
            trace_exception(e)
            raise HTTPException(status_code=500, detail=f"Failed to process YouTube transcript: {str(e)}")

    @router.post("/{discussion_id}/artefacts/manual", response_model=ArtefactAndDataZoneUpdateResponse, status_code=status.HTTP_201_CREATED)
    async def create_manual_artefact(
        discussion_id: str,
        payload: ArtefactCreateManual,
        artefact_type: str = Query(None),
        auto_load: bool = Query(True),
        current_user: UserAuthDetails = Depends(get_current_active_user),
        db: Session = Depends(get_db)
    ):
        discussion, _, _, _ = await get_discussion_and_owner_for_request(discussion_id, current_user, db, 'interact')
        
        try:
            raw_type = (artefact_type or "").lower()
            if "note" in raw_type: final_type = "note"
            elif "skill" in raw_type: final_type = "skill"
            else:
                ext = payload.title.split('.')[-1].lower() if '.' in payload.title else ""
                final_type = "code" if ext in ['py', 'js', 'ts', 'html', 'css', 'sql', 'cpp', 'c', 'sh'] else "document"

            discussion.add_artefact(
                payload.title, 
                payload.content, 
                images=payload.images_b64, 
                author=current_user.username,
                active=False,
                artefact_type=final_type
            )
            
            if auto_load:
                if final_type == "data":
                    discussion.artefacts.set_visibility(payload.title, ArtefactVisibility.TREE_UNLOCKABLE)
                else:
                    discussion.artefacts.set_visibility(payload.title, ArtefactVisibility.FULL)
            else:
                discussion.artefacts.set_visibility(payload.title, ArtefactVisibility.TREE_UNLOCKABLE)
                
            _force_persist_artefact_metadata(discussion)
            artefacts = [
                _map_artefact_for_ui(art, discussion_id)
                for art in discussion.list_artefacts()
            ]
            all_images_info = discussion.get_discussion_images()

            return {
                "artefacts": artefacts,
                "discussion_images": [img['data'] for img in all_images_info],
                "active_discussion_images": [img['active'] for img in all_images_info]
            }
        except Exception as e:
            trace_exception(e)
            raise HTTPException(status_code=500, detail=f"Failed to create manual artefact: {e}")

    @router.post("/{discussion_id}/artefacts/{artefact_title:path}/save", response_model=ArtefactInfo)
    async def save_artefact_content(
        discussion_id: str,
        artefact_title: str,
        payload: ArtefactUpdate,
        version: Optional[int] = Query(None, description="Target version; defaults to the newest."),
        current_user: UserAuthDetails = Depends(get_current_active_user),
        db: Session = Depends(get_db),
    ):
        """
        Persistent save/commit of an artefact's body.

        This is a thin wrapper around ``update_manual_artefact`` so callers that
        post to ``.../save`` (with a trailing version query param) do not need
        to be rewritten. Body, payload shape, ownership check, and the
        versioning semantics are all inherited from the canonical PUT handler:
        ``payload.update_in_place`` controls whether a new version is created,
        and ``version`` (query, injected here) is forwarded to the payload so
        callers that pass ``?version=N`` get the behaviour they expect.
        """
        # The PUT handler reads ``payload.version`` when deciding to commit in
        # place. If the caller passed a version via the query string, prefer it.
        if version is not None and payload.version is None:
            try:
                payload.version = int(version)
            except (TypeError, ValueError):
                pass
        return await update_manual_artefact(
            discussion_id=discussion_id,
            artefact_title=artefact_title,
            payload=payload,
            current_user=current_user,
            db=db,
        )

    @router.put("/{discussion_id}/artefacts/{artefact_title}", response_model=ArtefactInfo)
    async def update_manual_artefact(
        discussion_id: str,
        artefact_title: str,
        payload: ArtefactUpdate,
        current_user: UserAuthDetails = Depends(get_current_active_user),
        db: Session = Depends(get_db)
    ):
        # Title normalization: callers occasionally send a double-encoded title
        # (e.g. "VALUES%252Emd" instead of "VALUES.md"). Peel percent-encoding
        # layers until stable, so both PUT (this handler) and POST .../save agree
        # with the GET handler which already unquotes.
        decoded_title = unquote(unquote(artefact_title))

        if discussion_id == "saved":
            owner_id = current_user.id
            owner_exists = db.query(SavedArtefact).filter(
                SavedArtefact.owner_user_id == current_user.id,
                SavedArtefact.title == decoded_title
            ).first() is not None
            
            if not owner_exists:
                shared_link = db.query(SharedArtefactLink).filter(
                    SharedArtefactLink.shared_with_user_id == current_user.id,
                    SharedArtefactLink.artefact_title == decoded_title
                ).first()
                if shared_link:
                    if shared_link.permission_level != "interact":
                        raise HTTPException(status_code=403, detail="You only have view permission for this shared artefact.")
                    owner_id = shared_link.owner_user_id
                else:
                    raise HTTPException(status_code=404, detail="Saved artefact not found in library.")

            existing_versions = db.query(SavedArtefact).filter(
                SavedArtefact.owner_user_id == owner_id,
                SavedArtefact.title == decoded_title
            ).all()

            if not existing_versions:
                raise HTTPException(status_code=404, detail="Saved artefact not found in library.")

            if payload.update_in_place:
                version_to_update = payload.version if payload.version is not None else max(v.version for v in existing_versions)
                saved_art = db.query(SavedArtefact).filter(
                    SavedArtefact.owner_user_id == owner_id,
                    SavedArtefact.title == decoded_title,
                    SavedArtefact.version == version_to_update
                ).first()
                if not saved_art:
                    raise HTTPException(status_code=404, detail=f"Version {version_to_update} not found.")

                saved_art.content = payload.new_content
                if payload.artefact_type:
                    saved_art.artefact_type = payload.artefact_type
                db.commit()
                db.refresh(saved_art)
                return _map_saved_artefact_for_ui(saved_art, current_user.id)
            else:
                max_version = max(v.version for v in existing_versions)
                new_version = max_version + 1

                new_save = SavedArtefact(
                    title=decoded_title,
                    content=payload.new_content,
                    artefact_type=payload.artefact_type or existing_versions[0].artefact_type,
                    owner_user_id=owner_id,
                    version=new_version
                )
                db.add(new_save)
                db.commit()
                db.refresh(new_save)
                return _map_saved_artefact_for_ui(new_save, current_user.id)

        discussion, _, _, _ = await get_discussion_and_owner_for_request(discussion_id, current_user, db, 'interact')

        try:
            artefact_info = discussion.artefacts.update(
                title=decoded_title,
                new_content=payload.new_content, 
                new_type=payload.artefact_type,
                new_images=payload.kept_images_b64 + payload.new_images_b64,
                bump_version=not payload.update_in_place,
                active=True
            )
            discussion.commit()

            if isinstance(artefact_info.get('created_at'), datetime):
                artefact_info['created_at'] = artefact_info['created_at'].isoformat()
            if isinstance(artefact_info.get('updated_at'), datetime):
                artefact_info['updated_at'] = artefact_info['updated_at'].isoformat()
            
            return _map_artefact_for_ui(artefact_info, discussion_id)

        except ValueError as e:
            raise HTTPException(status_code=404, detail=str(e))
        except Exception as e:
            trace_exception(e)
            raise HTTPException(status_code=500, detail=f"An unexpected error occurred while updating the artefact: {e}")

    @router.post("/{discussion_id}/artefacts/load-all-to-context", response_model=ArtefactAndDataZoneUpdateResponse)
    async def load_all_artefacts_to_data_zone(
        discussion_id: str,
        current_user: UserAuthDetails = Depends(get_current_active_user),
        db: Session = Depends(get_db)
    ):
        discussion, _, _, _ = await get_discussion_and_owner_for_request(discussion_id, current_user, db, 'interact')
        try:
            all_artefacts_infos = discussion.list_artefacts()
            for art_info in all_artefacts_infos:
                discussion.artefacts.set_visibility(art_info['title'], ArtefactVisibility.FULL, version=art_info['version'])

            _force_persist_artefact_metadata(discussion)
            artefacts = [
                _map_artefact_for_ui(art, discussion_id) 
                for art in discussion.list_artefacts()
            ]

            all_images_info = discussion.get_discussion_images()
            return {
                "artefacts": artefacts,
                "discussion_images": [img['data'] for img in all_images_info],
                "active_discussion_images": [img['active'] for img in all_images_info]
            }
        except ValueError as e:
            raise HTTPException(status_code=404, detail=str(e))
        except Exception as e:
            raise HTTPException(status_code=500, detail=f"Failed to load all artefacts: {e}")

    @router.post("/{discussion_id}/artefacts/load-to-context", response_model=ArtefactAndDataZoneUpdateResponse)
    async def load_artefact_to_data_zone(
        discussion_id: str,
        request: LoadArtefactRequest,
        current_user: UserAuthDetails = Depends(get_current_active_user),
        db: Session = Depends(get_db)
    ):
        discussion, _, _, _ = await get_discussion_and_owner_for_request(discussion_id, current_user, db, 'interact')
        try:
            decoded_title = unquote(request.title)
            try:
                if "%" in decoded_title:
                    decoded_title = unquote(decoded_title)
            except Exception:
                pass

            discussion.artefacts.set_visibility(decoded_title, ArtefactVisibility.FULL, version=request.version)
            _force_persist_artefact_metadata(discussion)
            
            artefacts = [
                _map_artefact_for_ui(art, discussion_id)
                for art in discussion.list_artefacts()
            ]
            all_images_info = discussion.get_discussion_images()

            return {
                "artefacts": artefacts,
                "discussion_images": [img['data'] for img in all_images_info],
                "active_discussion_images": [img['active'] for img in all_images_info]
            }
        except ValueError as e:
            raise HTTPException(status_code=404, detail=str(e))
        except Exception as e:
            trace_exception(e)
            raise HTTPException(status_code=500, detail=f"Failed to load artefact: {e}")

    @router.post("/{discussion_id}/artefacts/unload-from-context", response_model=ArtefactAndDataZoneUpdateResponse)
    async def unload_artefact_from_data_zone(
        discussion_id: str,
        request: UnloadArtefactRequest,
        current_user: UserAuthDetails = Depends(get_current_active_user),
        db: Session = Depends(get_db)
    ):
        discussion, _, _, _ = await get_discussion_and_owner_for_request(discussion_id, current_user, db, 'interact')
        try:
            decoded_title = unquote(request.title)
            try:
                if "%" in decoded_title:
                    decoded_title = unquote(decoded_title)
            except Exception:
                pass

            discussion.artefacts.set_visibility(decoded_title, ArtefactVisibility.TREE_UNLOCKABLE, version=request.version)
            _force_persist_artefact_metadata(discussion)
            
            artefacts = [
                _map_artefact_for_ui(art, discussion_id)
                for art in discussion.list_artefacts()
            ]
            all_images_info = discussion.get_discussion_images()

            return {
                "artefacts": artefacts,
                "discussion_images": [img['data'] for img in all_images_info],
                "active_discussion_images": [img['active'] for img in all_images_info]
            }
        except ValueError as e:
            raise HTTPException(status_code=404, detail=str(e))
        except Exception as e:
            raise HTTPException(status_code=500, detail=f"Failed to unload artefact: {e}")

    @router.post("/{discussion_id}/artefacts/export-context", response_model=ArtefactInfo)
    async def export_context_as_artefact(
        discussion_id: str,
        request: ExportContextRequest,
        current_user: UserAuthDetails = Depends(get_current_active_user),
        db: Session = Depends(get_db)
    ):
        discussion, _, _, _ = await get_discussion_and_owner_for_request(discussion_id, current_user, db, 'interact')
        content = discussion.discussion_data_zone
        if not content or not content.strip():
            raise HTTPException(status_code=400, detail="Data zone is empty.")
        try:
            artefact_info = discussion.update_artefact(
                request.title, 
                content, 
                author=current_user.username,
                active=True,
                artefact_type="document"
            )
            discussion.commit()
            return _map_artefact_for_ui(artefact_info, discussion_id)
        except Exception as e:
            raise HTTPException(status_code=500, detail=f"Failed to create artefact from context: {e}")

    @router.post("/{discussion_id}/workspace/{filename}")
    async def upload_workspace_file(
        discussion_id: str,
        filename: str,
        file: UploadFile = File(...),
        current_user: UserAuthDetails = Depends(get_current_active_user),
        db: Session = Depends(get_db)
    ):
        """
        Write a raw file verbatim into the discussion's workspace under an
        EXACT filename (e.g. ``viz_audio.wav``), overwriting any previous
        copy.

        This is the deterministic companion to ``serve_workspace_file``:
        generated HTML that references a relative sibling asset (like a
        bundled audio file) can rely on the asset existing at a known path,
        regardless of how the artefact manager would otherwise rename or
        version an imported file. Only the basename is honoured (no nested
        directories), and path traversal is rejected.
        """
        from backend.session import get_user_discussion_assets_path

        # Reject any path component: only a plain basename is allowed.
        safe_name = os.path.basename(filename or "")
        if not safe_name or safe_name in (".", "..") or "/" in safe_name or "\\" in safe_name:
            raise HTTPException(status_code=400, detail="Invalid filename.")

        discussion_obj, _, _, _ = await get_discussion_and_owner_for_request(
            discussion_id, current_user, db, 'interact'
        )
        if discussion_obj is None:
            raise HTTPException(status_code=404, detail="Discussion not found.")

        workspace_path = get_user_discussion_assets_path(current_user.username) / discussion_id / "workspace_data"
        workspace_path.mkdir(parents=True, exist_ok=True)

        dest = (workspace_path / safe_name).resolve()
        if not dest.is_relative_to(workspace_path.resolve()):
            raise HTTPException(status_code=400, detail="Access denied.")

        try:
            data = await file.read()
        except Exception as e:
            raise HTTPException(status_code=400, detail=f"Could not read upload: {e}")

        # Enforce the user's disk quota before persisting the file.
        from backend.disk_quota import ensure_user_disk_quota, DiskQuotaExceeded
        try:
            ensure_user_disk_quota(current_user, len(data))
        except DiskQuotaExceeded as exc:
            raise HTTPException(status_code=507, detail=exc.message)

        try:
            with open(dest, "wb") as out:
                out.write(data)
        except Exception as e:
            raise HTTPException(status_code=500, detail=f"Failed to write workspace file: {e}")

        return {
            "filename": safe_name,
            "size": len(data),
            "url": f"/api/discussions/{discussion_id}/workspace/{safe_name}",
        }

    def _inject_base_into_html(html: str, base_href: str) -> str:
        """Inject (or replace) a <base href> so relative sibling asset
        references resolve against the workspace file server."""
        base_tag = f'<base href="{base_href}">'
        # Drop any pre-existing <base> tag to avoid duplicates.
        html = re.sub(r"<base\b[^>]*>", "", html, count=1, flags=re.IGNORECASE)
        if re.search(r"<head[^>]*>", html, re.IGNORECASE):
            return re.sub(r"(<head[^>]*>)", r"\1" + base_tag, html, count=1, flags=re.IGNORECASE)
        if re.search(r"<html[^>]*>", html, re.IGNORECASE):
            return re.sub(r"(<html[^>]*>)", r"\1<head>" + base_tag + "</head>", html, count=1, flags=re.IGNORECASE)
        return base_tag + html

    def _serve_html_file_with_base(candidate: Path, served_root: Path, discussion_id: str, request: Optional[Request] = None):
        """Serve an HTML file with a <base href> pointing at the URL folder that
        maps to the physical file's parent directory (relative to served_root).
        This lets relative references to sibling files (audio/images/css/js)
        resolve regardless of whether the physical layout is flat at the
        workspace root or nested under a workspace_data/ subfolder.

        A short-lived ``access_token`` cookie is minted from the request's
        resolved token so the document's child asset requests — which cannot
        carry an ``Authorization`` header — authenticate on the workspace file
        server."""
        from fastapi.responses import HTMLResponse

        try:
            raw = candidate.read_text(encoding="utf-8", errors="replace")
        except OSError:
            resp = FileResponse(str(candidate), media_type="text/html", filename=candidate.name)
            _set_asset_cookie(resp, request)
            return resp
        try:
            rel_parent = candidate.parent.resolve().relative_to(served_root.resolve())
            rel_parent_str = rel_parent.as_posix()
        except ValueError:
            rel_parent_str = ""
        rel_parent_str = "" if rel_parent_str == "." else rel_parent_str.strip("/") + "/"
        base_href = f"/api/discussions/{discussion_id}/workspace/{rel_parent_str}"
        html = _inject_base_into_html(raw, base_href)
        resp = HTMLResponse(
            content=html,
            headers={
                "Cache-Control": "no-cache, must-revalidate",
                "ETag": f'"{candidate.stat().st_mtime_ns}-{candidate.stat().st_size}"',
            },
        )
        _set_asset_cookie(resp, request)
        return resp

    def _set_asset_cookie(response, request: Optional[Request]):
        """Attach the request's resolved JWT as an httpOnly cookie scoped to the
        discussion API so browser sub-resource requests authenticate."""
        if request is None:
            return
        token = getattr(request.state, "asset_token", None)
        if not token:
            return
        try:
            is_https = (
                request.url.scheme == "https"
                or str(request.headers.get("x-forwarded-proto", "")).lower() == "https"
                or bool(SERVER_CONFIG.get("secure_cookies"))
            )
            response.set_cookie(
                key="access_token",
                value=token,
                max_age=3600,
                path="/api/discussions/",
                httponly=True,
                samesite="lax",
                secure=is_https,
            )
        except Exception:
            pass

    @router.get("/{discussion_id}/workspace/{file_path:path}")
    async def serve_workspace_file(
        discussion_id: str,
        file_path: str,
        request: Request,
        current_user: UserAuthDetails = Depends(_resolve_asset_user),
        db: Session = Depends(get_db)
    ):
        """

        Read-only and jail-checked against the discussion's workspace roots so
        HTML artefacts opened in a real browser tab can resolve relative assets.
        HTML files are served with an injected <base href> so their relative
        sibling references (audio/images/css/js) resolve to workspace files.
        Authenticates via header, ``?token=`` query, or ``access_token`` cookie
        because browser sub-resource requests carry no Authorization header.
        """
        discussion, _, _, _ = await get_discussion_and_owner_for_request(discussion_id, current_user, db)
        decoded = unquote(file_path)
        try:
            if "%" in decoded:
                decoded = unquote(decoded)
        except Exception:
            pass
        if "\x00" in decoded:
            raise HTTPException(status_code=400, detail="Invalid path.")
        # Belt-and-braces segment checks (defense in depth on top of is_relative_to)
        parts = Path(decoded).parts
        if decoded.startswith(("/", "\\")) or re.match(r"^[A-Za-z]:", decoded) or any(p == ".." for p in parts):
            raise HTTPException(status_code=403, detail="Path traversal detected.")
        allowed_roots = []
        if getattr(discussion, "workspace_data_path", None):
            allowed_roots.append(Path(discussion.workspace_data_path).resolve())
        if getattr(discussion, "workspace_path", None):
            root = Path(discussion.workspace_path).resolve()
            if root not in allowed_roots:
                allowed_roots.append(root)
            # Tool-written files may be nested under an extra workspace_data/
            # prefix inside the discussion root; participate as a jailed root.
            nested_root = (root / "workspace_data").resolve()
            if nested_root not in allowed_roots and nested_root.is_dir():
                allowed_roots.append(nested_root)
        for root in allowed_roots:
            candidate = (root / decoded).resolve()
            if candidate.is_file() and candidate.is_relative_to(root):
                if candidate.suffix.lower() in (".html", ".htm"):
                    return _serve_html_file_with_base(candidate, root, discussion_id, request)
                media_type = mimetypes.guess_type(candidate.name)[0] or "application/octet-stream"
                return FileResponse(
                    str(candidate),
                    media_type=media_type,
                    filename=candidate.name,
                    headers={
                        # Prevent stale cached assets (e.g. re-generated images)
                        # from being served by the browser.
                        "Cache-Control": "no-cache, must-revalidate",
                        "ETag": f'"{candidate.stat().st_mtime_ns}-{candidate.stat().st_size}"',
                    },
                )

        # Fallback: resolve by basename anywhere under the jailed workspace roots.
        # Generated images may live under a different subfolder than the artefact's
        # parent path, may differ in case on case-sensitive filesystems, and may
        # have a swapped image extension (e.g. .png vs .webp produced by generators).
        target_name = Path(decoded).name
        MIME_OVERRIDES = {
            ".webp": "image/webp",
            ".avif": "image/avif",
            ".heic": "image/heic",
        }
        # Budgeted scan: unbounded rglob over a large workspace can starve the
        # ASGI event loop; cap both entries visited and wall-clock time.
        MAX_SCAN_ENTRIES = 50_000
        MAX_SCAN_SECONDS = 2.0
        if target_name:
            target_stem = Path(target_name).stem.lower()
            deadline = time.monotonic() + MAX_SCAN_SECONDS
            for root in allowed_roots:
                found_candidate = None
                visited = 0
                try:
                    for candidate in root.rglob("*"):
                        visited += 1
                        if visited > MAX_SCAN_ENTRIES or time.monotonic() > deadline:
                            print(f"WARNING: Workspace file fallback scan budget exhausted for '{decoded}' after {visited} entries.")
                            break
                        try:
                            if not candidate.is_file():
                                continue
                            if candidate.name.lower() == target_name.lower():
                                resolved = candidate.resolve()
                            elif (
                                candidate.suffix.lower() in IMAGE_EXTENSIONS
                                and candidate.stem.lower() == target_stem
                            ):
                                resolved = candidate.resolve()
                            else:
                                continue
                        except OSError:
                            continue
                        if resolved.is_file() and resolved.is_relative_to(root):
                            found_candidate = resolved
                            break
                except OSError:
                    continue
                if found_candidate:
                    print(f"INFO: Workspace file '{decoded}' resolved via fallback to '{found_candidate}'.")
                    if found_candidate.suffix.lower() in (".html", ".htm"):
                        return _serve_html_file_with_base(found_candidate, root, discussion_id, request)
                    media_type = (
                        mimetypes.guess_type(found_candidate.name)[0]
                        or MIME_OVERRIDES.get(found_candidate.suffix.lower(), "application/octet-stream")
                    )
                    return FileResponse(
                        str(found_candidate),
                        media_type=media_type,
                        filename=found_candidate.name,
                        headers={"Cache-Control": "no-cache, must-revalidate"},
                    )

        print(
            f"WARNING: Workspace file 404: requested='{decoded}' basename='{target_name}' "
            f"discussion='{discussion_id}' roots={[str(r) for r in allowed_roots]}"
        )
        raise HTTPException(
            status_code=404,
            detail=(
                f"Workspace file not found: '{decoded}' (searched for '{target_name}'). "
                f"Checked roots: {[str(r) for r in allowed_roots]}. "
                "Possible causes: (1) File generation is still in progress, "
                "(2) Filename case mismatch (check exact casing), "
                "(3) File is in a different discussion/workspace, or "
                "(4) The HTML references a subdirectory that doesn't exist. "
                "Verify the file exists in the discussion's data_workspace folder, "
                "then retry once generation has completed."
            )
        )

    @router.get("/{discussion_id}/artefacts/{artefact_title:path}/serve_html")
    async def serve_artefact_html(
        discussion_id: str,
        artefact_title: str,
        request: Request,
        version: Optional[int] = Query(None),
        current_user: UserAuthDetails = Depends(_resolve_asset_user),
        db: Session = Depends(get_db)
    ):
        """Serves an HTML artefact as a real web page with a <base> tag pointing
        at the workspace file server, so relative src/href references resolve.
        Authenticates via header, ``?token=`` query, or ``access_token`` cookie,
        and mints the cookie so child asset requests authenticate too."""
        from fastapi.responses import HTMLResponse

        discussion, _, _, _ = await get_discussion_and_owner_for_request(discussion_id, current_user, db)
        decoded_title = unquote(artefact_title)
        try:
            if "%" in decoded_title:
                decoded_title = unquote(decoded_title)
        except Exception:
            pass

        artefact = discussion.get_artefact(title=decoded_title, version=version)
        if not artefact:
            # Case-insensitive fallback identical to the download endpoint scan
            try:
                for art in discussion.list_artefacts():
                    if art.get("title", "").lower() == decoded_title.lower():
                        artefact = discussion.get_artefact(title=art["title"], version=version)
                        decoded_title = art["title"]
                        break
            except Exception:
                pass
        if not artefact:
            raise HTTPException(status_code=404, detail=f"Artefact '{decoded_title}' not found")

        content = artefact.get("content", "")
        # The artefact lookup above already succeeded; only the <base> href
        # computation needs a sane path. Defensively fold residual literal
        # percent-escapes in stored titles (e.g. "games%2Fknight.html") into
        # real characters so Path(...).parent computes a correct folder.
        clean_title = decoded_title
        if "%" in clean_title:
            try:
                further = unquote(clean_title)
                clean_title = further if "%" not in further else re.sub(r"%[0-9A-Fa-f]{2}", "_", further)
            except Exception:
                clean_title = re.sub(r"%[0-9A-Fa-f]{2}", "_", clean_title)
        parent = str(Path(clean_title).parent).replace("\\", "/")
        parent = "" if parent == "." else parent.strip("/") + "/"
        base_href = f"/api/discussions/{discussion_id}/workspace/{parent}"
        base_tag = f'<base href="{base_href}">'
        if re.search(r"<head[^>]*>", content, re.IGNORECASE):
            html = re.sub(r"(<head[^>]*>)", r"\1" + base_tag, content, count=1, flags=re.IGNORECASE)
        elif re.search(r"<html[^>]*>", content, re.IGNORECASE):
            html = re.sub(r"(<html[^>]*>)", r"\1<head>" + base_tag + "</head>", content, count=1, flags=re.IGNORECASE)
        else:
            html = base_tag + content
        resp = HTMLResponse(
            content=html,
            headers={"Cache-Control": "no-cache, must-revalidate"},
        )
        _set_asset_cookie(resp, request)
        return resp

    # ─── Data Grid / SQL Sandbox endpoints ────────────────────────────────
    # Resolves an artefact's raw text content, honouring the same permission
    # semantics as get_discussion_artefact_content (saved library + owner check).
    async def _resolve_artefact_payload(artefact_title: str, version: Optional[int], discussion_id: str, current_user, db):
        decoded_title = unquote(artefact_title)
        try:
            if "%" in decoded_title:
                decoded_title = unquote(decoded_title)
        except Exception:
            pass
        if discussion_id == "saved":
            owner_id = current_user.id
            owner_exists = db.query(SavedArtefact).filter(
                SavedArtefact.owner_user_id == current_user.id,
                SavedArtefact.title == decoded_title
            ).first() is not None
            if not owner_exists:
                shared_link = db.query(SharedArtefactLink).filter(
                    SharedArtefactLink.shared_with_user_id == current_user.id,
                    SharedArtefactLink.artefact_title == decoded_title
                ).first()
                if not shared_link:
                    raise HTTPException(status_code=404, detail=f"Saved artefact '{decoded_title}' not found.")
                owner_id = shared_link.owner_user_id
            q = db.query(SavedArtefact).filter(
                SavedArtefact.owner_user_id == owner_id,
                SavedArtefact.title == decoded_title
            )
            rec = q.filter(SavedArtefact.version == version).first() if version is not None else q.order_by(SavedArtefact.version.desc()).first()
            if not rec:
                raise HTTPException(status_code=404, detail=f"Saved artefact '{decoded_title}' not found.")
            return decoded_title, rec.content, None

        discussion, _, _, _ = await get_discussion_and_owner_for_request(discussion_id, current_user, db)
        artefact = None
        try:
            for art in discussion.list_artefacts():
                if art.get('title') == decoded_title:
                    art_version = art.get('version')
                    if version is None:
                        if artefact is None or (art_version is not None and int(art_version) > int(artefact.get('version', 1))):
                            artefact = art
                    elif art_version is not None and int(art_version) == int(version):
                        artefact = art
                        break
        except Exception:
            pass
        if not artefact:
            artefact = discussion.get_artefact(title=decoded_title, version=version)
        if not artefact:
            raise HTTPException(status_code=404, detail=f"Artefact '{decoded_title}' not found.")
        # Binary file: physical bytes needed (Excel). Try disk first.
        raw_bytes = None
        ext = Path(decoded_title).suffix.lower()
        if ext in EXCEL_EXTENSIONS:
            for attr in ("workspace_data_path", "workspace_path"):
                root = getattr(discussion, attr, None)
                if not root:
                    continue
                try:
                    root_p = Path(root).resolve()
                    cand = (root_p / decoded_title).resolve()
                    if cand.is_file() and cand.is_relative_to(root_p):
                        raw_bytes = cand.read_bytes()
                        break
                except Exception:
                    continue
        return decoded_title, artefact.get('content', ''), raw_bytes

    @router.get("/{discussion_id}/artefacts/{artefact_title:path}/grid-data")
    async def get_artefact_grid_data(
        discussion_id: str,
        artefact_title: str,
        version: Optional[int] = Query(None),
        current_user: UserAuthDetails = Depends(get_current_active_user),
        db: Session = Depends(get_db)
    ):
        """Returns structured grid data for a data artefact (CSV/TSV/XLSX/JSON)."""
        decoded_title, text, raw_bytes = await _resolve_artefact_payload(artefact_title, version, discussion_id, current_user, db)
        ext = Path(decoded_title).suffix.lower()
        try:
            if ext in CSV_LIKE_EXTENSIONS:
                delimiter = "\t" if ext == ".tsv" else ","
                columns, rows = _parse_csv_like_to_table(text or "", delimiter)
                return {"type": "csv", "columns": columns, "rows": rows}
            if ext in EXCEL_EXTENSIONS:
                if not raw_bytes:
                    raise HTTPException(status_code=400, detail="Excel file bytes unavailable on disk.")
                sheets = _parse_excel_to_sheets(raw_bytes)
                return {"type": "sheet", "sheets": sheets}
            if ext == ".json":
                columns, rows = _parse_json_like_to_table(text or "")
                return {"type": "csv", "columns": columns, "rows": rows}
            # Unknown: treat as CSV best-effort so a mislabelled file still renders.
            columns, rows = _parse_csv_like_to_table(text or "", ",")
            return {"type": "csv", "columns": columns, "rows": rows}
        except HTTPException:
            raise
        except Exception as e:
            trace_exception(e)
            raise HTTPException(status_code=400, detail=f"Failed to parse '{decoded_title}' as tabular data: {e}")

    class ArtefactRawQueryRequest(BaseModel):
        sql_query: str

    @router.post("/{discussion_id}/artefacts/{artefact_title:path}/raw-query")
    async def run_artefact_raw_query(
        discussion_id: str,
        artefact_title: str,
        payload: ArtefactRawQueryRequest,
        version: Optional[int] = Query(None),
        current_user: UserAuthDetails = Depends(get_current_active_user),
        db: Session = Depends(get_db)
    ):
        """Executes a read-only SQL query against the artefact loaded as table `data`."""
        decoded_title, text, raw_bytes = await _resolve_artefact_payload(artefact_title, version, discussion_id, current_user, db)
        sql = (payload.sql_query or "").strip()
        if not sql:
            return {"success": False, "error": "Empty SQL query."}
        first = sql.split(None, 1)[0].upper() if sql else ""
        if first not in ("SELECT", "WITH"):
            return {"success": False, "error": "Only SELECT (or WITH ... SELECT) statements are permitted in the sandbox."}
        ext = Path(decoded_title).suffix.lower()
        try:
            if ext in CSV_LIKE_EXTENSIONS:
                delimiter = "\t" if ext == ".tsv" else ","
                columns, rows = _parse_csv_like_to_table(text or "", delimiter)
            elif ext in EXCEL_EXTENSIONS:
                if not raw_bytes:
                    return {"success": False, "error": "Excel file bytes unavailable on disk."}
                sheets = _parse_excel_to_sheets(raw_bytes)
                first_sheet = next(iter(sheets.values()), {"columns": [], "rows": []})
                columns, rows = first_sheet.get("columns", []), first_sheet.get("rows", [])
            elif ext == ".json":
                columns, rows = _parse_json_like_to_table(text or "")
            else:
                columns, rows = _parse_csv_like_to_table(text or "", ",")

            if not columns:
                return {"success": False, "error": "Artefact has no tabular columns to query."}

            conn, sanitized, mapping = _build_sqlite_from_table(columns, rows)
            try:
                cur = conn.execute(sql)
                desc = cur.description or []
                out_cols = [d[0] for d in desc]
                fetched = cur.fetchmany(MAX_GRID_ROWS)
                # Map sanitized back to original when possible.
                display_cols = [mapping.get(c, c) for c in out_cols]
                out_rows = [{display_cols[i]: ("" if v is None else str(v)) for i, v in enumerate(row)} for row in fetched]
            finally:
                conn.close()
            return {"success": True, "columns": display_cols, "rows": out_rows, "sql_query": sql}
        except HTTPException:
            raise
        except Exception as e:
            trace_exception(e)
            return {"success": False, "error": f"SQL error: {e}"}

    class ArtefactAiQueryRequest(BaseModel):
        question: str

    @router.post("/{discussion_id}/artefacts/{artefact_title:path}/ai-query")
    async def run_artefact_ai_query(
        discussion_id: str,
        artefact_title: str,
        payload: ArtefactAiQueryRequest,
        version: Optional[int] = Query(None),
        current_user: UserAuthDetails = Depends(get_current_active_user),
        db: Session = Depends(get_db)
    ):
        """Best-effort NL→SQL. Falls back to a clean error if no LLM is available."""
        question = (payload.question or "").strip()
        if not question:
            return {"success": False, "error": "Empty question."}
        decoded_title, text, raw_bytes = await _resolve_artefact_payload(artefact_title, version, discussion_id, current_user, db)
        ext = Path(decoded_title).suffix.lower()
        try:
            if ext in CSV_LIKE_EXTENSIONS:
                delimiter = "\t" if ext == ".tsv" else ","
                columns, rows = _parse_csv_like_to_table(text or "", delimiter)
            elif ext in EXCEL_EXTENSIONS:
                if not raw_bytes:
                    return {"success": False, "error": "Excel file bytes unavailable on disk."}
                sheets = _parse_excel_to_sheets(raw_bytes)
                first_sheet = next(iter(sheets.values()), {"columns": [], "rows": []})
                columns, rows = first_sheet.get("columns", []), first_sheet.get("rows", [])
            elif ext == ".json":
                columns, rows = _parse_json_like_to_table(text or "")
            else:
                columns, rows = _parse_csv_like_to_table(text or "", ",")

            if not columns:
                return {"success": False, "error": "Artefact has no tabular columns to query."}

            # Attempt LLM-based NL→SQL
            try:
                lc = get_user_lollms_client(current_user.username)
                if lc is None:
                    raise RuntimeError("No LLM client available")
                schema_preview = ", ".join(f'"{c}"' for c in columns)
                sample_rows = rows[:3]
                prompt = (
                    f"You are a SQLite expert. Return ONLY a single read-only SQL SELECT statement.\n"
                    f"Table name: data\nColumns: {schema_preview}\n"
                    f"Sample rows (JSON): {sample_rows}\n"
                    f"Question: {question}\n"
                    f"SQL:"
                )
                generated = lc.generate_text(prompt, temperature=0.0) if hasattr(lc, "generate_text") else None
                if not generated:
                    raise RuntimeError("LLM returned no text")
                # Extract the first SELECT/WITH statement
                import re as _re
                m = _re.search(r"(?is)(SELECT|WITH)\b.*", generated)
                sql = (m.group(0) if m else generated).strip()
                sql = sql.split(";")[0].strip()
                first = sql.split(None, 1)[0].upper() if sql else ""
                if first not in ("SELECT", "WITH"):
                    return {"success": False, "error": "Model did not produce a SELECT statement.", "explanation": generated}

                conn, sanitized, mapping = _build_sqlite_from_table(columns, rows)
                try:
                    cur = conn.execute(sql)
                    desc = cur.description or []
                    out_cols = [d[0] for d in desc]
                    fetched = cur.fetchmany(MAX_GRID_ROWS)
                    display_cols = [mapping.get(c, c) for c in out_cols]
                    out_rows = [{display_cols[i]: ("" if v is None else str(v)) for i, v in enumerate(row)} for row in fetched]
                finally:
                    conn.close()
                return {
                    "success": True,
                    "columns": display_cols,
                    "rows": out_rows,
                    "sql_query": sql,
                    "explanation": f"Interpreted as: {sql}"
                }
            except Exception as inner:
                return {
                    "success": False,
                    "error": "AI assistant unavailable — use the Raw SQL Sandbox.",
                    "explanation": str(inner)
                }
        except HTTPException:
            raise
        except Exception as e:
            trace_exception(e)
            return {"success": False, "error": f"AI query failed: {e}"}

    @router.get("/{discussion_id}/artefacts/{artefact_title:path}/content")
    async def get_discussion_artefact_content(
        discussion_id: str,
        artefact_title: str,
        version: Optional[int] = Query(None),
        strategy: str = Query("raw"),
        current_user: UserAuthDetails = Depends(get_current_active_user),
        db: Session = Depends(get_db)
    ):
        decoded_title = unquote(artefact_title)

        try:
            if "%" in decoded_title:
                decoded_title = unquote(decoded_title)
        except Exception:
            pass

        if "%" in decoded_title:
            raise HTTPException(status_code=400, detail="Malformed artefact title: still URL-encoded.")

        if discussion_id == "saved":
            owner_id = current_user.id
            owner_exists = db.query(SavedArtefact).filter(
                SavedArtefact.owner_user_id == current_user.id,
                SavedArtefact.title == decoded_title
            ).first() is not None

            if not owner_exists:
                shared_link = db.query(SharedArtefactLink).filter(
                    SharedArtefactLink.shared_with_user_id == current_user.id,
                    SharedArtefactLink.artefact_title == decoded_title
                ).first()
                if shared_link:
                    owner_id = shared_link.owner_user_id
                else:
                    raise HTTPException(status_code=404, detail=f"Saved artefact '{decoded_title}' not found in library.")

            query = db.query(SavedArtefact).filter(
                SavedArtefact.owner_user_id == owner_id,
                SavedArtefact.title == decoded_title
            )
            if version is not None:
                saved_art = query.filter(SavedArtefact.version == version).first()
            else:
                saved_art = query.order_by(SavedArtefact.version.desc()).first()

            if not saved_art:
                raise HTTPException(status_code=404, detail=f"Saved artefact '{decoded_title}' not found in library.")

            from fastapi.responses import PlainTextResponse
            from urllib.parse import quote
            encoded_title = quote(decoded_title, safe='')
            return PlainTextResponse(
                content=saved_art.content,
                media_type="text/plain; charset=utf-8",
                headers={"X-Artefact-Title": encoded_title, "X-Artefact-Version": str(saved_art.version)}
            )

        discussion, owner_username, _, _ = await get_discussion_and_owner_for_request(discussion_id, current_user, db)

        artefact = None
        try:
            for art in discussion.list_artefacts():
                if art.get('title') == decoded_title:
                    art_version = art.get('version')
                    if version is None:
                        if artefact is None or (art_version is not None and int(art_version) > int(artefact.get('version', 1))):
                            artefact = art
                    elif art_version is not None and int(art_version) == int(version):
                        artefact = art
                        break
        except Exception:
            pass

        if not artefact:
            artefact = discussion.get_artefact(title=decoded_title, version=version)

        if not artefact:
            raise HTTPException(status_code=404, detail=f"Artefact '{decoded_title}' not found")

        from fastapi.responses import PlainTextResponse, JSONResponse
        from urllib.parse import quote
        encoded_title = quote(decoded_title, safe='')

        if _is_audio_filename(decoded_title):
            return JSONResponse(
                content={
                    **BINARY_ASSET_MARKER,
                    "kind": "audio",
                    "mime": _audio_media_type(decoded_title),
                    "download_url": f"/api/discussions/{discussion_id}/artefacts/{encoded_title}/download",
                },
                headers={"X-Artefact-Title": encoded_title, "X-Artefact-Version": str(artefact.get('version', 1))}
            )

        if _is_image_filename(decoded_title):
            return JSONResponse(
                content={
                    **BINARY_ASSET_MARKER,
                    "kind": "image",
                    "mime": _image_media_type(decoded_title),
                    "download_url": f"/api/discussions/{discussion_id}/artefacts/{encoded_title}/download",
                },
                headers={"X-Artefact-Title": encoded_title, "X-Artefact-Version": str(artefact.get('version', 1))}
            )

        if _is_office_filename(decoded_title):
            return JSONResponse(
                content={
                    **BINARY_ASSET_MARKER,
                    "kind": "office",
                    "mime": _office_media_type(decoded_title),
                    "download_url": f"/api/discussions/{discussion_id}/artefacts/{encoded_title}/download",
                },
                headers={"X-Artefact-Title": encoded_title, "X-Artefact-Version": str(artefact.get('version', 1))}
            )

        content = artefact.get('content', '')

        return PlainTextResponse(
            content=content,
            media_type="text/plain; charset=utf-8",
            headers={"X-Artefact-Title": encoded_title, "X-Artefact-Version": str(artefact.get('version', 1))}
        )

    @router.get("/{discussion_id}/artefacts/{artefact_title:path}/download")
    async def download_artefact_file(
        discussion_id: str,
        artefact_title: str,
        version: Optional[int] = Query(None),
        current_user: UserAuthDetails = Depends(get_current_active_user),
        db: Session = Depends(get_db)
    ):
        """
        Downloads the raw physical binary or text file for an artefact.
        For as-is files (.pptx, .docx, .pdf, .xlsx, .zip, etc.), serves the exact physical bytes from workspace_data.
        """
        decoded_title = unquote(artefact_title)
        try:
            if "%" in decoded_title:
                decoded_title = unquote(decoded_title)
        except Exception:
            pass

        discussion, owner_username, _, _ = await get_discussion_and_owner_for_request(discussion_id, current_user, db)

        # 1. Search for physical file on disk in workspace_data_path and the discussion root
        ws_data_dir = None
        if hasattr(discussion, "workspace_data_path") and discussion.workspace_data_path:
            ws_data_dir = Path(discussion.workspace_data_path).resolve()

        ws_root_dir = None
        if hasattr(discussion, "workspace_path") and discussion.workspace_path:
            ws_root_dir = Path(discussion.workspace_path).resolve()
            if ws_data_dir and ws_root_dir == ws_data_dir:
                ws_root_dir = None

        candidate_paths = []
        for search_dir in (ws_data_dir, ws_root_dir):
            if search_dir and search_dir.exists():
                candidate_paths.append((search_dir / decoded_title).resolve())
                for f in search_dir.iterdir():
                    if f.is_file() and (f.name == decoded_title or f.stem == decoded_title or f.name.lower() == decoded_title.lower()):
                        candidate_paths.append(f.resolve())

        # Check versioned physical file in versions/
        if hasattr(discussion, "versions_path") and discussion.versions_path:
            v_dir = Path(discussion.versions_path).resolve()
            if v_dir.exists() and version:
                for f in v_dir.glob(f"{decoded_title}_v{version}.*"):
                    if not f.name.endswith(".lam"):
                        candidate_paths.append(f.resolve())

        # Path traversal guard & serve physical file
        allowed_roots = [d for d in (ws_data_dir, ws_root_dir) if d]
        for cand in candidate_paths:
            if cand.exists() and cand.is_file():
                if any(cand.is_relative_to(root) for root in allowed_roots):
                    if _is_audio_filename(cand.name):
                        range_header = None
                        try:
                            range_header = None
                        except Exception:
                            range_header = None
                        return _stream_audio_with_range(cand, range_header, cand.name, _audio_media_type(cand.name))
                    return FileResponse(
                        str(cand),
                        filename=cand.name,
                        media_type=_office_media_type(cand.name) if _is_office_filename(cand.name) else "application/octet-stream"
                    )

        # 2. Associated images stored in the LAM (base64) — generated images are
        # stored as companion image data, not as physical files in workspace_data.
        if _is_image_filename(decoded_title):
            try:
                associated_images = discussion.artefacts.get_associated_images(decoded_title)
                if associated_images:
                    sorted_images = sorted(associated_images, key=lambda x: x.get('index', 0))
                    images = [img['data'] for img in sorted_images]
                else:
                    comp_art = discussion.get_artefact(title=f"{decoded_title}::images")
                    images = comp_art['images'] if comp_art and 'images' in comp_art else []
            except Exception:
                images = []

            image_data = next((img for img in images if img), None)
            if image_data:
                try:
                    if "," in image_data:
                        image_data = image_data.split(",", 1)[1]
                    decoded_bytes = base64.b64decode(image_data)
                    safe_filename = decoded_title if '.' in decoded_title else f"{decoded_title}.png"
                    return Response(
                        content=decoded_bytes,
                        media_type=_image_media_type(decoded_title),
                        headers={"Content-Disposition": f'attachment; filename="{safe_filename}"'}
                    )
                except Exception as e:
                    trace_exception(e)

        # 3. Fallback to database content if pure text/code artefact
        artefact = discussion.get_artefact(title=decoded_title, version=version)
        if not artefact:
            raise HTTPException(status_code=404, detail=f"Artefact '{decoded_title}' not found.")

        content = artefact.get('content', '')
        safe_filename = decoded_title if '.' in decoded_title else f"{decoded_title}.txt"

        return Response(
            content=content.encode('utf-8'),
            media_type="application/octet-stream",
            headers={"Content-Disposition": f'attachment; filename="{safe_filename}"'}
        )

    @router.get("/{discussion_id}/artefacts/{artefact_title}/info", response_model=ArtefactInfo)
    async def get_discussion_artefact_info(
        discussion_id: str,
        artefact_title: str,
        version: Optional[int] = Query(None),
        current_user: UserAuthDetails = Depends(get_current_active_user),
        db: Session = Depends(get_db)
    ):
        decoded_title = unquote(artefact_title)

        if discussion_id == "saved":
            owner_id = current_user.id
            owner_exists = db.query(SavedArtefact).filter(
                SavedArtefact.owner_user_id == current_user.id,
                SavedArtefact.title == decoded_title
            ).first() is not None

            if not owner_exists:
                shared_link = db.query(SharedArtefactLink).filter(
                    SharedArtefactLink.shared_with_user_id == current_user.id,
                    SharedArtefactLink.artefact_title == decoded_title
                ).first()
                if shared_link:
                    owner_id = shared_link.owner_user_id
                else:
                    raise HTTPException(status_code=404, detail=f"Saved artefact '{decoded_title}' not found in library.")

            query = db.query(SavedArtefact).filter(
                SavedArtefact.owner_user_id == owner_id,
                SavedArtefact.title == decoded_title
            )
            if version is not None:
                saved_art = query.filter(SavedArtefact.version == version).first()
            else:
                saved_art = query.order_by(SavedArtefact.version.desc()).first()

            if not saved_art:
                raise HTTPException(status_code=404, detail=f"Saved artefact '{decoded_title}' not found in library.")
            return _map_saved_artefact_for_ui(saved_art, current_user.id)

        discussion, owner_username, _, _ = await get_discussion_and_owner_for_request(discussion_id, current_user, db)

        artefact = None
        try:
            for art in discussion.list_artefacts():
                if art.get('title') == decoded_title:
                    art_version = art.get('version')
                    if version is None:
                        if artefact is None or (art_version is not None and int(art_version) > int(artefact.get('version', 1))):
                            artefact = art
                    elif art_version is not None and int(art_version) == int(version):
                        artefact = art
                        break
        except Exception:
            pass

        if not artefact:
            artefact = discussion.get_artefact(title=decoded_title, version=version)

        if not artefact:
            raise HTTPException(status_code=404, detail="Artefact not found")

        try:
            associated_images = discussion.artefacts.get_associated_images(decoded_title)
            if associated_images:
                sorted_images = sorted(associated_images, key=lambda x: x.get('index', 0))
                artefact['images'] = [img['data'] for img in sorted_images]
            else:
                comp_art = discussion.get_artefact(title=f"{decoded_title}::images")
                if comp_art and 'images' in comp_art:
                    artefact['images'] = comp_art['images']
                else:
                    if 'images' in artefact:
                        pass
                    else:
                        artefact['images'] = []
        except Exception as e:
            print(f"Warning: Failed to fetch companion images for artefact '{decoded_title}': {e}")
            artefact['images'] = []

        if isinstance(artefact.get('created_at'), datetime):
            artefact['created_at'] = artefact['created_at'].isoformat()
        if isinstance(artefact.get('updated_at'), datetime):
            artefact['updated_at'] = artefact['updated_at'].isoformat()
        return _map_artefact_for_ui(artefact, discussion_id)

    @router.delete("/{discussion_id}/artefact", status_code=status.HTTP_200_OK)
    @router.delete("/{discussion_id}/artefacts/{artefact_title}/delete")
    async def delete_discussion_artefact(
        discussion_id: str,
        current_user: UserAuthDetails = Depends(get_current_active_user),
        db: Session = Depends(get_db),
        artefact_title: Optional[str] = None,
    ):
        title = unquote(artefact_title) if artefact_title else ""
        if not title:
            raise HTTPException(status_code=400, detail="artefact_title is required.")
        discussion, _, _, _ = await get_discussion_and_owner_for_request(discussion_id, current_user, db, 'interact')

        try:
            workspace_data_dir = Path(discussion.workspace_data_path).resolve() if hasattr(discussion, "workspace_data_path") and discussion.workspace_data_path else None

            if workspace_data_dir and workspace_data_dir.exists():
                possible_extensions = [".md", ".py", ".txt", ".csv", ".db", ".sqlite", ".json", ".yaml", ".yml", ".html", ".css", ".js", ".ts", ""]
                for ext in possible_extensions:
                    file_path = (workspace_data_dir / f"{title}{ext}").resolve()
                    if file_path.is_relative_to(workspace_data_dir) and file_path.exists() and file_path.is_file():
                        try:
                            os.remove(file_path)
                        except Exception:
                            pass

                comp_file_path = (workspace_data_dir / f"{title}::images.md").resolve()
                if comp_file_path.is_relative_to(workspace_data_dir) and comp_file_path.exists() and comp_file_path.is_file():
                    try:
                        os.remove(comp_file_path)
                    except Exception:
                        pass

            removed_main = discussion.artefacts.remove(title)
            removed_comp = discussion.artefacts.remove(f"{title}::images")
            discussion.commit()
            
            if removed_main > 0 or removed_comp > 0:
                return {"message": f"Artefact '{title}' deleted."}
            else:
                return {"message": f"Artefact '{title}' was already removed."}
        except Exception as e:
            trace_exception(e)
            raise HTTPException(status_code=500, detail=str(e))

    @router.post("/{discussion_id}/artefacts/revert", status_code=status.HTTP_200_OK)
    async def revert_discussion_artefact(
        discussion_id: str,
        title: str = Body(..., embed=True),
        version: int = Body(..., embed=True),
        current_user: UserAuthDetails = Depends(get_current_active_user),
        db: Session = Depends(get_db)
    ):
        discussion, _, _, _ = await get_discussion_and_owner_for_request(discussion_id, current_user, db, 'interact')
        try:
            discussion.artefacts.revert(title, target_version=version)
            discussion.commit()
            return {"message": f"Reverted to version {version}"}
        except Exception as e:
            trace_exception(e)
            raise HTTPException(status_code=500, detail=f"Revert failed: {e}")

    @router.get("/{discussion_id}/artefacts/{artefact_title:path}/history")
    async def get_artefact_history(
        discussion_id: str,
        artefact_title: str,
        current_user: UserAuthDetails = Depends(get_current_active_user),
        db: Session = Depends(get_db)
    ):
        decoded_title = unquote(artefact_title)

        if discussion_id == "saved":
            owner_id = current_user.id
            owner_exists = db.query(SavedArtefact).filter(
                SavedArtefact.owner_user_id == current_user.id,
                SavedArtefact.title == decoded_title
            ).first() is not None

            if not owner_exists:
                shared_link = db.query(SharedArtefactLink).filter(
                    SharedArtefactLink.shared_with_user_id == current_user.id,
                    SharedArtefactLink.artefact_title == decoded_title
                ).first()
                if shared_link:
                    owner_id = shared_link.owner_user_id
                else:
                    raise HTTPException(status_code=404, detail=f"Saved artefact '{decoded_title}' not found in library.")

            records = db.query(SavedArtefact).filter(
                SavedArtefact.owner_user_id == owner_id,
                SavedArtefact.title == decoded_title
            ).order_by(SavedArtefact.version.desc()).all()

            return [
                {
                    "version": r.version,
                    "created_at": r.created_at.isoformat() if r.created_at else None,
                    "updated_at": r.updated_at.isoformat() if r.updated_at else None,
                    "content_size": len(r.content),
                    "is_active": False
                }
                for r in records
            ]

        discussion, _, _, _ = await get_discussion_and_owner_for_request(discussion_id, current_user, db)
        history = discussion.artefacts.get_version_history(unquote(artefact_title))
        return history

    @router.post("/{discussion_id}/artefacts/{artefact_title:path}/squash")
    async def squash_artefact_versions(
        discussion_id: str,
        artefact_title: str,
        payload: ArtefactSquashRequest,
        current_user: UserAuthDetails = Depends(get_current_active_user),
        db: Session = Depends(get_db)
    ):
        discussion, _, _, _ = await get_discussion_and_owner_for_request(discussion_id, current_user, db, 'interact')
        try:
            result = discussion.artefacts.squash_versions(
                unquote(artefact_title),
                keep_versions=payload.keep_versions,
                keep_last_n=payload.keep_last_n,
                target_version=payload.target_version
            )
            discussion.commit()
            return result
        except Exception as e:
            raise HTTPException(status_code=400, detail=str(e))

    class CreateDiscussionWithArtefactsRequest(BaseModel):
        artefact_titles: List[str]
        title: Optional[str] = None

    @router.post("/{discussion_id}/artefacts/create-discussion-with-artefacts")
    async def create_discussion_with_artefacts(
        discussion_id: str,
        payload: CreateDiscussionWithArtefactsRequest,
        current_user: UserAuthDetails = Depends(get_current_active_user),
        db: Session = Depends(get_db)
    ):
        """
        Creates a new conversation initialized with the specified artefacts from the source discussion.
        """
        source_discussion, owner_username, _, _ = await get_discussion_and_owner_for_request(discussion_id, current_user, db)

        new_disc_id = str(uuid.uuid4())
        lc = get_user_lollms_client(current_user.username)
        new_discussion = get_user_discussion(current_user.username, new_disc_id, create_if_missing=True, lollms_client=lc)

        if not new_discussion:
            raise HTTPException(status_code=500, detail="Failed to initialize new conversation.")

        imported_count = 0
        derived_titles = []

        for raw_title in payload.artefact_titles:
            decoded_title = unquote(raw_title)
            art = source_discussion.get_artefact(title=decoded_title)
            if art:
                content = art.get('content', '')
                images = art.get('images', [])
                art_type = art.get('artefact_type', art.get('type', 'document'))

                new_discussion.add_artefact(
                    title=decoded_title,
                    content=content,
                    images=images,
                    author=current_user.username,
                    active=True,
                    artefact_type=art_type
                )
                imported_count += 1
                derived_titles.append(decoded_title)

        auto_title = payload.title
        if not auto_title:
            if len(derived_titles) == 1:
                auto_title = f"Chat: {derived_titles[0]}"
            elif len(derived_titles) > 1:
                auto_title = f"Chat ({len(derived_titles)} Docs): {derived_titles[0]}..."
            else:
                auto_title = "New Discussion with Documents"

        new_discussion.set_metadata_item('title', auto_title)
        new_discussion.commit()

        return {
            "discussion_id": new_disc_id,
            "title": auto_title,
            "imported_count": imported_count
        }

    @router.post("/{discussion_id}/artefacts/import-from-source", response_model=ArtefactAndDataZoneUpdateResponse)
    async def import_artefact_from_source_discussion(
        discussion_id: str,
        source_discussion_id: str = Query(...),
        artefact_title: str = Query(...),
        current_user: UserAuthDetails = Depends(get_current_active_user),
        db: Session = Depends(get_db)
    ):
        target_discussion, _, _, _ = await get_discussion_and_owner_for_request(discussion_id, current_user, db, 'interact')
        decoded_title = unquote(artefact_title)

        if source_discussion_id == 'saved':
            owner_id = current_user.id
            owner_exists = db.query(SavedArtefact).filter(
                SavedArtefact.owner_user_id == current_user.id,
                SavedArtefact.title == decoded_title
            ).first() is not None

            if not owner_exists:
                shared_link = db.query(SharedArtefactLink).filter(
                    SharedArtefactLink.shared_with_user_id == current_user.id,
                    SharedArtefactLink.artefact_title == decoded_title
                ).first()
                if shared_link:
                    owner_id = shared_link.owner_user_id
                else:
                    raise HTTPException(status_code=404, detail="Saved artefact not found")

            saved_art = db.query(SavedArtefact).filter(
                SavedArtefact.owner_user_id == owner_id,
                SavedArtefact.title == decoded_title
            ).order_by(SavedArtefact.version.desc()).first()

            if not saved_art:
                raise HTTPException(status_code=404, detail="Saved artefact not found")

            content_to_import = saved_art.content
            images_to_import = []
            type_to_import = saved_art.artefact_type or "document"
        else:
            source_discussion, _, _, _ = await get_discussion_and_owner_for_request(source_discussion_id, current_user, db)
            source_art = source_discussion.get_artefact(title=decoded_title)
            if not source_art:
                raise HTTPException(status_code=404, detail="Source artefact not found")
            content_to_import = source_art.get('content', '')
            images_to_import = source_art.get('images', [])
            type_to_import = source_art.get('artefact_type', 'document')

        if target_discussion.get_artefact(title=decoded_title):
            decoded_title = f"{decoded_title} (Copy)"

        target_discussion.add_artefact(
            title=decoded_title,
            content=content_to_import,
            images=images_to_import,
            author=current_user.username,
            active=False,
            artefact_type=type_to_import
        )
        
        if type_to_import == "data":
            target_discussion.artefacts.set_visibility(decoded_title, ArtefactVisibility.TREE_UNLOCKABLE)
        else:
            target_discussion.artefacts.set_visibility(decoded_title, ArtefactVisibility.FULL)

        _force_persist_artefact_metadata(target_discussion)

        artefacts = [
            _map_artefact_for_ui(art, discussion_id)
            for art in target_discussion.list_artefacts()
        ]
        all_images_info = target_discussion.get_discussion_images()

        return {
            "artefacts": artefacts,
            "discussion_images": [img['data'] for img in all_images_info],
            "active_discussion_images": [img['active'] for img in all_images_info]
        }

    @router.post("/{discussion_id}/artefacts/{artefact_title:path}/send-to-datastore", response_model=TaskInfo, status_code=status.HTTP_202_ACCEPTED)
    async def send_artefact_to_datastore(
        discussion_id: str,
        artefact_title: str,
        payload: SendArtefactToDatastoreRequest,
        current_user: UserAuthDetails = Depends(get_current_active_user),
        db: Session = Depends(get_db)
    ):
        """
        Sends an artefact from the discussion to a RAG datastore for vectorization,
        and upon queuing vectorization, removes the artefact from the active discussion.
        """
        from sqlalchemy.orm import joinedload
        from backend.db.models.datastore import DataStore as DBDataStore
        from backend.session import get_user_datastore_root_path, get_safe_store_instance
        from werkzeug.utils import secure_filename
        from backend.routers.stores import _upload_rag_files_task

        decoded_title = unquote(artefact_title)
        try:
            if "%" in decoded_title:
                decoded_title = unquote(decoded_title)
        except Exception:
            pass

        discussion, owner_username, _, _ = await get_discussion_and_owner_for_request(discussion_id, current_user, db, 'interact')

        # Verify read/write permission to the destination datastore
        get_safe_store_instance(current_user.username, payload.datastore_id, db, permission_level="read_write")

        datastore_record = db.query(DBDataStore).options(joinedload(DBDataStore.owner)).filter(DBDataStore.id == payload.datastore_id).first()
        if not datastore_record:
            raise HTTPException(status_code=404, detail="Target datastore not found.")

        artefact = discussion.get_artefact(title=decoded_title)
        if not artefact:
            raise HTTPException(status_code=404, detail=f"Artefact '{decoded_title}' not found in discussion.")

        content = artefact.get('content', '')
        if not content or not content.strip():
            raise HTTPException(status_code=400, detail="Artefact content is empty, cannot vectorize into DataStore.")

        safe_name = secure_filename(decoded_title)
        if not safe_name.endswith(('.txt', '.md', '.py', '.json', '.html', '.css', '.js', '.csv', '.xml')):
            safe_name = f"{safe_name}.md"

        datastore_docs_path = get_user_datastore_root_path(datastore_record.owner.username) / "safestore_docs" / payload.datastore_id
        datastore_docs_path.mkdir(parents=True, exist_ok=True)

        target_file_path = datastore_docs_path / safe_name
        target_file_path.write_text(content, encoding="utf-8")

        db_task = task_manager.submit_task(
            name=f"Add files to DataStore: {datastore_record.name}",
            target=_upload_rag_files_task,
            args=(current_user.username, payload.datastore_id, [str(target_file_path)], "none", "null", True),
            description=f"Vectorizing artefact '{decoded_title}' into DataStore '{datastore_record.name}'.",
            owner_username=current_user.username
        )

        try:
            workspace_data_dir = Path(discussion.workspace_data_path).resolve() if hasattr(discussion, "workspace_data_path") and discussion.workspace_data_path else None
            if workspace_data_dir and workspace_data_dir.exists():
                possible_extensions = [".md", ".py", ".txt", ".csv", ".db", ".sqlite", ".json", ".yaml", ".yml", ".html", ".css", ".js", ".ts", ""]
                for ext in possible_extensions:
                    fpath = (workspace_data_dir / f"{decoded_title}{ext}").resolve()
                    if fpath.is_relative_to(workspace_data_dir) and fpath.exists() and fpath.is_file():
                        try:
                            os.remove(fpath)
                        except Exception:
                            pass

            discussion.artefacts.remove(decoded_title)
            discussion.artefacts.remove(f"{decoded_title}::images")
            discussion.commit()
        except Exception as e:
            print(f"Warning: Cleaned artefact from discussion with note: {e}")

        return db_task

    @router.post("/{discussion_id}/artefacts/batch-send-to-datastore", response_model=TaskInfo, status_code=status.HTTP_202_ACCEPTED)
    async def batch_send_artefacts_to_datastore(
        discussion_id: str,
        payload: BatchSendArtefactsToDatastoreRequest,
        current_user: UserAuthDetails = Depends(get_current_active_user),
        db: Session = Depends(get_db)
    ):
        """
        Batches multiple artefacts and sends them to a DataStore for indexing.
        """
        from sqlalchemy.orm import joinedload
        from backend.db.models.datastore import DataStore as DBDataStore
        from backend.session import get_user_datastore_root_path, get_safe_store_instance
        from werkzeug.utils import secure_filename
        from backend.routers.stores import _upload_rag_files_task

        discussion, owner_username, _, _ = await get_discussion_and_owner_for_request(discussion_id, current_user, db, 'interact')
        get_safe_store_instance(current_user.username, payload.datastore_id, db, permission_level="read_write")

        datastore_record = db.query(DBDataStore).options(joinedload(DBDataStore.owner)).filter(DBDataStore.id == payload.datastore_id).first()
        if not datastore_record:
            raise HTTPException(status_code=404, detail="Target datastore not found.")

        datastore_docs_path = get_user_datastore_root_path(datastore_record.owner.username) / "safestore_docs" / payload.datastore_id
        datastore_docs_path.mkdir(parents=True, exist_ok=True)

        target_file_paths = []
        workspace_data_dir = Path(discussion.workspace_data_path).resolve() if hasattr(discussion, "workspace_data_path") and discussion.workspace_data_path else None

        for title_raw in payload.artefact_titles:
            decoded_title = unquote(title_raw)
            artefact = discussion.get_artefact(title=decoded_title)
            if not artefact:
                continue

            content = artefact.get('content', '')
            if not content or not content.strip():
                continue

            safe_name = secure_filename(decoded_title)
            if not safe_name.endswith(('.txt', '.md', '.py', '.json', '.html', '.css', '.js', '.csv', '.xml')):
                safe_name = f"{safe_name}.md"

            target_file_path = datastore_docs_path / safe_name
            target_file_path.write_text(content, encoding="utf-8")
            target_file_paths.append(str(target_file_path))

            if payload.remove_from_discussion:
                if workspace_data_dir and workspace_data_dir.exists():
                    possible_extensions = [".md", ".py", ".txt", ".csv", ".db", ".sqlite", ".json", ".yaml", ".yml", ".html", ".css", ".js", ".ts", ""]
                    for ext in possible_extensions:
                        fpath = (workspace_data_dir / f"{decoded_title}{ext}").resolve()
                        if fpath.is_relative_to(workspace_data_dir) and fpath.exists() and fpath.is_file():
                            try: os.remove(fpath)
                            except Exception: pass

                discussion.artefacts.remove(decoded_title)
                discussion.artefacts.remove(f"{decoded_title}::images")

        if payload.remove_from_discussion:
            discussion.commit()

        if not target_file_paths:
            raise HTTPException(status_code=400, detail="No valid artefacts found to vectorize.")

        db_task = task_manager.submit_task(
            name=f"Add files to DataStore: {datastore_record.name}",
            target=_upload_rag_files_task,
            args=(current_user.username, payload.datastore_id, target_file_paths, "none", "null", True),
            description=f"Vectorizing {len(target_file_paths)} file(s) into DataStore '{datastore_record.name}'.",
            owner_username=current_user.username
        )
        return db_task

    @router.post("/{discussion_id}/artefacts/create-datastore-and-vectorize", status_code=status.HTTP_201_CREATED)
    async def create_datastore_from_artefacts(
        discussion_id: str,
        payload: CreateDataStoreFromArtefactsRequest,
        current_user: UserAuthDetails = Depends(get_current_active_user),
        db: Session = Depends(get_db)
    ):
        """
        Creates a new DataStore, optionally links it instantly to the current discussion,
        and queues vectorization of the provided artefacts.
        """
        from backend.db.models.datastore import DataStore as DBDataStore
        from backend.session import get_user_datastore_root_path, get_safe_store_instance, settings
        from werkzeug.utils import secure_filename
        from backend.routers.stores import _upload_rag_files_task

        discussion, owner_username, _, owner_user_db = await get_discussion_and_owner_for_request(discussion_id, current_user, db, 'interact')
        user_db_record = db.query(DBUser).filter(DBUser.username == current_user.username).first()

        if db.query(DBDataStore).filter_by(owner_user_id=user_db_record.id, name=payload.name).first():
            raise HTTPException(status_code=400, detail=f"DataStore '{payload.name}' already exists.")

        eff_vec_name = payload.vectorizer_name or settings.get("default_safe_store_vectorizer", "default_st")
        eff_vec_config = (payload.vectorizer_config or {}).copy()
        if is_sentence_transformer_vectorizer(eff_vec_name, eff_vec_config):
            eff_vec_config["use_shared_server"] = True

        new_ds = DBDataStore(
            owner_user_id=user_db_record.id,
            name=payload.name,
            description=payload.description,
            vectorizer_name=eff_vec_name,
            vectorizer_config=eff_vec_config,
            chunk_size=payload.chunk_size if payload.chunk_size is not None else settings.get("default_chunk_size", 2048),
            chunk_overlap=payload.chunk_overlap if payload.chunk_overlap is not None else settings.get("default_chunk_overlap", 256),
            chunking_strategy=payload.chunking_strategy or "recursive",
            chunking_kwargs=payload.chunking_kwargs or {}
        )
        db.add(new_ds)
        db.commit()
        db.refresh(new_ds)

        # Initialize SafeStore instance
        get_safe_store_instance(current_user.username, new_ds.id, db)

        # Link to current discussion if requested
        if payload.link_to_discussion:
            existing_rag_ids = list((discussion.metadata or {}).get('rag_datastore_ids', []))
            if new_ds.id not in existing_rag_ids:
                existing_rag_ids.append(new_ds.id)
                discussion.set_metadata_item('rag_datastore_ids', existing_rag_ids)
                discussion.commit()

        task_id = None
        if payload.artefact_titles:
            datastore_docs_path = get_user_datastore_root_path(current_user.username) / "safestore_docs" / new_ds.id
            datastore_docs_path.mkdir(parents=True, exist_ok=True)

            target_file_paths = []
            workspace_data_dir = Path(discussion.workspace_data_path).resolve() if hasattr(discussion, "workspace_data_path") and discussion.workspace_data_path else None

            for title_raw in payload.artefact_titles:
                decoded_title = unquote(title_raw)
                artefact = discussion.get_artefact(title=decoded_title)
                if not artefact: continue
                content = artefact.get('content', '')
                if not content or not content.strip(): continue

                safe_name = secure_filename(decoded_title)
                if not safe_name.endswith(('.txt', '.md', '.py', '.json', '.html', '.css', '.js', '.csv', '.xml')):
                    safe_name = f"{safe_name}.md"

                target_file_path = datastore_docs_path / safe_name
                target_file_path.write_text(content, encoding="utf-8")
                target_file_paths.append(str(target_file_path))

                if payload.remove_from_discussion:
                    if workspace_data_dir and workspace_data_dir.exists():
                        for ext in [".md", ".py", ".txt", ".csv", ".db", ".sqlite", ".json", ".yaml", ".yml", ".html", ".css", ".js", ".ts", ""]:
                            fpath = (workspace_data_dir / f"{decoded_title}{ext}").resolve()
                            if fpath.is_relative_to(workspace_data_dir) and fpath.exists() and fpath.is_file():
                                try: os.remove(fpath)
                                except Exception: pass
                    discussion.artefacts.remove(decoded_title)
                    discussion.artefacts.remove(f"{decoded_title}::images")

            if payload.remove_from_discussion:
                discussion.commit()

            if target_file_paths:
                db_task = task_manager.submit_task(
                    name=f"Add files to DataStore: {new_ds.name}",
                    target=_upload_rag_files_task,
                    args=(current_user.username, new_ds.id, target_file_paths, "none", "null", True),
                    description=f"Vectorizing {len(target_file_paths)} artefact(s) into new DataStore '{new_ds.name}'.",
                    owner_username=current_user.username
                )
                task_id = db_task.id

        return {
            "datastore": {
                "id": new_ds.id,
                "name": new_ds.name,
                "description": new_ds.description,
                "owner_username": current_user.username,
                "permission_level": "owner",
                "vectorizer_name": new_ds.vectorizer_name,
                "vectorizer_config": new_ds.vectorizer_config or {},
                "chunk_size": new_ds.chunk_size,
                "chunk_overlap": new_ds.chunk_overlap
            },
            "task_id": task_id,
            "linked_to_discussion": payload.link_to_discussion
        }

    @router.post("/{discussion_id}/artefacts/{artefact_title:path}/share", status_code=status.HTTP_200_OK)
    async def share_discussion_artefact(
        discussion_id: str,
        artefact_title: str,
        payload: IndividualShareRequest,
        current_user: UserAuthDetails = Depends(get_current_active_user),
        db: Session = Depends(get_db)
    ):
        decoded_title = unquote(artefact_title)

        try:
            if "%" in decoded_title:
                decoded_title = unquote(decoded_title)
        except Exception:
            pass

        target_user = db.query(DBUser).filter(DBUser.username == payload.target_username).first()
        if not target_user:
            raise HTTPException(status_code=404, detail=f"Target user '{payload.target_username}' not found.")

        if target_user.id == current_user.id:
            raise HTTPException(status_code=400, detail="Cannot share with yourself.")

        if discussion_id == "saved":
            source_art = db.query(SavedArtefact).filter(
                SavedArtefact.owner_user_id == current_user.id,
                SavedArtefact.title == decoded_title
            ).first()
            if not source_art:
                raise HTTPException(status_code=404, detail=f"Source saved artefact '{decoded_title}' not found.")
        else:
            source_discussion, _, _, _ = await get_discussion_and_owner_for_request(discussion_id, current_user, db)
            source_art = source_discussion.get_artefact(title=decoded_title)
            if not source_art:
                raise HTTPException(status_code=404, detail="Source artefact not found.")

            existing = db.query(SavedArtefact).filter(
                SavedArtefact.owner_user_id == current_user.id,
                SavedArtefact.title == decoded_title
            ).first()
            if not existing:
                new_save = SavedArtefact(
                    title=decoded_title,
                    content=source_art.get('content', ''),
                    artefact_type=source_art.get('artefact_type', 'document'),
                    owner_user_id=current_user.id
                )
                db.add(new_save)
                db.commit()

        existing_link = db.query(SharedArtefactLink).filter_by(
            artefact_title=decoded_title,
            owner_user_id=current_user.id,
            shared_with_user_id=target_user.id
        ).first()

        if not existing_link:
            new_link = SharedArtefactLink(
                artefact_title=decoded_title,
                owner_user_id=current_user.id,
                shared_with_user_id=target_user.id,
                permission_level=payload.permission_level
            )
            db.add(new_link)
            db.commit()
        else:
            existing_link.permission_level = payload.permission_level
            db.commit()

        target_discussion_id = str(uuid.uuid4())
        lc_sender = get_user_lollms_client(current_user.username)
        target_discussion = get_user_discussion(target_user.username, target_discussion_id, create_if_missing=True, lollms_client=lc_sender)

        if not target_discussion:
            raise HTTPException(status_code=500, detail="Failed to create target discussion for sharing.")

        target_discussion.add_artefact(
            title=decoded_title,
            content=source_art.content if discussion_id == "saved" else source_art.get('content', ''),
            images=source_art.get('images', []) if hasattr(source_art, 'get') else [],
            author=f"Shared by {current_user.username}",
            active=True,
            artefact_type=source_art.artefact_type if discussion_id == "saved" else source_art.get('artefact_type', 'document')
        )
        target_discussion.set_metadata_item('title', f"Shared: {decoded_title}")

        target_discussion.add_message(
            sender="System",
            content=f"👋 **{current_user.username}** has shared the document **{decoded_title}** with you.\n\nThe file is already loaded into this conversation's context and can be viewed or edited in the Workspace panel on the right.",
            sender_type="system"
        )
        target_discussion.commit()

        from backend.ws_manager import manager
        manager.send_personal_message_sync({
            "type": "artefact_shared",
            "data": {
                "message": f"🎁 {current_user.username} shared document: {decoded_title}",
                "sender_username": current_user.username,
                "sender_icon": current_user.icon,
                "artefact_title": decoded_title,
                "discussion_id": target_discussion_id,
                "type": "success",
                "duration": 6000
            }
        }, target_user.id)

        manager.send_personal_message_sync({
            "type": "discussion_updated",
            "data": {
                "discussion_id": target_discussion_id,
                "sender_username": current_user.username
            }
        }, target_user.id)

        return {"message": f"Artefact successfully shared with {payload.target_username}."}

    @router.get("/{discussion_id}/artefacts/{artefact_title:path}/log")
    async def get_artefact_log(
        discussion_id: str,
        artefact_title: str,
        current_user: UserAuthDetails = Depends(get_current_active_user),
        db: Session = Depends(get_db)
    ):
        discussion, _, _, _ = await get_discussion_and_owner_for_request(discussion_id, current_user, db)
        try:
            log = discussion.artefacts.get_log(unquote(artefact_title))
            return log
        except Exception as e:
            raise HTTPException(status_code=500, detail=str(e))

    @router.get("/{discussion_id}/artefacts/{artefact_title:path}/resolve-tag")
    async def resolve_artefact_tag(
        discussion_id: str,
        artefact_title: str,
        tag: str = Query(...),
        current_user: UserAuthDetails = Depends(get_current_active_user),
        db: Session = Depends(get_db)
    ):
        discussion, _, _, _ = await get_discussion_and_owner_for_request(discussion_id, current_user, db)
        try:
            version = discussion.artefacts.resolve_tag(unquote(artefact_title), tag)
            return {"version": version}
        except Exception as e:
            raise HTTPException(status_code=500, detail=str(e))

    class RevertToTagRequest(BaseModel):
        tag: str

    @router.post("/{discussion_id}/artefacts/{artefact_title:path}/revert-to-tag")
    async def revert_artefact_to_tag(
        discussion_id: str,
        artefact_title: str,
        payload: RevertToTagRequest,
        current_user: UserAuthDetails = Depends(get_current_active_user),
        db: Session = Depends(get_db)
    ):
        discussion, _, _, _ = await get_discussion_and_owner_for_request(discussion_id, current_user, db, 'interact')
        try:
            reverted_art = discussion.artefacts.revert_to_tag(unquote(artefact_title), payload.tag)
            discussion.commit()
            return _map_artefact_for_ui(reverted_art, discussion_id)
        except Exception as e:
            raise HTTPException(status_code=500, detail=str(e))

    @router.get("/{discussion_id}/artefacts/{artefact_title:path}/bundle")
    async def export_artefact_bundle(
        discussion_id: str,
        artefact_title: str,
        current_user: UserAuthDetails = Depends(get_current_active_user),
        db: Session = Depends(get_db)
    ):
        discussion, _, _, _ = await get_discussion_and_owner_for_request(discussion_id, current_user, db)
        try:
            bundle = discussion.artefacts.export_artefact_bundle(unquote(artefact_title))
            return bundle
        except Exception as e:
            raise HTTPException(status_code=500, detail=str(e))

    class ImportBundleRequest(BaseModel):
        bundle: Dict[str, Any]
        activate: bool = True

    @router.post("/{discussion_id}/artefacts/bundle")
    async def import_artefact_bundle(
        discussion_id: str,
        payload: ImportBundleRequest,
        current_user: UserAuthDetails = Depends(get_current_active_user),
        db: Session = Depends(get_db)
    ):
        discussion, _, _, _ = await get_discussion_and_owner_for_request(discussion_id, current_user, db, 'interact')
        try:
            restored_art = discussion.artefacts.import_artefact_bundle(payload.bundle, activate=payload.activate)
            discussion.commit()
            return _map_artefact_for_ui(restored_art, discussion_id)
        except Exception as e:
            raise HTTPException(status_code=500, detail=str(e))
