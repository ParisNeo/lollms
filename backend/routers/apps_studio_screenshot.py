
# backend/routers/apps_studio_screenshot.py
"""
Runtime screenshot capture for Apps Studio.

The companion can read the app's console (``apps_studio_console``) but it still
cannot SEE the UI. This module closes the visual half of the feedback loop: the
backend asks the viewer's browser (over the existing user WebSocket) to
rasterize the running preview iframe, the browser POSTs the PNG back, and the
companion tool returns it to the model (base64 blocks for VLM models, a saved
file path otherwise).

Data is ephemeral debugging state keyed per ``(project, viewer)`` and bounded:
the latest screenshot only, capped in bytes, never touching the database.
"""

import base64
import threading
import time
import uuid
from collections import OrderedDict
from dataclasses import dataclass, field
from typing import Any, Dict, Optional, Tuple

from fastapi import APIRouter, Body, Depends, HTTPException, Query
from fastapi.responses import Response
from pydantic import BaseModel

from backend.models import UserAuthDetails
from backend.session import get_current_active_user

__all__ = [
    "build_app_screenshot_router",
    "store_screenshot",
    "read_screenshot",
    "describe_screenshot_for_agent",
    "request_viewer_screenshot",
]

MAX_PROJECTS = 256
MAX_PNG_BYTES = 8_000_000
SCREENSHOT_WAIT_SECONDS = 10.0

_lock = threading.Lock()
_shots: "OrderedDict[Tuple[str, str], Dict[str, Any]]" = OrderedDict()
# request_id -> threading.Event, so the tool's wait can be released by the POST.
_waiters: Dict[str, threading.Event] = {}


@dataclass
class _Shot:
    png: bytes
    width: int = 0
    height: int = 0
    captured_at: float = field(default_factory=time.time)


def _key(project_id: str, viewer: str) -> Tuple[str, str]:
    return (str(project_id), str(viewer))


def _trim() -> None:
    """Evict the oldest buffers when the store exceeds its bound."""
    while len(_shots) > MAX_PROJECTS:
        _shots.popitem(last=False)


def store_screenshot(
    project_id: str,
    viewer: str,
    png: bytes,
    width: int = 0,
    height: int = 0,
) -> Dict[str, Any]:
    """Store the viewer's latest screenshot for this project (bounded)."""
    if not isinstance(png, (bytes, bytearray)) or not png:
        raise ValueError("empty screenshot payload")
    if len(png) > MAX_PNG_BYTES:
        raise ValueError("screenshot too large")
    key = _key(project_id, viewer)
    with _lock:
        _shots[key] = {
            "png": bytes(png),
            "width": int(width or 0),
            "height": int(height or 0),
            "captured_at": time.time(),
        }
        _shots.move_to_end(key)
        _trim()
    return {"bytes": len(png), "width": int(width or 0), "height": int(height or 0)}


def read_screenshot(project_id: str, viewer: str) -> Optional[Dict[str, Any]]:
    with _lock:
        entry = _shots.get(_key(project_id, viewer))
        return dict(entry) if entry else None


def clear_screenshot(project_id: str, viewer: str) -> bool:
    with _lock:
        return _shots.pop(_key(project_id, viewer), None) is not None


