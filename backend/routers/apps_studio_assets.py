
# backend/routers/apps_studio_assets.py
"""
Full-page asset audit for Apps Studio.

``apps_studio_test.py`` answers "is the bundle structurally sound?". This module
answers a different and very practical question:

    If I open this app full-page in a browser, will every asset it asks for
    actually load?

That distinction matters because the Studio preview runs in an iframe on the
platform origin, while "open in a new tab" is a plain top-level navigation. Both
hit the same serve endpoint, but a broken asset reference, a stylesheet that is
served with the wrong content type, or a path that only resolves relative to the
entry document will look fine in one and fail in the other.

The audit therefore does three things a static ``src``/``href`` scan cannot:

1. **Walks stylesheets.** ``url(...)`` and ``@import`` are resolved *relative to
   the stylesheet that declares them*, not the entry document -- the single most
   common cause of missing fonts and background images.
2. **Covers every asset family.** Scripts, stylesheets, images, audio, video and
   fonts are all categorized, so the report says which kind is broken.
3. **Predicts the served content type** using the exact resolution order
   ``serve_app`` uses, and flags a file whose type would be wrong (a ``.js``
   served as ``text/plain`` is loaded as a module-less script and can silently
   refuse to execute under strict MIME checking).

Registration follows the ``build_app_*_router`` convention used by the sibling
modules; host helpers are imported lazily inside the endpoint body because
``backend.routers.apps_studio`` imports this module before defining them.

ASCII only.
"""

import mimetypes
import re
from datetime import datetime, timezone
from typing import Any, Dict, List, Set

from ascii_colors import trace_exception
from fastapi import APIRouter, Depends, HTTPException

from backend.models import UserAuthDetails
from backend.session import get_current_active_user

__all__ = ["build_app_assets_router"]

# Attributes the browser fetches. `srcset` is handled separately because it holds
# a comma-separated candidate list rather than a single URL.
_REFERENCE_ATTR_RE = re.compile(
    r"""(?:src|href|poster|data)\s*=\s*["']([^"']+)["']""",
    re.IGNORECASE,
)
_SRCSET_RE = re.compile(r"""srcset\s*=\s*["']([^"']+)["']""", re.IGNORECASE)

# Stylesheet-internal references.
_CSS_URL_RE = re.compile(r"""url\(\s*['"]?([^'")]+)['"]?\s*\)""", re.IGNORECASE)
_CSS_IMPORT_RE = re.compile(
    r"""@import\s+(?:url\(\s*)?['"]([^'"]+)['"]""", re.IGNORECASE
)

# Targets that are not project-local and therefore unverifiable.
_EXTERNAL_PREFIXES = (
    "http://",
    "https://",
    "//",
    "mailto:",
    "tel:",
    "data:",
    "blob:",
    "javascript:",
    "about:",
    "#",
)

# Extension -> asset family. Anything unlisted is reported as "other" but still
# existence-checked.
_KIND_BY_SUFFIX = {
    ".css": "stylesheet",
    ".js": "script",
    ".mjs": "script",
    ".cjs": "script",
    ".jsx": "script",
    ".ts": "script",
    ".map": "sourcemap",
    ".json": "data",
    ".webmanifest": "data",
    ".xml": "data",
    ".png": "image",
    ".jpg": "image",
    ".jpeg": "image",
    ".gif": "image",
    ".webp": "image",
    ".avif": "image",
    ".svg": "image",
    ".ico": "image",
    ".bmp": "image",
    ".mp3": "audio",
    ".wav": "audio",
    ".ogg": "audio",
    ".m4a": "audio",
    ".aac": "audio",
    ".flac": "audio",
    ".opus": "audio",
    ".mp4": "video",
    ".webm": "video",
    ".ogv": "video",
    ".mov": "video",
    ".woff": "font",
    ".woff2": "font",
    ".ttf": "font",
    ".otf": "font",
    ".eot": "font",
    ".html": "document",
    ".htm": "document",
    ".md": "document",
    ".txt": "document",
    ".wasm": "wasm",
}

