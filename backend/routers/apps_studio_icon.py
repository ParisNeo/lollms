
# backend/routers/apps_studio_icon.py
"""
App icon handling for Apps Studio.

An app may carry a single icon shown in the Apps Studio list, the sidebar and
the published "Running Apps" menu. Two formats are accepted:

* ``icon.png`` -- a raster icon, ideally generated through the user's
  text-to-image binding so the model can look at the result and iterate.
* ``icon.svg`` -- a hand-authored vector icon, always available as a fallback
  when no text-to-image binding is configured.

Whichever file exists becomes the app's icon. The studio surfaces it as a data
URI (``settings["icon"]`` and the published registry row's ``icon`` column), so
both the studio card and the sidebar render it without a second request.

Design notes
------------
* Nothing here imports the rest of the package at module level: ``apps_studio``
  imports this module during router assembly, so eager imports would be
  circular -- the same contract every ``apps_studio_*`` helper follows.
* The icon file is written to the app root and registered in
  ``settings["assets"]``, so the existing serve, pruning and export pipelines
  pick it up like any other asset (export ships every root file).
"""

import base64
import re
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

ICON_PNG = "icon.png"
ICON_SVG = "icon.svg"
ICON_FILENAMES = (ICON_PNG, ICON_SVG)

# 512 keeps a crisp icon on HiDPI cards while staying cheap for a TTI engine.
ICON_SIDE = 512

# A hard cap so a pathological SVG can never bloat the project or the data URI.
MAX_ICON_BYTES = 512 * 1024

_MIME_BY_SUFFIX = {
    ".png": "image/png",
    ".svg": "image/svg+xml",
}


# --------------------------------------------------------------------------- #
# Validation helpers
# --------------------------------------------------------------------------- #
def _strip_data_uri(value: str) -> Tuple[str, str]:
    """Split an optional ``data:<mime>;base64,`` prefix into (mime, payload)."""
    text = (value or "").strip()
    match = re.match(r"^data:([^;,]+)(;base64)?,(.*)$", text, re.DOTALL | re.IGNORECASE)
    if not match:
        return "", text
    mime = (match.group(1) or "").strip().lower()
    payload = match.group(3) or ""
    return mime, payload


def validate_svg(svg_text: str) -> str:
    """Return cleaned SVG markup or raise ``ValueError`` if it is not SVG."""
    raw = (svg_text or "").strip()
    if not raw:
        raise ValueError("The SVG is empty.")
    # Tolerate a caller passing the data URI form.
    mime, payload = _strip_data_uri(raw)
    if mime == "image/svg+xml":
        raw = base64.b64decode(payload).decode("utf-8", errors="strict") if "base64" in svg_text[:40] else payload
    if "<svg" not in raw.lower():
        raise ValueError("That does not look like SVG markup (no <svg> element).")
    # Reject scripts: a hand-authored icon has no business executing code in the
    # app's origin, and the icon is served as a first-class document.
    if re.search(r"<\s*script\b", raw, re.IGNORECASE):
        raise ValueError("Scripts are not allowed inside an app icon SVG.")
    if len(raw.encode("utf-8")) > MAX_ICON_BYTES:
        raise ValueError("The SVG icon is too large.")
    return raw


def _sniff_svg(data: bytes) -> bool:
    try:
        return "<svg" in data.decode("utf-8", errors="ignore").lower()
    except Exception:
        return False


# --------------------------------------------------------------------------- #
# Data-URI helpers (what the studio cards and the published row store)
# --------------------------------------------------------------------------- #
def bytes_to_data_uri(data: bytes, suffix: str) -> str:
    mime = _MIME_BY_SUFFIX.get(suffix.lower(), "image/png")
    return f"data:{mime};base64,{base64.b64encode(data).decode('ascii')}"


def _read_icon_file(root: Path, name: str) -> Optional[bytes]:
    try:
        path = (root / name).resolve()
        if not path.is_relative_to(root.resolve()):
            return None
        if path.is_file():
            return path.read_bytes()
    except Exception:
        return None
    return None


def app_icon_data_uri(root: Optional[Path], settings: Optional[Dict[str, Any]] = None) -> Optional[str]:
    """
    The app's icon as a data URI, preferring a real icon file over metadata.

    ``icon.png`` wins over ``icon.svg`` (raster art is usually the richer
    result), then an explicit ``settings["icon"]`` value carried from a zoo
    install or manual upload is used as a last resort.
    """
    if root is not None:
        for name in ICON_FILENAMES:
            data = _read_icon_file(root, name)
            if data:
                return bytes_to_data_uri(data, Path(name).suffix)
    explicit = (settings or {}).get("icon")
    if isinstance(explicit, str) and explicit.strip():
        return explicit.strip()
    return None


# --------------------------------------------------------------------------- #
# Writing the icon into the app
# --------------------------------------------------------------------------- #
def _register_asset(discussion, relative: str) -> None:
    """Ensure ``relative`` is listed in ``settings["assets"]`` (idempotent)."""
    from backend.routers.apps_studio import (
        _bump_files_rev,
        _read_settings,
        _write_settings,
    )

    settings = _read_settings(discussion)
    assets = list(settings.get("assets") or [])
    if relative not in assets:
        assets.append(relative)
        settings["assets"] = assets
        _write_settings(discussion, _bump_files_rev(settings))


