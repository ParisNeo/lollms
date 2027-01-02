
"""Interaction bridge: let the Apps companion DRIVE the running preview.

The screenshot module already proves the shape: the backend emits a WebSocket
request carrying a ``request_id``, the browser performs the work against the
same-origin preview iframe and POSTs the outcome back, and the waiting tool
call is released. This module reuses that exact round-trip for *commands*:

    click(selector) | type(selector, text) | select(selector, value)
    key(key)        | eval(script)          | wait_for(selector, timeout_ms)
    snapshot()      | scroll(selector)      | hover(selector)

With it the companion can functionally test an app — press the button, then
read the console and take a screenshot to see what actually happened — instead
of only inferring behaviour from the source.

The browser side lives in ``AppsWorkspace.vue`` (``onPreviewInteractRequest``).
"""

from __future__ import annotations

import threading
import uuid
from typing import Any, Dict, Optional

from pydantic import BaseModel

# Actions the browser executor understands. Anything else is refused.
ALLOWED_ACTIONS = frozenset({
    "click",
    "type",
    "select",
    "key",
    "hover",
    "scroll",
    "wait_for",
    "snapshot",
    "eval",
})

INTERACT_WAIT_SECONDS = 12.0

_lock = threading.Lock()
_waiters: Dict[str, threading.Event] = {}
_results: Dict[str, Dict[str, Any]] = {}


class InteractRequest(BaseModel):
    """One command for the browser-side preview executor."""

    action: str = "snapshot"
    selector: str = ""
    text: str = ""
    value: str = ""
    key: str = ""
    script: str = ""
    timeout_ms: int = 3000


class InteractPayload(BaseModel):
    """Browser -> server outcome of a command."""

    ok: bool = False
    result: Dict[str, Any] = {}
    error: str = ""


def _release(request_id: str) -> None:
    if not request_id:
        return
    with _lock:
        waiter = _waiters.get(request_id)
    if waiter is not None:
        waiter.set()


def request_viewer_interaction(
    *,
    user_id: object,
    discussion_id: str,
    owner: str,
    slug: str,
    action: str,
    selector: str = "",
    text: str = "",
    value: str = "",
    key: str = "",
    script: str = "",
    timeout_ms: int = 3000,
    timeout: float = INTERACT_WAIT_SECONDS,
) -> Dict[str, Any]:
    """Ask the viewer's browser to run one command on the preview and wait.

    Blocks until the browser answers or ``timeout`` elapses. Returns
    ``{ok, result, error}``.
    """
    from backend.ws_manager import manager

    if action not in ALLOWED_ACTIONS:
        return {"ok": False, "result": {}, "error": f"Unknown action '{action}'."}

    request_id = uuid.uuid4().hex
    event = threading.Event()
    with _lock:
        _waiters[request_id] = event

    delivered = False
    try:
        manager.send_personal_message_sync(
            {
                "type": "apps_preview_interact_request",
                "data": {
                    "request_id": request_id,
                    "discussion_id": discussion_id,
                    "owner": owner,
                    "slug": slug,
                    "action": action,
                    "selector": selector,
                    "text": text,
                    "value": value,
                    "key": key,
                    "script": script,
                    "timeout_ms": int(timeout_ms or 3000),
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
            "ok": False,
            "result": {},
            "error": (
                "The interaction request could not be delivered (the Apps Studio "
                "tab may not be open)."
            ),
        }

    try:
        wait_for = max(0.5, min(float(timeout or INTERACT_WAIT_SECONDS), 20.0))
    except (TypeError, ValueError):
        wait_for = INTERACT_WAIT_SECONDS
    event.wait(wait_for)

    with _lock:
        _waiters.pop(request_id, None)
        completed = _results.pop(request_id, None)

    if completed is None:
        return {
            "ok": False,
            "result": {},
            "error": (
                "The preview did not answer the interaction request in time. "
                "Make sure the app preview is open and visible, then retry."
            ),
        }
    return completed


def store_interaction_result(request_id: str, ok: bool, result: Dict[str, Any], error: str) -> None:
    """Record a browser outcome and release the waiting tool call."""
    if request_id:
        with _lock:
            _results[request_id] = {"ok": bool(ok), "result": result or {}, "error": error or ""}
    _release(request_id)


def build_app_interact_router(router) -> None:
    """Register the interaction endpoint beside the screenshot endpoints."""
    from backend.routers.discussion.artefacts import _resolve_asset_user
    from fastapi import Depends, HTTPException, Query

    def _authorize(owner_username: str, slug: str, current_user):
        from backend.routers.apps_studio import _load_project_for_any_user, _resolve_served_app

        project_id = _resolve_served_app(owner_username, slug)
        _load_project_for_any_user(project_id, current_user)
        return project_id

    @router.post("/console/{owner_username}/{slug}/interact")
    async def report_app_interaction(
        owner_username: str,
        slug: str,
        payload: InteractPayload,
        request_id: str = Query(default="", alias="request_id"),
        current_user=Depends(_resolve_asset_user),
    ):
        """Receive the browser's outcome of a companion-driven interaction."""
        try:
            _authorize(owner_username, slug, current_user)
        except HTTPException:
            raise
        except Exception:
            raise HTTPException(status_code=404, detail="App project not found.")

        store_interaction_result(request_id, payload.ok, payload.result, payload.error)
        return {"ok": True}