# The content-type prefix each family must be served with. A mismatch does not
# stop the file from downloading, but it *does* change how the browser treats it.
_EXPECTED_TYPE_PREFIX = {
    "stylesheet": ("text/css",),
    "script": ("text/javascript", "application/javascript", "application/ecmascript"),
    "image": ("image/",),
    "audio": ("audio/",),
    "video": ("video/",),
    "font": ("font/", "application/font", "application/vnd.ms-fontobject"),
    "data": ("application/json", "text/", "application/manifest"),
    "document": ("text/", "application/xhtml"),
    "sourcemap": ("application/json", "text/"),
    "wasm": ("application/wasm",),
}

_MAX_DEPTH = 3
_MAX_CSS_FILES = 40


def _normalise(path: str) -> str:
    """Normalise a stored path to forward-slash form."""
    return str(path).replace("\\", "/").strip()


def _strip_query_and_fragment(target: str) -> str:
    """Drop ``?query`` / ``#fragment`` so the remainder can be resolved."""
    for separator in ("?", "#"):
        index = target.find(separator)
        if index != -1:
            target = target[:index]
    return target.strip()


def _is_external(target: str) -> bool:
    """True when a target is external, templated, or an inline payload."""
    lowered = target.strip().lower()
    if not lowered:
        return True
    if lowered.startswith(_EXTERNAL_PREFIXES):
        return True
    if "{{" in target or "${" in target or "<%" in target:
        return True
    return False


def _kind_for(path: str) -> str:
    """Classify an asset by extension."""
    lowered = path.lower()
    dot = lowered.rfind(".")
    suffix = lowered[dot:] if dot != -1 else ""
    return _KIND_BY_SUFFIX.get(suffix, "other")


def _served_content_type(filename: str) -> str:
    """
    Predict the media type ``serve_app`` would send for this filename.

    Must mirror ``serve_app``'s resolution order exactly, or the audit would
    report a type the server does not actually use.
    """
    from backend.routers.apps_studio import MIME_OVERRIDES  # lazy: avoid cycle

    suffix = ("." + filename.rsplit(".", 1)[-1].lower()) if "." in filename else ""
    guessed = mimetypes.guess_type(filename)[0]
    return guessed or MIME_OVERRIDES.get(suffix) or "application/octet-stream"


def _type_is_plausible(kind: str, content_type: str) -> bool:
    """Check the predicted content type against the family's expected prefixes."""
    prefixes = _EXPECTED_TYPE_PREFIX.get(kind)
    if not prefixes:
        return True
    lowered = (content_type or "").lower()
    return any(lowered.startswith(prefix) for prefix in prefixes)


def _resolve_relative(base_dir: str, target: str) -> str:
    """
    Resolve a reference against the directory of the file that declared it.

    A stylesheet's ``url(fonts/x.woff2)`` resolves relative to the stylesheet,
    not to the entry document. Getting this wrong is the classic reason fonts and
    background images 404 in a shipped app.
    """
    cleaned = _strip_query_and_fragment(target).replace("\\", "/")
    while cleaned.startswith("./"):
        cleaned = cleaned[2:]
    if cleaned.startswith("/"):
        # Root-relative: anchored at the app root, not the filesystem root.
        cleaned = cleaned.lstrip("/")
        combined = cleaned
    elif not base_dir:
        combined = cleaned
    else:
        combined = base_dir.rstrip("/") + "/" + cleaned if cleaned else base_dir

    # Collapse `.` and `..` segments without touching the filesystem.
    parts: List[str] = []
    for segment in combined.split("/"):
        if segment in ("", "."):
            continue
        if segment == "..":
            if parts:
                parts.pop()
            continue
        parts.append(segment)
    return "/".join(parts)


