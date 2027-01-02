
# backend/routers/apps_studio_console.py
"""
Runtime console capture for Apps Studio.

An app runs inside an iframe in the viewer's browser. When it throws, the
failure is invisible to the assistant that wrote it: the assistant can read the
source but never the runtime error, so it debugs blind.

This module closes that loop.

The served document is instrumented by ``backend.routers.apps_studio
._inject_console_bridge`` with a small bridge that hooks ``console.error`` /
``console.warn``, ``window.onerror``, ``unhandledrejection`` and failed
``fetch`` / XHR requests, then POSTs a bounded batch to
``/api/apps-studio/console/<owner>/<slug>/report``.

Entries live in a per-``(project, viewer)`` ring buffer in memory. Console noise
is ephemeral debugging data, never application state, so it must not touch the
database and must not survive a restart.

The companion reads the buffer through the ``read_app_console`` tool mounted in
``backend.generation.llm`` for app projects only.

Registration follows the ``build_app_*_router`` convention used by the sibling
modules, and the host's helpers are imported lazily inside endpoint bodies
because ``backend.routers.apps_studio`` imports this module before defining them.
"""

import threading
import time
from collections import OrderedDict, deque
from datetime import datetime, timezone
from typing import Any, Deque, Dict, Iterable, List, Optional, Tuple

from ascii_colors import ASCIIColors, trace_exception
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from backend.models import UserAuthDetails
from backend.session import get_current_active_user

__all__ = [
    "build_app_console_router",
    "console_bridge_script",
    "record_console_entries",
    "read_console_entries",
    "clear_console_entries",
    "describe_for_agent",
]

# --------------------------------------------------------------------------- #
# Bounds
#
# Console data is untrusted browser input. Every dimension is capped so a hostile
# or runaway app cannot exhaust server memory: at most MAX_PROJECTS live buffers,
# MAX_ENTRIES_PER_VIEWER entries each, and clipped strings per entry.
# --------------------------------------------------------------------------- #
MAX_PROJECTS = 256
MAX_ENTRIES_PER_VIEWER = 200
MAX_MESSAGE_CHARS = 4000
MAX_STACK_CHARS = 6000
MAX_SOURCE_CHARS = 300
MAX_ENTRIES_PER_REPORT = 30

_LEVEL_RANK = {"error": 3, "warn": 2, "info": 1, "log": 0}
_ACCEPTED_LEVELS = set(_LEVEL_RANK)


# --------------------------------------------------------------------------- #
# Ring buffers
# --------------------------------------------------------------------------- #
_lock = threading.Lock()
_buffers: "OrderedDict[Tuple[str, str], Deque[Dict[str, Any]]]" = OrderedDict()
_sequence = 0


_CLIP_SUFFIX = " [truncated]"


def _clip(value: Any, limit: int) -> str:
    """Coerce to text and cap its length, keeping the result within ``limit``."""
    text = "" if value is None else str(value)
    if len(text) <= limit:
        return text
    # Reserve room for the marker so the returned string never exceeds `limit`.
    keep = max(0, limit - len(_CLIP_SUFFIX))
    return text[:keep] + _CLIP_SUFFIX


def _normalize_level(value: Any) -> str:
    level = str(value or "").strip().lower()
    return level if level in _ACCEPTED_LEVELS else "error"


