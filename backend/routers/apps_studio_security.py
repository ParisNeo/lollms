
# backend/routers/apps_studio_security.py
"""
Abuse-protection layer for Apps Studio runtime endpoints.

Generated apps are untrusted browser code. They legitimately call two backend
surfaces — the data service (``apps_studio_data``) and the platform powers
(``apps_studio_powers``) — authenticated by the path-scoped ``access_token``
cookie. This module adds the guardrails those surfaces need so an app (or a
hostile app written by the builder) cannot be turned into a cheap way to burn a
viewer's model quota, hammer the server, or mask abuse:

* **Per-viewer rate limiting** on every expensive power call and on data
  writes/reads, independent of the platform-wide gateway limiter.
* **Per-app quota counters** for the genuinely costly powers (text, image,
  video, music), stored in project metadata so they survive restarts and are
  visible to the owner.
* **A bounded audit ring** of app-originated calls, so an admin can see what an
  app has been invoking.
* **Cookie hardening** flags for the serve endpoint.

Design constraints
------------------
* Dependency-free and import-safe: host modules import this inside endpoint
  bodies, so this file must not import ``apps_studio`` at module load.
* Counters are in-memory (ephemeral abuse data, like the console ring) or small
  metadata counters (durable quotas). Nothing here raises unless the caller is
  over a limit.
* All limits are conservative defaults, overridable via settings keys
  (``apps_studio_*``) so an operator can tune without a code change.
"""

import threading
import time
from collections import OrderedDict, deque
from typing import Any, Deque, Dict, Optional, Tuple

from fastapi import HTTPException

__all__ = [
    "enforce_power_rate_limit",
    "enforce_data_rate_limit",
    "record_power_usage",
    "power_usage_for_app",
    "audit_app_event",
    "recent_audit_events",
    "app_cookie_flags",
]


# --------------------------------------------------------------------------- #
# Tunables (settings-overridable)
# --------------------------------------------------------------------------- #
def _setting(key: str, default: Any) -> Any:
    try:
        from backend.settings import settings  # local import: avoid import cycles
        value = settings.get(key, default)
        return default if value is None else value
    except Exception:
        return default


def _limit(name: str, default: int) -> int:
    try:
        return int(_setting(name, default))
    except (TypeError, ValueError):
        return default


# --------------------------------------------------------------------------- #
# Sliding-window rate limiter (per viewer per bucket)
# --------------------------------------------------------------------------- #
_lock = threading.Lock()
_windows: "OrderedDict[Tuple[str, str], Deque[float]]" = OrderedDict()
_MAX_KEYS = 4096


def _check_window(key: Tuple[str, str], max_requests: int, window_seconds: int) -> bool:
    """Record a hit if under the limit; return True when allowed."""
    now = time.monotonic()
    with _lock:
        bucket = _windows.get(key)
        if bucket is None:
            bucket = deque()
            _windows[key] = bucket
            while len(_windows) > _MAX_KEYS:
                _windows.popitem(last=False)
        else:
            _windows.move_to_end(key)
        # Drop timestamps outside the window.
        cutoff = now - window_seconds
        while bucket and bucket[0] < cutoff:
            bucket.popleft()
        if len(bucket) >= max_requests:
            return False
        bucket.append(now)
        return True


# Per-power request budgets. These are request-count limits, deliberately
# separate from the token/size caps each endpoint already enforces.
_POWER_REQUEST_LIMITS: Dict[str, Tuple[int, int]] = {
    # power: (max_requests, window_seconds)
    "text": (60, 60),
    "image": (12, 60),
    "video": (3, 300),
    "music": (3, 300),
    "speech": (30, 60),
    "transcribe": (20, 60),
    "rag": (40, 60),
}


def enforce_power_rate_limit(viewer: str, owner: str, slug: str, power: str) -> None:
    """Raise 429 when this viewer has exhausted the request budget for `power`."""
    max_requests, window = _POWER_REQUEST_LIMITS.get(power, (30, 60))
    max_requests = _limit(f"apps_studio_power_{power}_max_requests", max_requests)
    window = _limit(f"apps_studio_power_{power}_window_seconds", window)
    key = (f"{viewer}:{owner}/{slug}", f"power:{power}")
    if not _check_window(key, max(1, max_requests), max(1, window)):
        raise HTTPException(
            status_code=429,
            detail=(
                f"Rate limit reached for the '{power}' power of this app "
                f"({max_requests} per {window}s). Wait and try again."
            ),
        )