def _extract_markup_references(document: str) -> List[str]:
    """Collect single-URL references declared in an HTML document."""
    references: List[str] = []
    for raw in _REFERENCE_ATTR_RE.findall(document):
        if _is_external(raw):
            continue
        cleaned = _strip_query_and_fragment(raw)
        if cleaned:
            references.append(cleaned)

    # `srcset` holds "url 1x, url2 2x" -- keep only the URLs.
    for raw in _SRCSET_RE.findall(document):
        for candidate in raw.split(","):
            piece = candidate.strip().split(" ")[0].strip()
            if piece and not _is_external(piece):
                cleaned = _strip_query_and_fragment(piece)
                if cleaned:
                    references.append(cleaned)
    return references


def _extract_css_references(css_text: str) -> List[str]:
    """Collect ``url()`` and ``@import`` targets from a stylesheet."""
    references: List[str] = []
    for raw in _CSS_IMPORT_RE.findall(css_text):
        if raw and not _is_external(raw):
            cleaned = _strip_query_and_fragment(raw)
            if cleaned:
                references.append(cleaned)
    for raw in _CSS_URL_RE.findall(css_text):
        if raw and not _is_external(raw):
            cleaned = _strip_query_and_fragment(raw)
            if cleaned:
                references.append(cleaned)
    return references


def _audit_path(
    root,
    candidate_name: str,
    *,
    declared_in: str,
    known: Set[str],
) -> Dict[str, Any]:
    """
    Describe the availability of one already-resolved bundle path.

    Resolution against the declaring file's directory happens in the caller
    (``_resolve_relative``), so this function never guesses a base directory --
    it only checks existence and the content type that ``serve_app`` would send.
    """
    from backend.routers.apps_studio import _resolve_within_root  # lazy: avoid cycle

    candidate_name = _normalise(candidate_name).lstrip("/")
    kind = _kind_for(candidate_name)
    content_type = _served_content_type(candidate_name)

    exists_on_disk = False
    size = 0
    try:
        resolved_file = _resolve_within_root(root, candidate_name)
        exists_on_disk = resolved_file.is_file()
        if exists_on_disk:
            size = resolved_file.stat().st_size
    except Exception:
        exists_on_disk = False

    known_but_absent = (not exists_on_disk) and (candidate_name in known)
    ok = exists_on_disk
    detail = ""
    if not ok:
        if known_but_absent:
            detail = (
                "Registered as a project file but not written to the served tree; "
                "refresh the project and retry."
            )
        else:
            detail = "File does not exist in the app bundle."

    type_ok = _type_is_plausible(kind, content_type) if ok else True
    if ok and not type_ok:
        detail = (
            f"Served as '{content_type}', which the browser will not treat as "
            f"{kind}. Add a MIME override or rename the file."
        )

    return {
        "path": candidate_name,
        "kind": kind,
        "declared_in": declared_in,
        "status": "ok" if (ok and type_ok) else ("missing" if not ok else "wrong_type"),
        "content_type": content_type,
        "size": size,
        "detail": detail,
    }


