
"""
backend/resource_coordination.py

Host-side bridge over ``lollms_client.lollms_resource_manager``.

Purpose
-------
lollms_client's ``ResourceManager`` is a process-wide, release-only coordination
singleton. Every binding that inherits ``LollmsBaseBinding`` auto-registers
under its ``binding_name`` (e.g. ``llama_cpp_server``, ``bark``, ``whisper``),
but the manager itself **never loads** anything — the host app decides *when*
to ask idle peers to release before triggering a new (heavyweight) build.

This module gives the Simplified LoLLMs backend a small, safe, dependency-
tolerant façade so client-build code can proactively request VRAM/RAM without
ever risking an import error on hosts running an older lollms_client that
does not ship ``lollms_resource_manager``.

Guarantees
----------
- **Never raises.** Every public function degrades to a no-op / falsy return
  if the resource manager is unavailable or a holder misbehaves.
- **Lazy import.** The lollms_client import happens on first use, not at
  module import time, so importing this module is always cheap and safe.
- **Release-only.** We call ``ensure_capacity`` / ``mark_used`` / ``snapshot`` /
  ``gpu_memory`` — never any loader.

Public API
----------
- ``is_available() -> bool``
- ``request_capacity(requesting_name, needed_bytes=0, idle_grace_s=0.0,
                     allow_llm_release=False) -> bool``
- ``mark_used(name) -> None``
- ``snapshot() -> list[dict]``
- ``gpu_memory() -> dict | None``
"""

from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)

# ── Lazy manager resolution (single probe, cached forever after) ────────────
_MANAGER_PROBED = False
_CACHED_MANAGER: Any = None


def _get_manager() -> Any:
    """Return the process-wide ``ResourceManager`` singleton or ``None``.

    Probes the lollms_client import once; subsequent calls return the cached
    manager (or ``None`` if unavailable). Never raises.
    """
    global _MANAGER_PROBED, _CACHED_MANAGER
    if _MANAGER_PROBED:
        return _CACHED_MANAGER
    _MANAGER_PROBED = True
    try:
        from lollms_client.lollms_resource_manager import get_resource_manager

        _CACHED_MANAGER = get_resource_manager()
        if _CACHED_MANAGER is None:
            logger.debug("[resource_coordination] manager returned None; coordination disabled.")
    except Exception as exc:  # ImportError, AttributeError, runtime failure…
        _CACHED_MANAGER = None
        logger.debug(f"[resource_coordination] resource manager unavailable: {exc}")
    return _CACHED_MANAGER


def is_available() -> bool:
    """True iff a live ResourceManager is importable in this process."""
    return _get_manager() is not None


def request_capacity(
    requesting_name: str,
    needed_bytes: int = 0,
    idle_grace_s: float = 0.0,
    allow_llm_release: bool = False,
) -> bool:
    """Ask idle peers to release before the caller loads a model.

    The caller's own registration (``requesting_name``) is never released.
    Returns ``True`` iff at least one peer released resources. Never raises.
    """
    mgr = _get_manager()
    if mgr is None or not requesting_name:
        return False
    try:
        freed = mgr.ensure_capacity(
            requesting_name=requesting_name,
            needed_bytes=int(max(0, needed_bytes)),
            idle_grace_s=float(max(0.0, idle_grace_s)),
            allow_llm_release=bool(allow_llm_release),
        )
        if freed:
            logger.debug(
                f"[resource_coordination] released idle peers to make room for '{requesting_name}'."
            )
        return bool(freed)
    except Exception as exc:
        logger.debug(f"[resource_coordination] ensure_capacity('{requesting_name}') failed: {exc}")
        return False


def mark_used(name: str) -> None:
    """Refresh the idle timer for a registered holder. Call after each use."""
    mgr = _get_manager()
    if mgr is None or not name:
        return
    try:
        mgr.mark_used(name)
    except Exception as exc:
        logger.debug(f"[resource_coordination] mark_used('{name}') failed: {exc}")


def snapshot() -> List[Dict[str, Any]]:
    """Return the diagnostic snapshot as a plain list of dicts ([] if unavailable)."""
    mgr = _get_manager()
    if mgr is None:
        return []
    try:
        return list(mgr.snapshot())
    except Exception as exc:
        logger.debug(f"[resource_coordination] snapshot() failed: {exc}")
        return []


def gpu_memory() -> Optional[Dict[str, int]]:
    """Return ``{free, total, used}`` bytes (or ``None``). Never raises."""
    mgr = _get_manager()
    if mgr is None:
        return None
    try:
        return mgr.gpu_memory()
    except Exception as exc:
        logger.debug(f"[resource_coordination] gpu_memory() failed: {exc}")
        return None