def _coerce_int(value: Any, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _coerce_entry(raw: Any, *, viewer: str) -> Optional[Dict[str, Any]]:
    """Normalize one browser-reported entry, or return None when unusable."""
    if not isinstance(raw, dict):
        return None
    message = _clip(raw.get("message"), MAX_MESSAGE_CHARS)
    if not message.strip():
        return None
    return {
        "level": _normalize_level(raw.get("level")),
        "kind": _clip(raw.get("kind") or "console", 40),
        "message": message,
        "source": _clip(raw.get("source"), MAX_SOURCE_CHARS),
        "line": _coerce_int(raw.get("line")),
        "col": _coerce_int(raw.get("col")),
        "stack": _clip(raw.get("stack"), MAX_STACK_CHARS),
        "count": max(1, _coerce_int(raw.get("count"), 1)),
        "viewer": viewer,
    }


def _buffer_for(project_id: str, viewer: str, *, create: bool) -> Optional[Deque[Dict[str, Any]]]:
    """Fetch (or lazily create) the buffer for one viewer of one project."""
    key = (str(project_id), str(viewer or ""))
    with _lock:
        buffer = _buffers.get(key)
        if buffer is None:
            if not create:
                return None
            buffer = deque(maxlen=MAX_ENTRIES_PER_VIEWER)
            _buffers[key] = buffer
            # Evict the least recently used project/viewer pairs, never the live one.
            while len(_buffers) > MAX_PROJECTS:
                _buffers.popitem(last=False)
        else:
            _buffers.move_to_end(key)
        return buffer


# --------------------------------------------------------------------------- #
# Public buffer API (also used by the companion tool)
# --------------------------------------------------------------------------- #
def record_console_entries(project_id: str, viewer: str, entries: Iterable[Any]) -> int:
    """Append browser-reported entries to the viewer's buffer. Returns the count stored."""
    global _sequence
    prepared: List[Dict[str, Any]] = []
    for raw in entries or []:
        if len(prepared) >= MAX_ENTRIES_PER_REPORT:
            break
        entry = _coerce_entry(raw, viewer=viewer)
        if entry is not None:
            prepared.append(entry)
    if not prepared:
        return 0

    buffer = _buffer_for(project_id, viewer, create=True)
    if buffer is None:
        return 0

    stamp = datetime.now(timezone.utc).isoformat()
    with _lock:
        for entry in prepared:
            _sequence += 1
            entry["seq"] = _sequence
            entry["at"] = stamp
            buffer.append(entry)
    return len(prepared)


def read_console_entries(
    project_id: str,
    viewer: str,
    *,
    level: str = "error",
    limit: int = 40,
) -> List[Dict[str, Any]]:
    """Return the newest entries at or above ``level``, oldest first."""
    threshold = _LEVEL_RANK.get(_normalize_level(level), _LEVEL_RANK["error"])
    try:
        cap = max(1, min(int(limit), MAX_ENTRIES_PER_VIEWER))
    except (TypeError, ValueError):
        cap = 40

    buffer = _buffer_for(project_id, viewer, create=False)
    if buffer is None:
        return []
    with _lock:
        snapshot = list(buffer)

    selected = [entry for entry in snapshot if _LEVEL_RANK.get(entry["level"], 3) >= threshold]
    return selected[-cap:]


def clear_console_entries(project_id: str, viewer: str) -> int:
    """Erase the viewer's buffer and return how many entries were dropped."""
    buffer = _buffer_for(project_id, viewer, create=False)
    if buffer is None:
        return 0
    with _lock:
        removed = len(buffer)
        buffer.clear()
    return removed


def describe_for_agent(
    project_id: str,
    viewer: str,
    *,
    level: str = "error",
    limit: int = 40,
    clear: bool = False,
) -> Dict[str, Any]:
    """
    Build the tool result for the companion assistant.

    Returns a compact ``report`` string (what the model actually reads) plus the
    structured ``entries`` so a host UI can render the same data.
    """
    entries = read_console_entries(project_id, viewer, level=level, limit=limit)
    errors = sum(entry.get("count", 1) for entry in entries if entry["level"] == "error")
    warnings = sum(entry.get("count", 1) for entry in entries if entry["level"] == "warn")
    network = sum(
        entry.get("count", 1) for entry in entries if entry.get("kind") == "network"
    )

    if not entries:
        report = (
            "The app console is clean: no JavaScript errors, no uncaught exceptions "
            "and no failed network requests were captured from the running preview."
        )
    else:
        lines = [
            f"[APP CONSOLE: {len(entries)} entrie(s) - {errors} error(s), "
            f"{warnings} warning(s), {network} network failure(s)]",
            "",
        ]
        for index, entry in enumerate(entries, start=1):
            location = entry.get("source") or ""
            if entry.get("line"):
                location = f"{location}:{entry['line']}"
                if entry.get("col"):
                    location = f"{location}:{entry['col']}"
            header = f"{index}. [{entry['level']}/{entry.get('kind', 'console')}]"
            if entry.get("count", 1) > 1:
                header += f" (x{entry['count']})"
            header += f" {entry['message']}"
            if location:
                header += f"  @ {location}"
            lines.append(header)
            stack = entry.get("stack") or ""
            if stack:
                lines.append("   stack:")
                for stack_line in stack.splitlines()[:8]:
                    lines.append(f"     {stack_line}")
        report = "\n".join(lines)

    result: Dict[str, Any] = {
        "success": True,
        "count": len(entries),
        "errors": errors,
        "warnings": warnings,
        "network_failures": network,
        "report": report,
        "entries": entries,
    }
    if clear:
        result["cleared"] = clear_console_entries(project_id, viewer)
    if not entries:
        result["hint"] = (
            "Nothing was captured. Either the app is healthy, or the failing code "
            "runs outside the served document. Reload the preview and retry if the "
            "user still reports a problem."
        )
    return result


# --------------------------------------------------------------------------- #
# Injected browser bridge
# --------------------------------------------------------------------------- #
_BRIDGE_TEMPLATE = """
(function () {
  "use strict";
  if (window.__lollmsConsole) { return; }  // never double-install

  var REPORT_URL = "__REPORT_URL__";
  var MAX_PENDING = 40;
  var MAX_LOCAL = 200;
  var DEDUPE_WINDOW_MS = 15000;
  var FLUSH_DELAY_MS = 900;

  var pending = [];
  var local = [];
  var timer = null;
  var reporting = false;
  var recent = Object.create(null);

  function clip(value, limit) {
    var text = String(value === null || value === undefined ? "" : value);
    if (text.length > limit) { return text.slice(0, limit) + " [truncated]"; }
    return text;
  }

  function stringify(value) {
    if (value instanceof Error) { return value.name + ": " + value.message; }
    if (typeof value === "string") { return value; }
    if (value === null || value === undefined) { return String(value); }
    if (typeof value === "object") {
      try { return JSON.stringify(value); }
      catch (error) { return Object.prototype.toString.call(value); }
    }
    return String(value);
  }

  function push(entry) {
    if (reporting) { return; }  // never report our own reporting
    var item = {
      level: entry.level || "error",
      kind: entry.kind || "console",
      message: clip(entry.message, 4000),
      source: clip(entry.source || "", 300),
      line: entry.line || 0,
      col: entry.col || 0,
      stack: clip(entry.stack || "", 6000)
    };
    if (!item.message) { return; }

    // Collapse repeats inside the dedupe window into one counted entry, so a
    // render loop that throws 5000 times does not flood the buffer.
    var key = item.level + "|" + item.kind + "|" + item.message.slice(0, 200);
    if (recent[key]) {
      recent[key].count = (recent[key].count || 1) + 1;
      return;
    }
    recent[key] = item;
    item.count = 1;

    local.push(item);
    if (local.length > MAX_LOCAL) { local.shift(); }

    pending.push(item);
    if (pending.length > MAX_PENDING) { pending.shift(); }
    if (timer === null) { timer = setTimeout(flush, FLUSH_DELAY_MS); }
  }

  function flush() {
    timer = null;
    if (reporting || pending.length === 0) { return; }
    var batch = pending.slice(0, 30);
    pending = [];
    reporting = true;
    try {
      fetch(REPORT_URL, {
        method: "POST",
        credentials: "include",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ entries: batch })
      }).catch(function () {
        /* the platform may be unreachable; the buffer is best-effort */
      }).then(function () {
        reporting = false;
      });
    } catch (error) {
      reporting = false;
    }
    setTimeout(function () { recent = Object.create(null); }, DEDUPE_WINDOW_MS);
  }

  // -- console.error / console.warn -----------------------------------------
  ["error", "warn"].forEach(function (level) {
    var original = console[level];
    if (typeof original !== "function") { return; }
    console[level] = function () {
      try {
        var parts = [];
        for (var i = 0; i < arguments.length; i += 1) {
          parts.push(stringify(arguments[i]));
        }
        push({ level: level, kind: "console", message: parts.join(" ") });
      } catch (ignored) { /* capture must never break the app */ }
      return original.apply(console, arguments);
    };
  });

  // -- uncaught exceptions and failed sub-resources --------------------------
  window.addEventListener("error", function (event) {
    try {
      var target = event && event.target;
      if (target && target !== window && (target.src || target.href)) {
        var url = target.src || target.href;
        push({
          level: "error",
          kind: "resource",
          message: "Failed to load resource: " + url,
          source: url
        });
        return;
      }
      push({
        level: "error",
        kind: "exception",
        message: (event && event.message) || "Uncaught error",
        source: (event && event.filename) || "",
        line: (event && event.lineno) || 0,
        col: (event && event.colno) || 0,
        stack: event && event.error && event.error.stack ? event.error.stack : ""
      });
    } catch (ignored) { /* never break the app */ }
  }, true);

  // -- unhandled promise rejections -----------------------------------------
  window.addEventListener("unhandledrejection", function (event) {
    try {
      var reason = event ? event.reason : null;
      push({
        level: "error",
        kind: "rejection",
        message: "Unhandled promise rejection: " + stringify(reason),
        stack: reason && reason.stack ? reason.stack : ""
      });
    } catch (ignored) { /* never break the app */ }
  });

  // -- failed fetch / XHR requests ------------------------------------------
  if (window.fetch) {
    var nativeFetch = window.fetch;
    window.fetch = function (input, init) {
      var url = "";
      try {
        url = typeof input === "string" ? input : (input && input.url) || "";
      } catch (ignored) { url = ""; }
      var isReport = url.indexOf("/console/") !== -1;
      return nativeFetch.apply(this, arguments).then(function (response) {
        if (!isReport && !response.ok) {
          push({
            level: "error",
            kind: "network",
            message: "HTTP " + response.status + " " + (response.statusText || "") +
                     " for " + url,
            source: url
          });
        }
        return response;
      }, function (error) {
        if (!isReport) {
          push({
            level: "error",
            kind: "network",
            message: "Network failure for " + (url || "(unknown)") + ": " + stringify(error),
            source: url,
            stack: error && error.stack ? error.stack : ""
          });
        }
        throw error;
      });
    };
  }

  if (window.XMLHttpRequest) {
    var nativeOpen = XMLHttpRequest.prototype.open;
    var nativeSend = XMLHttpRequest.prototype.send;
    XMLHttpRequest.prototype.open = function (method, url) {
      try { this.__lollmsUrl = String(url); } catch (ignored) { /* noop */ }
      return nativeOpen.apply(this, arguments);
    };
    XMLHttpRequest.prototype.send = function () {
      var xhr = this;
      try {
        var url = xhr.__lollmsUrl || "";
        if (url.indexOf("/console/") === -1) {
          xhr.addEventListener("error", function () {
            push({
              level: "error",
              kind: "network",
              message: "Network failure for " + (url || "(unknown)"),
              source: url
            });
          });
          xhr.addEventListener("load", function () {
            if (xhr.status >= 400) {
              push({
                level: "error",
                kind: "network",
                message: "HTTP " + xhr.status + " for " + (url || "(unknown)"),
                source: url
              });
            }
          });
        }
      } catch (ignored) { /* never break the app */ }
      return nativeSend.apply(this, arguments);
    };
  }

  // -- public surface (handy for a host panel or a manual check) ------------
  window.__lollmsConsole = {
    entries: function () { return local.slice(); },
    snapshot: function () {
      return local.map(function (item) {
        return "[" + item.level + "/" + item.kind + "] " + item.message;
      }).join("\\n");
    },
    clear: function () {
      local = [];
      pending = [];
      recent = Object.create(null);
    }
  };
})();
"""


def console_bridge_script(owner: str, slug: str) -> str:
    """Render the browser bridge with this app's report URL baked in."""
    report_url = f"/api/apps-studio/console/{owner}/{slug}/report"
    return _BRIDGE_TEMPLATE.replace("__REPORT_URL__", report_url)


# --------------------------------------------------------------------------- #
# Published-app error forwarding (viewer errors -> developer notification)
# --------------------------------------------------------------------------- #
# A published app is used by people who never open Apps Studio: their runtime
# errors would vanish into a viewer-scoped ring buffer the developer never
# reads. We therefore forward error entries of a *published* app to its owner
# as an actionable notification, throttled per (project, viewer).
_OWNER_NOTIFY_LOCK = threading.Lock()
_OWNER_NOTIFY_AT: Dict[str, float] = {}
OWNER_NOTIFY_THROTTLE_SECONDS = 300.0


def _published_owner_user_id(db: Any, project_id: str, owner_username: str) -> Optional[int]:
    """Numeric id of the owner when ``project_id`` is a PUBLISHED app, else None."""
    try:
        from backend.db.models.service import App as DBApp
        from backend.db.models.user import User as DBUser

        for row in db.query(DBApp).all():
            metadata = getattr(row, "app_metadata", None) or {}
            if not isinstance(metadata, dict):
                continue
            if str(metadata.get("studio_discussion_id") or "") != str(project_id):
                continue
            if not metadata.get("studio_published"):
                continue
            owner = db.query(DBUser).filter(DBUser.username == owner_username).first()
            return int(owner.id) if owner is not None else None
    except Exception as exc:  # pragma: no cover - defensive
        ASCIIColors.warning(f"[apps_studio_console] published-owner lookup failed: {exc}")
    return None


def _notify_published_app_error(
    db: Any,
    project_id: str,
    owner_username: str,
    viewer_username: str,
    entries: Iterable[Any],
) -> bool:
    """Forward viewer-side errors of a published app to the developer.

    Returns True when a notification was pushed. Throttled per (project, viewer)
    so a noisy app cannot flood the owner's notification panel.
    """
    errors = []
    for raw in entries or []:
        entry = _coerce_entry(raw, viewer=viewer_username)
        if entry and entry.get("level") == "error":
            errors.append(entry)
    if not errors:
        return False

    owner_id = _published_owner_user_id(db, project_id, owner_username)
    if owner_id is None:
        return False

    throttle_key = f"{project_id}:{viewer_username}"
    now = time.monotonic()
    with _OWNER_NOTIFY_LOCK:
        last = _OWNER_NOTIFY_AT.get(throttle_key)
        if last is not None and (now - last) < OWNER_NOTIFY_THROTTLE_SECONDS:
            return False
        _OWNER_NOTIFY_AT[throttle_key] = now

    first = errors[0]
    message = str(first.get("message") or "Script error")[:180]
    count = sum(int(e.get("count", 1) or 1) for e in errors)
    summary = (
        f"Published app error reported by {viewer_username}: {message}"
        if count <= 1
        else f"Published app: {count} errors reported by {viewer_username} — {message}"
    )

    try:
        from backend.ws_manager import manager

        manager.send_personal_message_sync(
            {
                "type": "notification",
                "data": {
                    "message": summary,
                    "type": "warning",
                    "duration": 0,
                    "persistent": True,
                    "stableId": f"app-error-{project_id}-{viewer_username}",
                    "action": {
                        "label": "Ask the companion to fix it",
                        "route": f"/apps-studio?app={project_id}",
                    },
                },
            },
            owner_id,
        )
        return True
    except Exception as exc:  # pragma: no cover - defensive
        ASCIIColors.warning(f"[apps_studio_console] could not notify app owner: {exc}")
        return False


# --------------------------------------------------------------------------- #
# HTTP surface
# --------------------------------------------------------------------------- #
class ConsoleReportPayload(BaseModel):
    entries: List[Dict[str, Any]] = []


def build_app_console_router(router: APIRouter) -> None:
    """Register the console endpoints on the Apps Studio router."""
    from backend.routers.discussion.artefacts import _resolve_asset_user

    def _authorize_project(owner_username: str, slug: str, current_user: UserAuthDetails):
        """Resolve owner/slug and verify the caller may *use* this app."""
        from backend.routers.apps_studio import (
            _load_project_for_any_user,
            _resolve_served_app,
        )

        project_id = _resolve_served_app(owner_username, slug)
        discussion = _load_project_for_any_user(project_id, current_user)
        return project_id, discussion

    @router.post("/console/{owner_username}/{slug}/report")
    async def report_app_console(
        owner_username: str,
        slug: str,
        payload: ConsoleReportPayload,
        current_user: UserAuthDetails = Depends(_resolve_asset_user),
    ):
        """
        Receive console batches from a served app document.

        Authenticated through the shared asset resolver: the serve endpoint mints
        a path-scoped ``access_token`` cookie, so a plain ``credentials: include``
        fetch from the app authenticates here exactly like its CSS/JS requests.
        """
        project_id, _discussion = _authorize_project(owner_username, slug, current_user)
        stored = record_console_entries(project_id, current_user.username, payload.entries)

        # A viewer of a PUBLISHED app is not its developer: forward their errors
        # to the owner so the app keeps evolving from real-world feedback.
        if str(current_user.username or "") != str(owner_username or ""):
            try:
                from backend.db.session import SessionLocal

                db = SessionLocal()
                try:
                    _notify_published_app_error(
                        db,
                        project_id,
                        owner_username,
                        current_user.username,
                        payload.entries,
                    )
                finally:
                    db.close()
            except Exception as exc:  # pragma: no cover - defensive
                ASCIIColors.warning(f"[apps_studio_console] error forwarding failed: {exc}")

        return {"ok": True, "stored": stored}

    @router.get("/console/{owner_username}/{slug}")
    async def get_app_console(
        owner_username: str,
        slug: str,
        level: str = "warn",
        limit: int = 100,
        current_user: UserAuthDetails = Depends(get_current_active_user),
    ):
        """The caller's own console buffer for this app (what the companion sees)."""
        try:
            project_id, _discussion = _authorize_project(owner_username, slug, current_user)
        except HTTPException:
            raise
        except Exception as exc:
            trace_exception(exc)
            raise HTTPException(status_code=404, detail="App project not found.")

        capped = max(1, min(int(limit or 100), MAX_ENTRIES_PER_VIEWER))
        entries = read_console_entries(
            project_id, current_user.username, level=level, limit=capped
        )
        return {
            "app": {"owner": owner_username, "slug": slug},
            "viewer": current_user.username,
            "level": level,
            "count": len(entries),
            "errors": sum(e.get("count", 1) for e in entries if e["level"] == "error"),
            "warnings": sum(e.get("count", 1) for e in entries if e["level"] == "warn"),
            "entries": entries,
            "report_url": f"/api/apps-studio/console/{owner_username}/{slug}/report",
        }

    @router.delete("/console/{owner_username}/{slug}")
    async def clear_app_console(
        owner_username: str,
        slug: str,
        current_user: UserAuthDetails = Depends(get_current_active_user),
    ):
        """Drop the caller's console buffer for this app."""
        project_id, _discussion = _authorize_project(owner_username, slug, current_user)
        removed = clear_console_entries(project_id, current_user.username)
        return {"ok": True, "removed": removed}