def enforce_data_rate_limit(viewer: str, owner: str, slug: str, kind: str = "read") -> None:
    """Raise 429 when this viewer is hammering the app's data service."""
    defaults = {"read": (120, 60), "write": (60, 60), "query": (30, 60), "realtime": (240, 60)}
    max_requests, window = defaults.get(kind, (120, 60))
    max_requests = _limit(f"apps_studio_data_{kind}_max_requests", max_requests)
    window = _limit(f"apps_studio_data_{kind}_window_seconds", window)
    key = (f"{viewer}:{owner}/{slug}", f"data:{kind}")
    if not _check_window(key, max(1, max_requests), max(1, window)):
        raise HTTPException(
            status_code=429,
            detail=(
                f"Rate limit reached for this app's data service ({kind}: "
                f"{max_requests} per {window}s). Slow down and retry."
            ),
        )


# --------------------------------------------------------------------------- #
# Durable per-app quota counters (stored in project metadata)
# --------------------------------------------------------------------------- #
# Only the genuinely expensive powers are metered. Text is metered in calls,
# image/video/music in calls, because the endpoint already caps size/tokens.
_USAGE_META_KEY = "app_power_usage"
_QUOTA_DEFAULTS = {
    "text": 2000,
    "image": 300,
    "video": 40,
    "music": 40,
    "speech": 1000,
    "transcribe": 500,
    "rag": 2000,
}


def power_usage_for_app(discussion) -> Dict[str, int]:
    """The stored per-power call counts for an app (read-only copy)."""
    try:
        meta = discussion.metadata or {}
        stored = meta.get(_USAGE_META_KEY)
        return dict(stored) if isinstance(stored, dict) else {}
    except Exception:
        return {}


def record_power_usage(discussion, power: str) -> Dict[str, int]:
    """
    Increment the durable call counter for `power` and enforce its lifetime quota.

    Returns the updated counts. Raises 429 when the app has exhausted its quota
    for this power, so a runaway app cannot burn unbounded model spend.
    """
    counts = power_usage_for_app(discussion)
    quota = _limit(f"apps_studio_{power}_quota", _QUOTA_DEFAULTS.get(power, 1000))
    current = int(counts.get(power, 0) or 0)
    if current >= quota:
        raise HTTPException(
            status_code=429,
            detail=(
                f"This app reached its quota for the '{power}' power "
                f"({quota} calls). Raise it in the app's Design tab or contact "
                f"an administrator."
            ),
        )
    counts[power] = current + 1
    try:
        discussion.set_metadata_item(_USAGE_META_KEY, counts)
        discussion.commit()
    except Exception:
        # A metadata write failure must not fail the generation call itself;
        # the in-memory rate limiter still bounds the burst.
        pass
    return counts


# --------------------------------------------------------------------------- #
# Bounded audit ring (what did an app invoke recently?)
# --------------------------------------------------------------------------- #
_audit_lock = threading.Lock()
_audit_events: Deque[Dict[str, Any]] = deque(maxlen=500)


def audit_app_event(action: str, viewer: str, owner: str, slug: str, detail: Optional[str] = None) -> None:
    """Append one app-originated call to the bounded audit ring."""
    try:
        with _audit_lock:
            _audit_events.append({
                "at": time.time(),
                "action": action,
                "viewer": viewer,
                "app": f"{owner}/{slug}",
                "detail": (detail or "")[:200],
            })
    except Exception:
        pass


def recent_audit_events(limit: int = 100) -> list:
    """Newest audit events, oldest-first, capped."""
    cap = max(1, min(int(limit or 100), _audit_events.maxlen or 500))
    with _audit_lock:
        return list(_audit_events)[-cap:]


# --------------------------------------------------------------------------- #
# Cookie hardening flags for the serve endpoint
# --------------------------------------------------------------------------- #
def app_cookie_flags(request) -> Dict[str, Any]:
    """
    Cookie attributes for the path-scoped ``access_token`` minted by ``serve``.

    Kept short-lived (20 minutes) and marked ``secure`` whenever the request is
    HTTPS, so a leaked cookie has a small blast radius and never crosses plain
    HTTP. ``SameSite=Lax`` still lets the app iframe send it on its own fetches.
    """
    try:
        is_https = bool(request) and (
            request.url.scheme == "https"
            or str(request.headers.get("x-forwarded-proto", "")).lower() == "https"
        )
    except Exception:
        is_https = False
    return {
        "max_age": 1200,
        "httponly": True,
        "samesite": "lax",
        "secure": is_https,
        "path": "/api/apps-studio/",
    }
