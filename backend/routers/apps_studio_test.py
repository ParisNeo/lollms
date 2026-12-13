# backend/routers/apps_studio_test.py
"""
Static pre-flight validation for Apps Studio projects.

Apps Studio apps are single-page HTML/CSS/JS bundles whose files live as
discussion artefacts and are materialised on disk by the host router's
``_materialize_files``.  Before a user publishes (or while iterating) we want
to surface structural problems -- a missing entry document, dangling asset
references, unbalanced inline tags, a malformed database manifest -- without
ever executing app code.  This module therefore performs only *static* checks
against the materialised file tree.

The host module ``backend.routers.apps_studio`` imports this module near its
top, before its own helper functions are defined.  A module-level import of
those helpers would be circular and fatal at import time, so every helper is
imported lazily *inside* the endpoint body.

Registration is done through :func:`build_app_test_router`, mirroring the
``build_app_publish_router`` style used elsewhere in the package.
"""

import json
import re
from datetime import datetime, timezone
from typing import Any, Dict, List, Set

from ascii_colors import trace_exception
from fastapi import APIRouter, Depends, HTTPException

from backend.models import UserAuthDetails
from backend.session import get_current_active_user

__all__ = ["build_app_test_router"]

# Hard ceiling on the number of files an app bundle may contain before we warn.
_MAX_FILES: int = 60

# Attributes whose values point at resources the browser will try to fetch.
_REFERENCE_ATTR_RE = re.compile(
    r"""(?:src|href)\s*=\s*["']([^"']+)["']""",
    re.IGNORECASE,
)

# Targets that are not project-local and therefore unverifiable statically.
_EXTERNAL_PREFIXES = (
    "http://",
    "https://",
    "//",
    "mailto:",
    "tel:",
    "data:",
    "javascript:",
    "#",
)


def _normalise_path(path: str) -> str:
    """Normalise a stored path to forward-slash form for comparison."""
    return str(path).replace("\\", "/").strip()


def _build_known_paths(paths: List[str], assets: List[str]) -> Set[str]:
    """Combine text-file artefacts and uploaded assets into one lookup set."""
    known: Set[str] = set()
    for item in paths:
        known.add(_normalise_path(item))
    for item in assets:
        known.add(_normalise_path(item))
    return known


def _is_external_target(target: str) -> bool:
    """True when a reference target is external or templated and thus ignored."""
    lowered = target.strip().lower()
    if not lowered:
        return True
    if lowered.startswith(_EXTERNAL_PREFIXES):
        return True
    if "{{" in target or "${" in target:
        return True
    return False


def _strip_query_and_fragment(target: str) -> str:
    """Remove ``?query`` and ``#fragment`` suffixes so the path can be resolved."""
    for separator in ("?", "#"):
        index = target.find(separator)
        if index != -1:
            target = target[:index]
    return target.strip()


def _read_entry_text(root, entry: str) -> str:
    """Read the entry document from disk, tolerating encoding oddities."""
    from backend.routers.apps_studio import _resolve_within_root  # lazy: avoid cycle

    entry_path = _resolve_within_root(root, entry)
    return entry_path.read_text(encoding="utf-8", errors="replace")


def _collect_local_references(document: str) -> List[str]:
    """Extract project-local resource targets from src/href attributes."""
    references: List[str] = []
    for raw in _REFERENCE_ATTR_RE.findall(document):
        if _is_external_target(raw):
            continue
        cleaned = _strip_query_and_fragment(raw)
        if cleaned:
            references.append(cleaned)
    return references


def _reference_target_exists(root, target: str, known: Set[str]) -> bool:
    """Check a relative target against known artefact paths then against disk."""
    from backend.routers.apps_studio import _resolve_within_root  # lazy: avoid cycle

    normalised = _normalise_path(target).lstrip("/")
    if normalised in known:
        return True
    try:
        resolved = _resolve_within_root(root, normalised)
    except Exception:
        return False
    return resolved.is_file()


