
"""Process-role election and local-model load gating.

``uvicorn --workers N`` spawns N independent interpreters that each import
``main:app``.  Every one of them would otherwise instantiate its own
``LollmsClient`` and (for local bindings) start a private model server —
e.g. the whisper STT server — pinning hundreds of MB of VRAM per worker.

Two mechanisms keep exactly one process owning local servers:

1. **Role election** (`is_owner`) — a cross-process file lock elects a single
   "owner" process.  Only the owner is allowed to create local servers.
2. **Load gate** (`apply_load_gate`) — when a non-owner constructs a client,
   every ``load_*`` flag is forced to ``False`` so the heavy modality is never
   instantiated there.  Those workers instead reach the owner's shared server,
   which the bindings advertise through their shared-server discovery.

The gate is intentionally conservative: it only *removes* capability (it never
enables loading), so a missed gate can only cost a feature, never allocate
memory.
"""

from __future__ import annotations

import os
import tempfile
import threading
from typing import Any, Dict

#: Environment variable holding an explicit role override.
#: Values: ``"owner"`` or ``"worker"``.  Auto-elected when unset.
ROLE_ENV = "LOLLMS_PROCESS_ROLE"

#: ``load_*`` keys that build a local model server when truthy.
GATED_LOAD_KEYS = (
    "load_llm",
    "load_tti",
    "load_tts",
    "load_stt",
    "load_ttv",
    "load_ttm",
)

_lock_guard = threading.Lock()
_owner_handle = None
_owner_result = None


def _lock_path() -> str:
    """Path of the cross-process election lock file."""
    override = os.getenv("LOLLMS_ROLE_LOCK_PATH")
    if override:
        return override
    return os.path.join(tempfile.gettempdir(), "lollms_owner.lock")


def _try_acquire_lock(path: str):
    """Best-effort non-blocking exclusive lock. Returns a handle or None."""
    try:
        handle = open(path, "a+")
    except OSError:
        return None
    try:
        if os.name == "nt":  # pragma: no cover - Windows
            import msvcrt

            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        return handle
    except OSError:
        handle.close()
        return None


def _elect_owner() -> bool:
    """Elect (at most) one owner process, caching the result for the process."""
    global _owner_handle, _owner_result
    with _lock_guard:
        if _owner_result is not None:
            return _owner_result

        override = os.getenv(ROLE_ENV, "").strip().lower()
        if override == "owner":
            _owner_result = True
            return _owner_result
        if override == "worker":
            _owner_result = False
            return _owner_result

        # The lock file is created inside the temp dir. Under ``spawn`` the
        # parent may be the service user, so a permission error here simply
        # means "we could not prove we are the owner" -> behave as a worker.
        path = _lock_path()
        _owner_handle = _try_acquire_lock(path)
        _owner_result = _owner_handle is not None
        return _owner_result


def is_owner() -> bool:
    """True when this process owns local model servers."""
    return _elect_owner()


def reset_owner_state() -> None:
    """Release the election result (used by tests)."""
    global _owner_handle, _owner_result
    with _lock_guard:
        if _owner_handle is not None:
            try:
                _owner_handle.close()
            except OSError:
                pass
        _owner_handle = None
        _owner_result = None


def apply_load_gate(params: Dict[str, Any]) -> Dict[str, Any]:
    """Force every ``load_*`` flag off unless this process is the owner.

    Never enables anything — a non-owner can only lose capabilities.
    """
    if is_owner():
        return params
    gated = dict(params)
    for key in GATED_LOAD_KEYS:
        gated[key] = False
    return gated
