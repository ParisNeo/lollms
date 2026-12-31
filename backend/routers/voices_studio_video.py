
"""
Visualizer video-export bridge (companion tool ↔ viewer browser).

The Voice Studio companion can ask the viewer's browser to record the running
visualizer (canvas + audio → WebM) and upload it. This module owns:
  * the in-memory waiter/request registry (a tool call blocks on a threading.Event),
  * the WebSocket request sent to the viewer (`visualizer_video_export_request`),
  * the HTTP endpoint the browser POSTs the finished video to (releases the waiter),
  * persistence of the uploaded video as a project workspace artefact.

Mirrors `backend/routers/apps_studio_screenshot.py`: the browser cannot record on
the server, so the server asks the tab that owns the live iframe and waits.
"""

from __future__ import annotations

import threading
import time
import uuid
from typing import Any, Dict, Optional

from fastapi import APIRouter, Depends, File, Form, UploadFile

from backend.models import UserAuthDetails
from backend.session import get_current_active_user

# ---------------------------------------------------------------------------
# Request registry (bounded; one entry per pending export request)
# ---------------------------------------------------------------------------
MAX_VIDEO_BYTES = 200 * 1024 * 1024  # 200 MB — long visualizers are big
EXPORT_WAIT_SECONDS = 3600.0        # a long visualizer may take many minutes
_lock = threading.Lock()
_waiters: Dict[str, Dict[str, Any]] = {}
_ORDER: list[str] = []
MAX_PENDING = 64


def _trim() -> None:
    while len(_ORDER) > MAX_PENDING:
        old = _ORDER.pop(0)
        _waiters.pop(old, None)


def _release_waiter(request_id: str) -> None:
    if not request_id:
        return
    with _lock:
        entry = _waiters.get(request_id)
        if entry is not None:
            entry["event"].set()


def request_viewer_video_export(
    *,
    user_id: object,
    discussion_id: str,
    title: str = "",
    timeout: float = EXPORT_WAIT_SECONDS,
) -> Dict[str, Any]:
    """
    Ask the viewer's browser to record the visualizer and upload the video.

    Returns ``{requested, request_id, timed_out}``. The uploaded video lands in
    ``_waiters[request_id]["result"]`` before the event is set.
    """
    from backend.ws_manager import manager

    request_id = uuid.uuid4().hex
    event = threading.Event()
    with _lock:
        _waiters[request_id] = {
            "event": event,
            "result": None,
            "created_at": time.time(),
        }
        _ORDER.append(request_id)
        _trim()

    delivered = False
    try:
        manager.send_personal_message_sync(
            {
                "type": "visualizer_video_export_request",
                "data": {
                    "request_id": request_id,
                    "discussion_id": discussion_id,
                    "title": title,
                },
            },
            user_id,
        )
        delivered = True
    except Exception:
        delivered = False

    if not delivered:
        with _lock:
            _waiters.pop(request_id, None)
        return {
            "requested": False,
            "request_id": request_id,
            "error": "The export request could not be delivered (keep the Voice Studio tab open).",
        }

    try:
        wait_for = max(1.0, min(float(timeout or EXPORT_WAIT_SECONDS), 7200.0))
    except (TypeError, ValueError):
        wait_for = EXPORT_WAIT_SECONDS

    event.wait(wait_for)
    with _lock:
        entry = _waiters.pop(request_id, None)
        try:
            _ORDER.remove(request_id)
        except ValueError:
            pass

    if not event.is_set():
        return {"requested": True, "request_id": request_id, "timed_out": True}
    result = (entry or {}).get("result") or {}
    return {"requested": True, "request_id": request_id, "timed_out": False, **result}


# ---------------------------------------------------------------------------
# HTTP endpoint used by the viewer browser to deliver the recorded video
# ---------------------------------------------------------------------------
video_export_router = APIRouter(
    prefix="/api/voices-studio/video-export",
    tags=["Voices Studio Video Export"],
)


async def _owner_project(discussion_id: str, current_user: UserAuthDetails, db: Session):
    """Load the voice-project discussion, ensuring the caller owns it."""
    from backend.db.models import Discussion
    from backend.routers.voices_studio import VOICE_PROJECT_KINDS

    disc = db.query(Discussion).filter(Discussion.id == discussion_id).first()
    if not disc:
        raise HTTPException(status_code=404, detail="Voice project not found.")
    owner = getattr(disc, "username", None) or getattr(disc, "user_name", None)
    if owner and owner != current_user.username:
        raise HTTPException(status_code=403, detail="Not allowed to write to this project.")
    meta = getattr(disc, "metadata", None) or {}
    kind = (meta.get("voice_project_kind") or "").lower()
    if kind and kind not in VOICE_PROJECT_KINDS:
        raise HTTPException(status_code=400, detail="Not a voice project.")
    return disc


@video_export_router.post("/{discussion_id}")
async def upload_visualizer_video(
    discussion_id: str,
    request_id: str = Form(default=""),
    title: str = Form(default=""),
    file: UploadFile = File(...),
    current_user: UserAuthDetails = Depends(get_current_active_user),
):
    """
    Receive the recorded visualizer video (WebM) from the viewer browser.

    Stores it as a workspace artefact on the project discussion and releases the
    waiting companion tool call.
    """
    from pathlib import Path
    import tempfile

    from backend.routers.voices_studio import get_user_discussion
    from werkzeug.utils import secure_filename

    discussion = get_user_discussion(
        current_user.username, discussion_id, create_if_missing=False
    )
    if not discussion:
        _release_waiter(request_id)
        return {"ok": False, "error": "Voice project not found."}

    raw = await file.read()
    if not raw:
        _release_waiter(request_id)
        return {"ok": False, "error": "The uploaded video is empty."}
    if len(raw) > MAX_VIDEO_BYTES:
        _release_waiter(request_id)
        return {"ok": False, "error": "The recorded video is too large to store."}

    base = (title or "visualizer").replace("\\", "/").split("/")[-1]
    base = base.rsplit(".", 1)[0] if "." in base else base
    safe_name = secure_filename(base) or "visualizer"
    filename = f"{safe_name}.webm"

    tmp_path: Optional[Path] = None
    try:
        with tempfile.NamedTemporaryFile(delete=False, suffix=".webm") as tmp:
            tmp.write(raw)
            tmp_path = Path(tmp.name)
        result = discussion.import_file(
            path=tmp_path,
            mode="as_is",
            title=filename,
            activate=False,
            on_conflict="suffix",
        )
        art = result.get("text_artefact") if isinstance(result, dict) else None
        stored_title = getattr(art, "title", None) or (art.get("title") if isinstance(art, dict) else None) or filename
    except Exception as exc:  # pragma: no cover - best effort persistence
        _release_waiter(request_id)
        return {"ok": False, "error": f"Could not store the video: {exc}"}
    finally:
        try:
            if tmp_path and tmp_path.exists():
                tmp_path.unlink()
        except Exception:
            pass

    with _lock:
        entry = _waiters.get(request_id)
        if entry is not None:
            entry["result"] = {
                "artefact": stored_title,
                "bytes": len(raw),
            }
    _release_waiter(request_id)
    return {"ok": True, "artefact": stored_title, "bytes": len(raw)}