def _check_entry_present(entry: str, known: Set[str]) -> Dict[str, Any]:
    """The configured entry document must exist among the known files."""
    if _normalise_path(entry) in known:
        return {
            "id": "entry_present",
            "status": "pass",
            "label": "Entry document present",
            "detail": f"Entry '{entry}' found.",
        }
    return {
        "id": "entry_present",
        "status": "fail",
        "label": "Entry document present",
        "detail": f"Entry '{entry}' is missing from the project files.",
    }


def _check_entry_readable(root, entry: str) -> Dict[str, Any]:
    """The entry document must resolve on disk and be a regular file."""
    from backend.routers.apps_studio import _resolve_within_root  # lazy: avoid cycle

    try:
        resolved = _resolve_within_root(root, entry)
    except Exception as exc:
        return {
            "id": "entry_readable",
            "status": "fail",
            "label": "Entry document readable",
            "detail": f"Entry '{entry}' cannot be resolved: {exc}",
        }
    if not resolved.is_file():
        return {
            "id": "entry_readable",
            "status": "fail",
            "label": "Entry document readable",
            "detail": f"Entry '{entry}' is not a regular file on disk.",
        }
    return {
        "id": "entry_readable",
        "status": "pass",
        "label": "Entry document readable",
        "detail": f"Entry '{entry}' resolved on disk.",
    }


def _check_references(
    root, entry_document: str, known: Set[str]
) -> Dict[str, Any]:
    """Every local src/href target must resolve to a real file."""
    references = _collect_local_references(entry_document)
    if not references:
        return {
            "id": "references",
            "status": "warn",
            "label": "Local asset references",
            "detail": "No local references found in the entry document.",
        }
    missing = [
        target
        for target in references
        if not _reference_target_exists(root, target, known)
    ]
    if missing:
        preview = ", ".join(missing[:5])
        return {
            "id": "references",
            "status": "fail",
            "label": "Local asset references",
            "detail": f"{len(missing)} missing target(s): {preview}",
        }
    return {
        "id": "references",
        "status": "pass",
        "label": "Local asset references",
        "detail": f"All {len(references)} local reference(s) resolved.",
    }


def _check_layout(paths: List[str], assets: List[str]) -> Dict[str, Any]:
    """Run the shared app-layout validator over the full file inventory."""
    from backend.routers.apps_studio import validate_app_layout  # lazy: avoid cycle

    warnings = validate_app_layout(paths + assets)
    if warnings:
        return {
            "id": "layout",
            "status": "warn",
            "label": "App layout",
            "detail": "; ".join(warnings),
        }
    return {
        "id": "layout",
        "status": "pass",
        "label": "App layout",
        "detail": "Layout looks consistent.",
    }


def _check_inline_tag_balance(entry_document: str) -> Dict[str, Any]:
    """Detect truncated inline <style>/<script> blocks from streamed edits."""
    lower = entry_document.lower()
    style_open = lower.count("<style")
    style_close = lower.count("</style>")
    script_open = lower.count("<script")
    script_close = lower.count("</script>")

    problems: List[str] = []
    if style_open != style_close:
        problems.append(f"<style> {style_open} vs </style> {style_close}")
    if script_open != script_close:
        problems.append(f"<script> {script_open} vs </script> {script_close}")

    if problems:
        return {
            "id": "inline_styles",
            "status": "warn",
            "label": "Inline tag balance",
            "detail": "Imbalanced tags: " + ", ".join(problems),
        }
    return {
        "id": "inline_styles",
        "status": "pass",
        "label": "Inline tag balance",
        "detail": "Inline <style> and <script> tags are balanced.",
    }