def request_viewer_screenshot(
    *,
    user_id: object,
    discussion_id: str,
    owner: str,
    slug: str,
    timeout: float = SCREENSHOT_WAIT_SECONDS,
    reload_preview: bool = False,
) -> Dict[str, Any]:
    """
    Ask the viewer's browser to capture the running preview and wait for the PNG.

    Sends an ``apps_preview_screenshot_request`` WebSocket message carrying a
    request id; the browser POSTs the PNG to the screenshot endpoint, whose
    handler releases the waiter. Returns ``{captured, png, width, height, error}``.

    ``reload_preview`` is honoured here (a reload event is pushed first and the
    page is given a moment to paint) so callers that use the legacy keyword keep
    working — the toolset and this endpoint therefore never disagree on the
    signature.
    """
    from backend.ws_manager import manager

    if reload_preview:
        try:
            manager.send_personal_message_sync(
                {
                    "type": "apps_preview_reload",
                    "data": {
                        "discussion_id": discussion_id,
                        "owner": owner,
                        "slug": slug,
                    },
                },
                user_id,
            )
            # Let the iframe swap documents and paint before we ask for the PNG.
            time.sleep(1.2)
        except Exception:
            pass

    request_id = uuid.uuid4().hex
    event = threading.Event()
    with _lock:
        _waiters[request_id] = event

    delivered = False
    try:
        manager.send_personal_message_sync(
            {
                "type": "apps_preview_screenshot_request",
                "data": {
                    "request_id": request_id,
                    "discussion_id": discussion_id,
                    "owner": owner,
                    "slug": slug,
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
            "captured": False,
            "error": "The screenshot request could not be delivered (the Apps Studio tab may not be open).",
        }

    try:
        wait_for = max(0.5, min(float(timeout or SCREENSHOT_WAIT_SECONDS), 20.0))
    except (TypeError, ValueError):
        wait_for = SCREENSHOT_WAIT_SECONDS
    event.wait(wait_for)

    with _lock:
        _waiters.pop(request_id, None)

    return {"captured": event.is_set(), "request_id": request_id}


class ScreenshotPayload(BaseModel):
    """Browser -> server capture. ``png_base64`` (with or without data-URI prefix)."""

    png_base64: str = ""
    width: int = 0
    height: int = 0
    error: str = ""


def _decode_png(raw: str) -> bytes:
    text = (raw or "").strip()
    if not text:
        raise ValueError("empty image payload")
    if "base64," in text:
        text = text.split("base64,", 1)[1]
    try:
        data = base64.b64decode(text)
    except Exception as exc:
        raise ValueError(f"invalid base64 image: {exc}") from exc
    if not data:
        raise ValueError("decoded image is empty")
    return data


def describe_screenshot_for_agent(
    project_id: str,
    viewer: str,
    *,
    screenshot_path: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Build the companion tool result for the latest captured screenshot.

    Includes base64 ``images`` (so ``lollms_client.inject_tool_images_for_vlm``
    turns them into vision blocks) and an ``image_filename`` path when the host
    saved the PNG on disk, which the same injector also understands.
    """
    entry = read_screenshot(project_id, viewer)
    if not entry:
        return {
            "success": False,
            "captured": False,
            "error": "No screenshot was captured from the running preview yet.",
            "hint": (
                "Make sure the App tab is open with the preview visible, then call "
                "capture_app_screenshot again."
            ),
        }

    png: bytes = entry["png"]
    b64 = base64.b64encode(png).decode("ascii")
    width = int(entry.get("width") or 0)
    height = int(entry.get("height") or 0)
    size_line = f"{width}x{height}" if width and height else "unknown size"
    report = (
        f"[APP SCREENSHOT captured: {size_line}, {len(png)} bytes] "
        "The attached image is the CURRENT rendered state of the running app "
        "preview. Use it together with read_app_console to diagnose visual or "
        "layout problems the console cannot show."
    )
    result: Dict[str, Any] = {
        "success": True,
        "captured": True,
        "width": width,
        "height": height,
        "bytes": len(png),
        "report": report,
        "images": [b64],
        "image_media_types": ["image/png"],
    }
    if screenshot_path:
        result["image_filename"] = screenshot_path
    return result


def build_app_screenshot_router(router: APIRouter) -> None:
    """Register the screenshot endpoints on the Apps Studio router."""
    from backend.routers.discussion.artefacts import _resolve_asset_user

    def _authorize_project(owner_username: str, slug: str, current_user: UserAuthDetails):
        from backend.routers.apps_studio import (
            _load_project_for_any_user,
            _resolve_served_app,
        )

        project_id = _resolve_served_app(owner_username, slug)
        discussion = _load_project_for_any_user(project_id, current_user)
        return project_id, discussion

    @router.post("/console/{owner_username}/{slug}/screenshot")
    async def report_app_screenshot(
        owner_username: str,
        slug: str,
        payload: ScreenshotPayload,
        request_id: str = Query(default="", alias="request_id"),
        current_user: UserAuthDetails = Depends(_resolve_asset_user),
    ):
        """
        Receive a screenshot PNG from the viewer's browser.

        Authenticated like the console report (the serve endpoint's path-scoped
        cookie). ``request_id`` (when present) releases the waiting tool call.
        """
        try:
            project_id, _discussion = _authorize_project(owner_username, slug, current_user)
        except HTTPException:
            raise
        except Exception:
            raise HTTPException(status_code=404, detail="App project not found.")

        if payload.error:
            # The browser failed to render: release the waiter so the tool can
            # report the failure promptly instead of waiting out the timeout.
            _release_waiter(request_id)
            return {"ok": False, "error": payload.error[:400]}

        try:
            png = _decode_png(payload.png_base64)
            info = store_screenshot(
                project_id,
                current_user.username,
                png,
                width=payload.width,
                height=payload.height,
            )
        except ValueError as exc:
            _release_waiter(request_id)
            return {"ok": False, "error": str(exc)}

        _release_waiter(request_id)
        return {"ok": True, **info}

    @router.get("/console/{owner_username}/{slug}/screenshot")
    async def get_app_screenshot(
        owner_username: str,
        slug: str,
        current_user: UserAuthDetails = Depends(get_current_active_user),
    ):
        """Return the caller's latest screenshot PNG (or 404 when none)."""
        project_id, _discussion = _authorize_project(owner_username, slug, current_user)
        entry = read_screenshot(project_id, current_user.username)
        if not entry:
            raise HTTPException(status_code=404, detail="No screenshot captured yet.")
        return Response(content=entry["png"], media_type="image/png")

    @router.delete("/console/{owner_username}/{slug}/screenshot")
    async def clear_app_screenshot(
        owner_username: str,
        slug: str,
        current_user: UserAuthDetails = Depends(get_current_active_user),
    ):
        project_id, _discussion = _authorize_project(owner_username, slug, current_user)
        removed = clear_screenshot(project_id, current_user.username)
        return {"ok": True, "removed": removed}


def _release_waiter(request_id: str) -> None:
    if not request_id:
        return
    with _lock:
        waiter = _waiters.get(request_id)
    if waiter is not None:
        waiter.set()