def _run_asset_audit(discussion, project_id: str) -> Dict[str, Any]:
    """Audit every asset reachable from the entry document."""
    from backend.routers.apps_studio import (  # lazy: avoid cycle
        _list_file_artefacts,
        _materialize_files,
        _owner_of,
        _read_settings,
        _resolve_within_root,
    )

    owner = _owner_of(discussion)
    settings: Dict[str, Any] = _read_settings(discussion) or {}
    entry = settings.get("entry") or "index.html"
    slug = settings.get("slug") or ""

    paths = sorted(_list_file_artefacts(discussion) or {})
    assets = [_normalise(item) for item in (settings.get("assets") or [])]
    known: Set[str] = set(paths) | set(assets)

    root = _materialize_files(owner, discussion, project_id)

    findings: List[Dict[str, Any]] = []
    seen: Set[str] = set()
    stylesheets_to_walk: List[str] = []

    def record(reference: str, declared_in: str, base_dir: str) -> None:
        """
        Resolve ``reference`` against ``base_dir`` and audit it.

        ``base_dir`` is the directory of the file that declared the reference, so
        a stylesheet's ``url(fonts/x.woff2)`` is resolved against the stylesheet,
        never against the entry document.
        """
        resolved = _resolve_relative(base_dir, reference)
        if not resolved or resolved in seen:
            return
        seen.add(resolved)
        result = _audit_path(root, resolved, declared_in=declared_in, known=known)
        findings.append(result)
        if result["kind"] == "stylesheet" and result["status"] == "ok":
            stylesheets_to_walk.append(result["path"])

    # 1. The entry document itself.
    entry_path = _normalise(entry).lstrip("/")
    entry_result = _audit_path(root, entry_path, declared_in="(entry)", known=known)
    findings.append(entry_result)
    seen.add(entry_path)

    entry_dir = entry_path.rsplit("/", 1)[0] if "/" in entry_path else ""

    try:
        entry_text = _resolve_within_root(root, entry_path).read_text(
            encoding="utf-8", errors="replace"
        )
    except Exception:
        entry_text = ""

    # 2. Markup references from the entry document.
    for reference in _extract_markup_references(entry_text):
        record(reference, entry_path, entry_dir)

    # 3. Walk stylesheets (breadth-first, bounded) resolving CSS-relative URLs.
    walked: Set[str] = set()
    depth = 0
    while stylesheets_to_walk and depth < _MAX_DEPTH and len(walked) < _MAX_CSS_FILES:
        current, stylesheets_to_walk = stylesheets_to_walk, []
        depth += 1
        for sheet_path in current:
            if sheet_path in walked:
                continue
            walked.add(sheet_path)
            try:
                css_text = _resolve_within_root(root, sheet_path).read_text(
                    encoding="utf-8", errors="replace"
                )
            except Exception:
                continue
            sheet_dir = sheet_path.rsplit("/", 1)[0] if "/" in sheet_path else ""
            for raw in _extract_css_references(css_text):
                record(raw, sheet_path, sheet_dir)

    missing = [item for item in findings if item["status"] == "missing"]
    wrong_type = [item for item in findings if item["status"] == "wrong_type"]
    by_kind: Dict[str, int] = {}
    for item in findings:
        by_kind[item["kind"]] = by_kind.get(item["kind"], 0) + 1

    serve_url = f"/api/apps-studio/serve/{owner}/{slug}/"
    count = len(findings)
    problem_count = len(missing) + len(wrong_type)

    if problem_count:
        summary = (
            f"{problem_count} of {count} audited asset(s) would fail to load full-page "
            f"({len(missing)} missing, {len(wrong_type)} with a wrong content type)."
        )
    else:
        summary = (
            f"All {count} audited asset(s) resolve and are served with a usable "
            "content type. The app is safe to open full-page."
        )

    return {
        "ok": problem_count == 0,
        "checked_at": datetime.now(timezone.utc).isoformat(),
        "owner": owner,
        "slug": slug,
        "entry": entry,
        "serve_url": serve_url,
        "full_page_url": f"{serve_url}{entry}",
        "summary": summary,
        "counts": {
            "total": count,
            "ok": count - problem_count,
            "missing": len(missing),
            "wrong_type": len(wrong_type),
            "stylesheets_walked": len(walked),
            "by_kind": by_kind,
        },
        "assets": findings,
    }


def build_app_assets_router(router: APIRouter) -> None:
    """Register the full-page asset audit endpoint on the Apps Studio router."""

    @router.post("/apps/{project_id}/test-assets")
    async def test_app_assets(
        project_id: str,
        current_user: UserAuthDetails = Depends(get_current_active_user),
    ) -> Dict[str, Any]:
        """
        Verify every asset the app would request when opened full-page.

        Read-only: it inspects the materialised bundle and never executes app
        code, so it is safe to run on each iteration.
        """
        from backend.routers.apps_studio import (  # lazy: avoid cycle
            _load_project_for_any_user,
        )

        try:
            discussion = _load_project_for_any_user(project_id, current_user)
            return _run_asset_audit(discussion, project_id)
        except HTTPException:
            raise
        except Exception as exc:
            trace_exception(exc)
            raise HTTPException(
                status_code=500, detail=f"Asset audit failed: {exc}"
            ) from exc
