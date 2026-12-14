"""Agent workspace helpers for the personality builder.

This module turns a personality handbag folder into a bounded *workspace* that
an LLM agent can inspect and edit through a small, path-safe tool surface.

Key ideas
---------
* The agent never asks the user for a scope or handbag name: the target is
  resolved once (see :func:`resolve_target_path`) and bound into every tool
  callable via closure.
* All filesystem access is confined to the handbag root through
  :func:`_safe_join`, which rejects any path that escapes the root.
* Write operations are gated behind ``allow_write`` and toolset operations
  behind ``allow_toolsets`` so the same workspace can be exposed read-only.

The module intentionally has **no** FastAPI imports and **no** global mutable
state: it only provides pure helpers that routes and the generation layer call.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Callable, Dict, Optional

from backend import personality_builder, personalities

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

#: Metadata key storing the ``{"scope", "handbag_name", "owner_id"}`` target.
BUILDER_TARGET_METADATA_KEY = "personality_builder_target"

#: Metadata key marking a discussion as a personality-builder discussion.
BUILDER_KIND_METADATA_KEY = "personality_builder_kind"

#: Value stored under :data:`BUILDER_KIND_METADATA_KEY`.
BUILDER_KIND_VALUE = "personality"

_TREE_CAP = 400
_SOUL_CAP = 8000
_READ_CAP = 200_000

#: Anatomy files at the handbag root that must never be deleted as files.
_PROTECTED_ROOT_FILES = frozenset({"handbag.yaml", "SOUL.md"})
_PROTECTED_ROOT_PREFIXES = ("icon.",)

_VALID_BUNDLE_KINDS = ("skills", "tools")

__all__ = [
    "BUILDER_TARGET_METADATA_KEY",
    "BUILDER_KIND_METADATA_KEY",
    "BUILDER_KIND_VALUE",
    "read_builder_target",
    "resolve_target_path",
    "build_workspace_prompt",
    "build_workspace_tools",
]

# ---------------------------------------------------------------------------
# Target metadata
# ---------------------------------------------------------------------------


def read_builder_target(discussion_obj: Any) -> Optional[dict]:
    """Return the normalized builder target stored on a discussion, or ``None``.

    Reads :data:`BUILDER_TARGET_METADATA_KEY` from ``discussion_obj.metadata``
    and normalizes it to ``{"scope": str, "handbag_name": str, "owner_id":
    int | None}``. Returns ``None`` when the handbag name is missing. Never
    raises.
    """
    try:
        metadata = getattr(discussion_obj, "metadata", None) or {}
        raw = metadata.get(BUILDER_TARGET_METADATA_KEY) if isinstance(metadata, dict) else None
        if not isinstance(raw, dict):
            return None

        handbag_name = raw.get("handbag_name")
        if not handbag_name or not isinstance(handbag_name, str):
            return None

        scope = raw.get("scope")
        scope = scope if isinstance(scope, str) and scope else "global"

        owner_id_raw = raw.get("owner_id")
        owner_id: Optional[int]
        if owner_id_raw is None or isinstance(owner_id_raw, bool):
            owner_id = None
        else:
            try:
                owner_id = int(owner_id_raw)
            except (TypeError, ValueError):
                owner_id = None

        return {"scope": scope, "handbag_name": handbag_name, "owner_id": owner_id}
    except Exception:
        return None


def resolve_target_path(target: dict, user: Any, db: Any) -> Path:
    """Resolve ``target`` to an on-disk handbag directory.

    Raises :class:`ValueError` when the path cannot be resolved or is not a
    directory.
    """
    if not isinstance(target, dict):
        raise ValueError("Invalid builder target.")

    scope = target.get("scope")
    handbag_name = target.get("handbag_name")
    if not handbag_name:
        raise ValueError("Builder target is missing a handbag name.")

    path = personalities.resolve_handbag_path(
        scope,
        handbag_name,
        user,
        owner_id=target.get("owner_id"),
        db=db,
    )
    if path is None:
        raise ValueError(
            f"Could not resolve personality handbag '{handbag_name}' (scope={scope!r})."
        )

    resolved = Path(path)
    if not resolved.is_dir():
        raise ValueError(
            f"Resolved handbag path for '{handbag_name}' is not a directory: {resolved}"
        )
    return resolved


# ---------------------------------------------------------------------------
# Private helpers
# ---------------------------------------------------------------------------


def _safe_join(root: Path, rel: str) -> Path:
    """Resolve ``rel`` against ``root`` and ensure it stays inside ``root``.

    Raises :class:`ValueError` on absolute paths, empty paths, or any path that
    escapes the root (including via ``..`` or symlinks).
    """
    if not isinstance(rel, str) or not rel.strip():
        raise ValueError("A relative path is required.")

    rel_path = Path(rel.strip())
    if rel_path.is_absolute():
        raise ValueError(f"Absolute paths are not allowed: {rel!r}")

    root_resolved = root.resolve()
    candidate = (root_resolved / rel_path).resolve()
    if candidate != root_resolved and not candidate.is_relative_to(root_resolved):
        raise ValueError(f"Path escapes the workspace root: {rel!r}")
    return candidate


def _is_protected_root_file(root: Path, candidate: Path) -> bool:
    """Return True when ``candidate`` is a protected anatomy file at the root."""
    try:
        if candidate.parent.resolve() != root.resolve():
            return False
    except OSError:
        return False

    name = candidate.name
    if name in _PROTECTED_ROOT_FILES:
        return True
    return any(name.startswith(prefix) for prefix in _PROTECTED_ROOT_PREFIXES)


def _tool(
    name: str,
    description: str,
    parameters: list[dict],
    output: list[dict],
    callable_fn: Callable[..., dict],
) -> dict:
    """Assemble an ``agentic_tools``-style tool entry."""
    return {
        "name": name,
        "description": description,
        "parameters": parameters,
        "output": output,
        "callable": callable_fn,
    }


def _guard(flags: Dict[str, bool], *required: str) -> Optional[str]:
    """Return an error message when any required flag is not set, else None."""
    for flag in required:
        if not flags.get(flag, False):
            return f"This operation is disabled ({flag} is off for this workspace)."
    return None


def _success(**payload: Any) -> dict:
    return {"success": True, **payload}


def _failure(exc: Any) -> dict:
    return {"success": False, "error": str(exc)}


# ---------------------------------------------------------------------------
# Workspace prompt
# ---------------------------------------------------------------------------


def build_workspace_prompt(target_path: Path, target: dict) -> str:
    """Return the Markdown system-prompt section describing the workspace."""
    scope = target.get("scope") or "global"
    handbag_name = target.get("handbag_name") or target_path.name

    try:
        detail = personalities.read_handbag_detail(target_path)
    except Exception:
        detail = {}

    def _field(key: str, default: str = "(unknown)") -> str:
        value = detail.get(key) if isinstance(detail, dict) else None
        if value is None or value == "":
            return default
        return str(value)

    try:
        tree = personality_builder.build_folder_tree(target_path)
    except Exception:
        tree = []

    try:
        soul = personality_builder.read_soul(target_path)
    except Exception as exc:  # pragma: no cover - defensive
        soul = f"(unable to read SOUL.md: {exc})"

    tree_lines: list[str] = [f"- {entry}" for entry in tree[:_TREE_CAP]]
    if len(tree) > _TREE_CAP:
        tree_lines.append(f"- … ({len(tree) - _TREE_CAP} more)")
    tree_block = "\n".join(tree_lines) if tree_lines else "- (empty folder)"

    if len(soul) > _SOUL_CAP:
        soul_display = soul[:_SOUL_CAP] + "\n\n… (SOUL.md truncated)"
    else:
        soul_display = soul

    tools_list = (
        "- `workspace_tree` — list every file and folder in the workspace.\n"
        "- `workspace_read` — read a text file (relative path).\n"
        "- `workspace_write` — create/overwrite a text file (relative path).\n"
        "- `workspace_delete_file` — delete a single non-anatomy file.\n"
        "- `workspace_write_soul` — replace the contents of SOUL.md.\n"
        "- `workspace_update_manifest` — update handbag.yaml metadata fields.\n"
        "- `workspace_create_skill` — create a skill bundle (skills/<slug>/SKILL.md).\n"
        "- `workspace_create_toolset` — create a tool bundle (tools/<slug>/TOOLS.py).\n"
        "- `workspace_delete_bundle` — delete a skill or tool bundle.\n"
        "- `workspace_list_bundles` — list existing skill or tool bundles."
    )

    return (
        "# PERSONALITY WORKSPACE\n\n"
        f"You are editing the personality whose handbag folder IS your workspace: "
        f"**{scope}/{handbag_name}**.\n\n"
        "## Manifest summary\n\n"
        f"- **Name**: {_field('name')}\n"
        f"- **Description**: {_field('description')}\n"
        f"- **Author**: {_field('author')}\n"
        f"- **Category**: {_field('category')}\n"
        f"- **Version**: {_field('version')}\n\n"
        "## Folder tree\n\n"
        f"{tree_block}\n\n"
        "## Current SOUL.md\n\n"
        f"```markdown\n{soul_display}\n```\n\n"
        "## How to work\n\n"
        "- The target personality is **already bound** to this workspace.\n"
        "- **NEVER** ask the user for a scope or handbag name, and **NEVER** pass "
        "them to tools — they are not parameters.\n"
        "- Use the folder tools directly on the workspace (paths are relative to "
        "the handbag root).\n"
        "- **Read before you write**: inspect existing files/tree before editing.\n"
        "- After editing, **summarise which files changed** and what you did.\n\n"
        "## Available tools\n\n"
        f"{tools_list}\n"
    )


# ---------------------------------------------------------------------------
# Workspace tools
# ---------------------------------------------------------------------------


def build_workspace_tools(
    target_path: Path,
    user: Any,
    db: Any,
    *,
    allow_write: bool,
    allow_toolsets: bool,
) -> dict:
    """Build the ``agentic_tools`` dict bound to ``target_path``.

    ``user`` and ``db`` are accepted for signature parity with the rest of the
    builder pipeline; the path is already resolved, so callables only use
    ``target_path``.
    """
    del user, db  # already resolved; kept for call-site compatibility

    root = Path(target_path).resolve()
    flags = {"allow_write": bool(allow_write), "allow_toolsets": bool(allow_toolsets)}
    tools: Dict[str, dict] = {}

    # -- read tools (always available) --------------------------------------

    def workspace_tree() -> dict:
        try:
            return _success(tree=personality_builder.build_folder_tree(root))
        except Exception as exc:
            return _failure(exc)

    tools["workspace_tree"] = _tool(
        "workspace_tree",
        "List every file and folder in the personality workspace.",
        parameters=[],
        output=[
            {"name": "success", "type": "bool", "description": "Whether the call succeeded."},
            {"name": "tree", "type": "str", "description": "Flat list of workspace entries."},
            {"name": "error", "type": "str", "description": "Error message when failed."},
        ],
        callable_fn=workspace_tree,
    )

    def workspace_read(path: str) -> dict:
        try:
            candidate = _safe_join(root, path)
            if not candidate.is_file():
                return {"success": False, "error": f"Not a file: {path}"}
            content = candidate.read_text(encoding="utf-8", errors="replace")
            truncated = len(content) > _READ_CAP
            if truncated:
                content = content[:_READ_CAP]
            return _success(path=path, content=content, truncated=truncated)
        except Exception as exc:
            return _failure(exc)

    tools["workspace_read"] = _tool(
        "workspace_read",
        "Read a text file from the workspace (path relative to the handbag root).",
        parameters=[
            {"name": "path", "type": "str", "description": "Relative file path.", "optional": False},
        ],
        output=[
            {"name": "success", "type": "bool", "description": "Whether the call succeeded."},
            {"name": "content", "type": "str", "description": "File contents (truncated)."},
            {"name": "truncated", "type": "bool", "description": "Whether content was truncated."},
            {"name": "error", "type": "str", "description": "Error message when failed."},
        ],
        callable_fn=workspace_read,
    )

    def workspace_list_bundles(kind: str) -> dict:
        try:
            if kind not in _VALID_BUNDLE_KINDS:
                return {"success": False, "error": f"kind must be one of {_VALID_BUNDLE_KINDS}"}
            return _success(kind=kind, bundles=personality_builder.list_bundles(root, kind))
        except Exception as exc:
            return _failure(exc)

    tools["workspace_list_bundles"] = _tool(
        "workspace_list_bundles",
        "List existing bundles of the given kind ('skills' or 'tools').",
        parameters=[
            {
                "name": "kind",
                "type": "str",
                "description": "'skills' or 'tools'.",
                "optional": False,
            },
        ],
        output=[
            {"name": "success", "type": "bool", "description": "Whether the call succeeded."},
            {"name": "kind", "type": "str", "description": "The requested bundle kind."},
            {"name": "bundles", "type": "str", "description": "List of bundle names."},
            {"name": "error", "type": "str", "description": "Error message when failed."},
        ],
        callable_fn=workspace_list_bundles,
    )

    # -- write tools (gated by allow_write) ---------------------------------

    if flags["allow_write"]:

        def workspace_write(path: str, content: str) -> dict:
            guard = _guard(flags, "allow_write")
            if guard:
                return {"success": False, "error": guard}
            try:
                candidate = _safe_join(root, path)
                candidate.parent.mkdir(parents=True, exist_ok=True)
                candidate.write_text(content, encoding="utf-8")
                return _success(path=path, bytes=len(content.encode("utf-8")))
            except Exception as exc:
                return _failure(exc)

        tools["workspace_write"] = _tool(
            "workspace_write",
            "Create or overwrite a text file in the workspace (relative path). "
            "Parent directories are created as needed.",
            parameters=[
                {"name": "path", "type": "str", "description": "Relative file path.", "optional": False},
                {"name": "content", "type": "str", "description": "Text to write.", "optional": False},
            ],
            output=[
                {"name": "success", "type": "bool", "description": "Whether the call succeeded."},
                {"name": "path", "type": "str", "description": "Written relative path."},
                {"name": "bytes", "type": "int", "description": "Number of bytes written."},
                {"name": "error", "type": "str", "description": "Error message when failed."},
            ],
            callable_fn=workspace_write,
        )

        def workspace_delete_file(path: str) -> dict:
            guard = _guard(flags, "allow_write")
            if guard:
                return {"success": False, "error": guard}
            try:
                candidate = _safe_join(root, path)
                if _is_protected_root_file(root, candidate):
                    return {
                        "success": False,
                        "error": f"Refusing to delete protected anatomy file: {path}",
                    }
                if not candidate.is_file():
                    return {"success": False, "error": f"Not a file: {path}"}
                candidate.unlink()
                return _success(path=path)
            except Exception as exc:
                return _failure(exc)

        tools["workspace_delete_file"] = _tool(
            "workspace_delete_file",
            "Delete a single file in the workspace. Refuses handbag.yaml, "
            "SOUL.md and icon.* at the root.",
            parameters=[
                {"name": "path", "type": "str", "description": "Relative file path.", "optional": False},
            ],
            output=[
                {"name": "success", "type": "bool", "description": "Whether the call succeeded."},
                {"name": "path", "type": "str", "description": "Deleted relative path."},
                {"name": "error", "type": "str", "description": "Error message when failed."},
            ],
            callable_fn=workspace_delete_file,
        )

        def workspace_write_soul(content: str) -> dict:
            guard = _guard(flags, "allow_write")
            if guard:
                return {"success": False, "error": guard}
            try:
                personality_builder.write_soul(root, content)
                return _success()
            except Exception as exc:
                return _failure(exc)

        tools["workspace_write_soul"] = _tool(
            "workspace_write_soul",
            "Replace the contents of the personality's SOUL.md.",
            parameters=[
                {"name": "content", "type": "str", "description": "New SOUL.md text.", "optional": False},
            ],
            output=[
                {"name": "success", "type": "bool", "description": "Whether the call succeeded."},
                {"name": "error", "type": "str", "description": "Error message when failed."},
            ],
            callable_fn=workspace_write_soul,
        )

        def workspace_update_manifest(
            display_name: Optional[str] = None,
            description: Optional[str] = None,
            author: Optional[str] = None,
            category: Optional[str] = None,
        ) -> dict:
            guard = _guard(flags, "allow_write")
            if guard:
                return {"success": False, "error": guard}
            try:
                updated = personality_builder.update_manifest(
                    root,
                    display_name=display_name,
                    description=description,
                    author=author,
                    category=category,
                )
                payload = updated if isinstance(updated, dict) else {}
                return _success(**payload)
            except Exception as exc:
                return _failure(exc)

        tools["workspace_update_manifest"] = _tool(
            "workspace_update_manifest",
            "Update metadata fields in handbag.yaml. Only provided fields change.",
            parameters=[
                {"name": "display_name", "type": "str", "description": "Display name.", "optional": True},
                {"name": "description", "type": "str", "description": "Description.", "optional": True},
                {"name": "author", "type": "str", "description": "Author.", "optional": True},
                {"name": "category", "type": "str", "description": "Category.", "optional": True},
            ],
            output=[
                {"name": "success", "type": "bool", "description": "Whether the call succeeded."},
                {"name": "error", "type": "str", "description": "Error message when failed."},
            ],
            callable_fn=workspace_update_manifest,
        )

        def workspace_create_skill(name: str, content: str = "") -> dict:
            guard = _guard(flags, "allow_write")
            if guard:
                return {"success": False, "error": guard}
            try:
                result = personality_builder.create_skill(root, name, content)
                payload = result if isinstance(result, dict) else {}
                return _success(**payload)
            except Exception as exc:
                return _failure(exc)

        tools["workspace_create_skill"] = _tool(
            "workspace_create_skill",
            "Create a skill bundle at skills/<slug>/SKILL.md.",
            parameters=[
                {"name": "name", "type": "str", "description": "Skill name.", "optional": False},
                {"name": "content", "type": "str", "description": "Initial SKILL.md body.", "optional": True},
            ],
            output=[
                {"name": "success", "type": "bool", "description": "Whether the call succeeded."},
                {"name": "error", "type": "str", "description": "Error message when failed."},
            ],
            callable_fn=workspace_create_skill,
        )

        def workspace_delete_bundle(kind: str, name: str) -> dict:
            if kind == "tools":
                guard = _guard(flags, "allow_toolsets")
            elif kind == "skills":
                guard = _guard(flags, "allow_write")
            else:
                return {"success": False, "error": f"kind must be one of {_VALID_BUNDLE_KINDS}"}
            if guard:
                return {"success": False, "error": guard}
            try:
                personality_builder.delete_bundle(root, kind, name)
                return _success(kind=kind, name=name)
            except Exception as exc:
                return _failure(exc)

        tools["workspace_delete_bundle"] = _tool(
            "workspace_delete_bundle",
            "Delete a skill or tool bundle by kind and name.",
            parameters=[
                {
                    "name": "kind",
                    "type": "str",
                    "description": "'skills' or 'tools'.",
                    "optional": False,
                },
                {"name": "name", "type": "str", "description": "Bundle name.", "optional": False},
            ],
            output=[
                {"name": "success", "type": "bool", "description": "Whether the call succeeded."},
                {"name": "kind", "type": "str", "description": "The bundle kind."},
                {"name": "name", "type": "str", "description": "The bundle name."},
                {"name": "error", "type": "str", "description": "Error message when failed."},
            ],
            callable_fn=workspace_delete_bundle,
        )

    # -- toolset creation (gated by allow_toolsets) -------------------------

    if flags["allow_toolsets"]:

        def workspace_create_toolset(name: str, content: str = "") -> dict:
            guard = _guard(flags, "allow_toolsets")
            if guard:
                return {"success": False, "error": guard}
            try:
                result = personality_builder.create_toolset(root, name, content)
                payload = result if isinstance(result, dict) else {}
                return _success(**payload)
            except Exception as exc:
                return _failure(exc)

        tools["workspace_create_toolset"] = _tool(
            "workspace_create_toolset",
            "Create a tool bundle at tools/<slug>/TOOLS.py.",
            parameters=[
                {"name": "name", "type": "str", "description": "Toolset name.", "optional": False},
                {"name": "content", "type": "str", "description": "Initial TOOLS.py body.", "optional": True},
            ],
            output=[
                {"name": "success", "type": "bool", "description": "Whether the call succeeded."},
                {"name": "error", "type": "str", "description": "Error message when failed."},
            ],
            callable_fn=workspace_create_toolset,
        )

    return tools