
"""Read-side enrichment of the context status payload with loaded artefact mass.

``lollms_client.LollmsDiscussion.get_context_status()`` already reports active
artefacts in ``zones["artefacts"]`` (using each artefact's cached, tokenizer-
derived ``token_count``). This module therefore does NOT estimate artefact
tokens itself — doing so double-counted the same content.

It exists only as a defensive pass-through: if the status payload lacks an
``artefacts`` zone while the discussion does carry active artefacts, it flags
the discrepancy for logging rather than inventing a number. Real accounting is
owned by lollms_client.
"""

from typing import Any, Dict, Optional

from ascii_colors import ASCIIColors, trace_exception

ARTEFACT_ZONE_NAME = "artefacts"
ZONE_DETAIL_KEYS = ("content", "tokens", "breakdown", "message_count")


def normalize_zone(zone: Any) -> Any:
    if isinstance(zone, int) and not isinstance(zone, bool):
        return {"tokens": zone}
    if isinstance(zone, dict) or not hasattr(zone, "tokens"):
        return zone
    return {key: getattr(zone, key) for key in ZONE_DETAIL_KEYS if hasattr(zone, key)}


def normalize_status_to_dict(status: Any) -> Optional[Dict[str, Any]]:
    if isinstance(status, dict):
        return dict(status)
    if hasattr(status, "max_tokens"):
        return {
            key: getattr(status, key)
            for key in ("current_tokens", "max_tokens", "zones", "breakdown")
            if hasattr(status, key)
        }
    return None


def inject_loaded_artefact_tokens(status: Any, discussion: Any) -> Any:
    """Return the status unchanged; lollms_client owns artefact accounting.

    Retained for backwards compatibility with callers that still import it.
    If the library omitted the artefacts zone but the discussion has loaded
    artefacts, we log a warning so the discrepancy is visible instead of being
    silently masked by a hand-rolled estimate.
    """
    try:
        normalized = normalize_status_to_dict(status)
        if normalized is None:
            return status
        zones = normalized.get("zones")
        if isinstance(zones, dict) and ARTEFACT_ZONE_NAME in zones:
            return status
        artefacts_manager = getattr(discussion, "artefacts", None)
        has_active = False
        if artefacts_manager is not None and hasattr(artefacts_manager, "list"):
            try:
                has_active = bool(artefacts_manager.list(active_only=True))
            except Exception as e:
                trace_exception(e)
        if has_active:
            ASCIIColors.yellow(
                "[artefact_context] get_context_status() omitted the artefacts "
                "zone despite active artefacts; not synthesising a count."
            )
        return status
    except Exception as e:
        trace_exception(e)
        return status