def _check_backend_schema(root, known: Set[str]) -> Dict[str, Any]:
    """Validate an optional app.backend.json database declaration."""
    from backend.routers.apps_studio import _resolve_within_root  # lazy: avoid cycle

    manifest_name = "app.backend.json"
    if manifest_name not in known:
        return {
            "id": "backend_schema",
            "status": "warn",
            "label": "Backend schema",
            "detail": "No database declared.",
        }
    try:
        manifest_path = _resolve_within_root(root, manifest_name)
        raw = manifest_path.read_text(encoding="utf-8", errors="replace")
        manifest = json.loads(raw)
    except Exception as exc:
        return {
            "id": "backend_schema",
            "status": "fail",
            "label": "Backend schema",
            "detail": f"Invalid {manifest_name}: {exc}",
        }

    tables = manifest.get("tables") if isinstance(manifest, dict) else None
    if not isinstance(tables, list):
        return {
            "id": "backend_schema",
            "status": "fail",
            "label": "Backend schema",
            "detail": f"{manifest_name} has no 'tables' list.",
        }
    column_count = 0
    for table in tables:
        if isinstance(table, dict) and isinstance(table.get("columns"), list):
            column_count += len(table["columns"])
    scope = manifest.get("scope", "unspecified") if isinstance(manifest, dict) else "unspecified"
    return {
        "id": "backend_schema",
        "status": "pass",
        "label": "Backend schema",
        "detail": (
            f"{len(tables)} table(s), {column_count} column(s), "
            f"scope '{scope}'."
        ),
    }


def _check_size(file_count: int) -> Dict[str, Any]:
    """Warn when the project grows beyond the recommended file ceiling."""
    if file_count > _MAX_FILES:
        return {
            "id": "size",
            "status": "warn",
            "label": "Project size",
            "detail": f"{file_count} file(s) exceeds the recommended {_MAX_FILES}.",
        }
    return {
        "id": "size",
        "status": "pass",
        "label": "Project size",
        "detail": f"{file_count} file(s) within the {_MAX_FILES} limit.",
    }


def _run_static_checks(discussion, project_id: str, current_user) -> Dict[str, Any]:
    """Assemble the full static report for a resolved project discussion."""
    from backend.routers.apps_studio import (  # lazy: avoid cycle
        _list_file_artefacts,
        _materialize_files,
        _owner_of,
        _read_settings,
    )

    owner: str = _owner_of(discussion)
    settings: Dict[str, Any] = _read_settings(discussion) or {}
    entry: str = settings.get("entry") or "index.html"

    paths: List[str] = sorted(_list_file_artefacts(discussion) or {})
    assets: List[str] = [_normalise_path(a) for a in (settings.get("assets") or [])]
    known: Set[str] = _build_known_paths(paths, assets)

    root = _materialize_files(owner, discussion, project_id)

    checks: List[Dict[str, Any]] = []
    checks.append(_check_entry_present(entry, known))
    checks.append(_check_entry_readable(root, entry))

    try:
        entry_document = _read_entry_text(root, entry)
    except Exception:
        entry_document = ""

    checks.append(_check_references(root, entry_document, known))
    checks.append(_check_layout(paths, assets))
    checks.append(_check_inline_tag_balance(entry_document))
    checks.append(_check_backend_schema(root, known))

    file_count = len(known)
    checks.append(_check_size(file_count))

    ok = all(check["status"] != "fail" for check in checks)
    return {
        "ok": ok,
        "checked_at": datetime.now(timezone.utc).isoformat(),
        "file_count": file_count,
        "entry": entry,
        "checks": checks,
    }


def build_app_test_router(router: APIRouter) -> None:
    """Register the static pre-flight check endpoint on the Apps Studio router."""

    @router.post("/apps/{project_id}/test")
    async def test_app_project(
        project_id: str,
        current_user: UserAuthDetails = Depends(get_current_active_user),
    ) -> Dict[str, Any]:
        """
        Statically validate an Apps Studio project and return a check report.

        Never executes app code: it only inspects the materialised file tree and
        the stored settings, so it is safe to run on every keystroke-driven
        iteration.  The response lets the editor highlight structural issues
        before the user attempts to publish.
        """
        from backend.routers.apps_studio import (  # lazy: avoid cycle
            _load_project_for_any_user,
        )

        try:
            discussion = _load_project_for_any_user(project_id, current_user)
            return _run_static_checks(discussion, project_id, current_user)
        except HTTPException:
            raise
        except Exception as exc:
            trace_exception(exc)
            raise HTTPException(
                status_code=500, detail=f"App check failed: {exc}"
            ) from exc