def _persist_icon(
    discussion,
    owner: str,
    project_id: str,
    filename: str,
    data: bytes,
) -> Dict[str, Any]:
    """Write one icon file to the app root, set it as the active icon."""
    from backend.routers.apps_studio import (
        _bump_files_rev,
        _ensure_project_workspace,
        _forget_materialized,
        _read_settings,
        _write_settings,
    )

    root = _ensure_project_workspace(owner, discussion, project_id)
    target = (root / filename).resolve()
    if not target.is_relative_to(root.resolve()):
        raise ValueError(f"Icon path escapes the app root: '{filename}'.")

    target.write_bytes(data)

    settings = _read_settings(discussion)
    assets = list(settings.get("assets") or [])
    if filename not in assets:
        assets.append(filename)
    settings["assets"] = assets
    # The active icon data URI is what the studio card and the sidebar render.
    settings["icon"] = bytes_to_data_uri(data, Path(filename).suffix)
    _write_settings(discussion, _bump_files_rev(settings))
    discussion.commit()
    # The icon file just changed: drop the materialisation memo so the next
    # serve cannot be answered from the short trust window with the old icon.
    _forget_materialized(project_id)

    return {
        "path": filename,
        "bytes": len(data),
        "mime": _MIME_BY_SUFFIX.get(Path(filename).suffix.lower(), "image/png"),
    }


def set_app_icon_bytes(
    discussion,
    owner: str,
    project_id: str,
    data: bytes,
) -> Dict[str, Any]:
    """
    Store a raster icon as ``icon.png``. Remove a stale ``icon.svg`` so exactly
    one icon file remains (``icon.png`` always wins when both exist anyway).
    """
    if not data:
        raise ValueError("The image engine returned no icon data.")
    result = _persist_icon(discussion, owner, project_id, ICON_PNG, data)
    _remove_other_icon(discussion, owner, project_id, keep=ICON_PNG)
    return result


def set_app_icon_svg(
    discussion,
    owner: str,
    project_id: str,
    svg_text: str,
) -> Dict[str, Any]:
    """Store a hand-authored icon as ``icon.svg``."""
    cleaned = validate_svg(svg_text)
    result = _persist_icon(
        discussion, owner, project_id, ICON_SVG, cleaned.encode("utf-8")
    )
    _remove_other_icon(discussion, owner, project_id, keep=ICON_SVG)
    return result


def _remove_other_icon(discussion, owner: str, project_id: str, keep: str) -> None:
    """Drop the icon file that lost the format race (best-effort)."""
    from backend.routers.apps_studio import _ensure_project_workspace

    try:
        root = _ensure_project_workspace(owner, discussion, project_id)
        for name in ICON_FILENAMES:
            if name == keep:
                continue
            candidate = (root / name).resolve()
            if candidate.is_file() and candidate.is_relative_to(root.resolve()):
                candidate.unlink()
    except Exception:
        pass


# --------------------------------------------------------------------------- #
# Text-to-image icon generation (companion tool backing)
# --------------------------------------------------------------------------- #
def build_icon_prompt(prompt: str) -> str:
    """Compose an app-icon prompt: subject first, icon constraints after."""
    subject = str(prompt or "").strip() or "a clean modern app icon"
    return (
        f"{subject}. App icon, single centred subject, flat vector-like style, "
        "bold simple silhouette, solid background, no text, no letters, no "
        "watermark, no frame, no border, crisp and readable at small size, square."
    )


async def generate_app_icon_for_app(
    discussion,
    owner: str,
    project_id: str,
    current_user,
    prompt: str,
    overwrite: bool = True,
) -> Dict[str, Any]:
    """
    Generate ``icon.png`` through the user's TTI binding and return the image so
    the model can look at it and iterate.

    Reuses ``generate_texture_bytes`` (the same binding probe as textures) and
    returns base64 ``images`` that the vision injection path will hand to a VLM.
    """
    from backend.routers.apps_studio import _ensure_project_workspace, _read_settings
    from backend.routers.apps_studio_3d_assets import generate_texture_bytes

    if not overwrite:
        root = _ensure_project_workspace(owner, discussion, project_id)
        existing = _read_icon_file(root, ICON_PNG)
        if existing:
            return {
                "success": False,
                "error": "icon.png already exists and overwrite was not requested.",
                "path": ICON_PNG,
            }

    composed = build_icon_prompt(prompt)
    try:
        data, _mime = await generate_texture_bytes(
            current_user, composed, "sprite", ICON_SIDE, ICON_SIDE
        )
    except Exception as exc:
        return {
            "success": False,
            "error": f"Icon generation failed: {exc}",
            "hint": (
                "If text-to-image is unavailable, author the icon as SVG and "
                "call set_app_icon_svg instead."
            ),
        }
    if not data:
        return {"success": False, "error": "The image engine returned no data."}

    written = set_app_icon_bytes(discussion, owner, project_id, data)
    settings = _read_settings(discussion)
    result: Dict[str, Any] = {
        "success": True,
        "path": written["path"],
        "bytes": written["bytes"],
        "mime": written["mime"],
        "prompt": composed,
        # Hand the rendered icon back so a vision-capable model can inspect it
        # and decide whether to regenerate before finishing.
        "images": [base64.b64encode(data).decode("ascii")],
        "hint": (
            "The icon is saved as icon.png and set as the app icon. The image "
            "above is what it actually looks like — regenerate with a better "
            "prompt if it is unclear, busy or unreadable at small size."
        ),
    }
    return result


async def is_tti_available(current_user) -> bool:
    """True when the user has a text-to-image binding configured."""
    try:
        from backend.routers.apps_studio_powers import _client_for

        client = await _client_for(current_user, "load_tti")
        return getattr(client, "tti", None) is not None
    except Exception:
        return False
