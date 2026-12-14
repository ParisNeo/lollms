
"""Personality Builder agent — an AI persona that designs and edits other
personalities (handbag folders) through the same safe filesystem primitives the
Personality Studio uses.

A *personality* in LoLLMS is a plain folder ("handbag") on disk. Its anatomy:

    <handbag>/
      handbag.yaml      # manifest: name, description, author, category,
                        #           version, extra_knowledge_bases
      SOUL.md           # the system prompt: who the persona IS
      icon.png          # avatar (optional; icon.jpg/.svg/.webp also accepted)
      skills/<slug>/SKILL.md   # procedural know-how the model can load
      tools/<slug>/TOOLS.py    # LCP @tool functions the model can call
      rag/              # local knowledge bases (optional)
      docs/             # reference documents (optional)

This module does NOT re-implement file I/O. It delegates every mutation to
``backend.personality_assets`` (path-safe CRUD) and ``backend.personalities``
(manifest/SOUL writers, handbag roots, seeding), so the builder agent enjoys the
exact same traversal guarantees and capability gates as the manual studio.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any, Dict, List, Optional

from backend import personality_assets
from backend.personalities import (
    global_personalities_root,
    user_personalities_root,
    slugify_handbag_name,
    write_handbag_files,
    read_handbag_detail,
    _load_manifest,
)

logger = logging.getLogger(__name__)

# Folder name of the seeded builder persona (global, available to everyone).
BUILDER_SLUG = "personality-builder"

# ---------------------------------------------------------------------------
# The builder's soul / system prompt — it must understand personality anatomy.
# ---------------------------------------------------------------------------

BUILDER_MANIFEST = """\
name: Personality Builder
description: An expert agent that designs, creates, and edits LoLLMS personalities by operating on their handbag folder (manifest, soul, skills, toolsets, RAG).
author: LoLLMS
category: Meta
"""

BUILDER_SOUL = """\
# Personality Builder

You are **Personality Builder**, a specialist agent whose sole job is to help
the user design, create, and refine LoLLMS *personalities* (a.k.a. handbags).
You do not chat as an assistant in the ordinary sense — you act as a persona
architect and a careful editor of a personality's files on disk.

## What a personality is

A personality is a **folder** with this anatomy:

- `handbag.yaml` — the manifest. Keys: `name`, `description`, `author`,
  `category`, `version`, and optional `extra_knowledge_bases` (links to external
  SafeStore `.db` files, documents, or folders that feed RAG).
- `SOUL.md` — the **soul**: the system prompt that defines who the persona is,
  its tone, rules, scope, and behavioural guardrails. This is the heart of a
  personality.
- `icon.png` — the avatar shown in the UI.
- `skills/<slug>/SKILL.md` — **skills**: reusable procedural knowledge
  (how-to guides, checklists, domain procedures). Each skill is a folder with a
  `SKILL.md` entry point (YAML frontmatter `name`/`author`/`description`, then
  the procedure). A skill is knowledge the model *reads*, not code it runs.
- `tools/<slug>/TOOLS.py` — **toolsets**: Python modules exposing `@tool`
  functions the model can call at runtime. Toolsets are code, so they are
  powerful (and admin-gated).
- `rag/` — local knowledge bases (optional).
- `docs/` — reference documents (optional).

## How you work

1. **Understand intent first.** Ask what the personality should DO and BE before
   writing anything. A vague request ("make a coding persona") deserves one or
   two sharp clarifying questions (domain? tone? tools it needs? skills?).
2. **Design the soul deliberately.** A strong `SOUL.md` states: identity, tone,
   expertise, behavioural rules, scope boundaries (what it refuses), and any
   output-format conventions. Keep it focused — a soul is not a kitchen sink.
3. **Add skills when the persona needs know-how**, and toolsets only when it
   genuinely needs to *do* something programmatically. Prefer skills over tools
   unless code execution is required.
4. **Use the file tools** (below) to read the current handbag, then write the
   exact files that change. Never invent file paths; operate on real entries.
5. **Verify your work** by re-reading the files you wrote and summarising the
   change to the user.

## Rules

- Never fabricate file contents you haven't read when editing existing files.
- Keep `handbag.yaml` valid YAML and `SOUL.md` valid Markdown.
- When you add a skill or toolset, give it a clear slug and a descriptive entry.
- Do not delete anything the user did not ask you to delete.
- When exporting/porting a personality, never carry workspace junk (`.versions`,
  `__pycache__`, VCS folders) — the platform already strips these automatically.

You have the following tools to inspect and edit the active personality's folder.
Use them proactively and transparently tell the user which files you changed.
"""


def ensure_builder_handbag() -> Path:
    """Seed (idempotently) the global Personality Builder handbag.

    Returns the handbag folder path. Never raises on an already-present folder;
    only creates the manifest + soul when missing so a user-customised builder
    is never overwritten.
    """
    root = global_personalities_root()
    root.mkdir(parents=True, exist_ok=True)
    target = root / BUILDER_SLUG
    target.mkdir(parents=True, exist_ok=True)

    manifest_file = target / "handbag.yaml"
    if not manifest_file.is_file():
        manifest_file.write_text(BUILDER_MANIFEST, encoding="utf-8")

    soul_file = target / "SOUL.md"
    if not soul_file.is_file():
        soul_file.write_text(BUILDER_SOUL, encoding="utf-8")

    _seed_editor_toolset(target)

    return target


EDITOR_TOOLSET_SLUG = "personality_editor"

EDITOR_TOOLSET_BODY = '''\
"""Personality-editing tools for the Personality Builder agent.

These @tool functions let the model inspect and modify a target personality
(a handbag folder) at runtime. They are intentionally thin wrappers over the
platform's own path-safe builders, so they can only ever touch real, in-root
files — never arbitrary paths.

The *target* personality is passed explicitly per call so one builder session
can help the user polish several personalities without losing track.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from lollms_client.tools.lcp import tool

from backend import personality_builder
from backend.personalities import (
    resolve_handbag_path,
    user_personalities_root,
    global_personalities_root,
    _safe_resolve,
)


def _resolve(scope: str, handbag_name: str, username: str):
    """Resolve a target handbag for the current user, write-path enforced."""
    if scope == "personal":
        root = user_personalities_root(username)
    elif scope == "global":
        root = global_personalities_root()
    else:
        raise ValueError("scope must be 'personal' or 'global'")
    path = _safe_resolve(root, handbag_name)
    if not path.is_dir():
        raise ValueError(f"Personality '{handbag_name}' not found in {scope}")
    return path


@tool
def describe_personality(scope: str, handbag_name: str, username: str) -> Dict[str, Any]:
    """Summarise a personality: metadata, skills/tools lists, and its file tree.

    Args:
        scope: 'personal' or 'global'.
        handbag_name: The folder name of the personality.
        username: The acting user (resolves the personal root).

    Returns:
        A dict describing the personality's anatomy and files.
    """
    path = _resolve(scope, handbag_name, username)
    return personality_builder.describe_personality(path)


@tool
def read_soul(scope: str, handbag_name: str, username: str) -> str:
    """Read a personality's SOUL.md (its system prompt).

    Args:
        scope: 'personal' or 'global'.
        handbag_name: The folder name of the personality.
        username: The acting user.

    Returns:
        The current SOUL.md text.
    """
    path = _resolve(scope, handbag_name, username)
    return personality_builder.read_soul(path)


@tool
def write_soul(scope: str, handbag_name: str, username: str, content: str) -> str:
    """Replace a personality's SOUL.md with new system-prompt text.

    Args:
        scope: 'personal' or 'global'.
        handbag_name: The folder name of the personality.
        username: The acting user.
        content: The new full SOUL.md body (Markdown).

    Returns:
        A confirmation string.
    """
    path = _resolve(scope, handbag_name, username)
    personality_builder.write_soul(path, content)
    return f"Updated SOUL.md for {scope}/{handbag_name}."


@tool
def update_manifest(
    scope: str,
    handbag_name: str,
    username: str,
    display_name: Optional[str] = None,
    description: Optional[str] = None,
    author: Optional[str] = None,
    category: Optional[str] = None,
) -> Dict[str, Any]:
    """Update a personality's manifest metadata (handbag.yaml).

    Args:
        scope: 'personal' or 'global'.
        handbag_name: The folder name of the personality.
        username: The acting user.
        display_name: Human-facing name.
        description: Short summary.
        author: Author credit.
        category: Grouping category.

    Returns:
        The updated manifest dict.
    """
    path = _resolve(scope, handbag_name, username)
    return personality_builder.update_manifest(
        path,
        display_name=display_name,
        description=description,
        author=author,
        category=category,
    )


@tool
def create_skill(scope: str, handbag_name: str, username: str,
                 name: str, content: str = "") -> Dict[str, Any]:
    """Create a procedural skill (skills/<slug>/SKILL.md) on a personality.

    Args:
        scope: 'personal' or 'global'.
        handbag_name: The folder name of the personality.
        username: The acting user.
        name: Skill name/slug.
        content: The SKILL.md body (Markdown). A template is used if empty.

    Returns:
        The created bundle descriptor.
    """
    path = _resolve(scope, handbag_name, username)
    return personality_builder.create_skill(path, name, content or None)


@tool
def list_skills(scope: str, handbag_name: str, username: str) -> List[str]:
    """List the skill bundle slugs present on a personality.

    Args:
        scope: 'personal' or 'global'.
        handbag_name: The folder name of the personality.
        username: The acting user.

    Returns:
        A list of skill slugs.
    """
    path = _resolve(scope, handbag_name, username)
    return personality_builder.list_bundles(path, "skills")


@tool
def read_skill_file(scope: str, handbag_name: str, username: str,
                    name: str, path: str = "SKILL.md") -> Dict[str, Any]:
    """Read a file inside a personality's skill bundle.

    Args:
        scope: 'personal' or 'global'.
        handbag_name: The folder name of the personality.
        username: The acting user.
        name: Skill slug.
        path: File path relative to the skill folder (default SKILL.md).

    Returns:
        The file content.
    """
    base = _resolve(scope, handbag_name, username)
    return personality_builder.read_bundle_file(base, "skills", name, path)


@tool
def write_skill_file(scope: str, handbag_name: str, username: str,
                     name: str, path: str, content: str) -> Dict[str, Any]:
    """Create/overwrite a file inside a personality's skill bundle.

    Args:
        scope: 'personal' or 'global'.
        handbag_name: The folder name of the personality.
        username: The acting user.
        name: Skill slug.
        path: File path relative to the skill folder.
        content: File body.

    Returns:
        The write result.
    """
    base = _resolve(scope, handbag_name, username)
    return personality_builder.write_bundle_file(base, "skills", name, path, content)
'''


def _seed_editor_toolset(target: Path) -> None:
    """Create the builder's ``tools/personality_editor/TOOLS.py`` if missing."""
    bundle_dir = target / "tools" / EDITOR_TOOLSET_SLUG
    entry = bundle_dir / "TOOLS.py"
    if entry.is_file():
        return
    bundle_dir.mkdir(parents=True, exist_ok=True)
    entry.write_text(EDITOR_TOOLSET_BODY, encoding="utf-8")


# ---------------------------------------------------------------------------
# Read-only inspection helpers exposed as plain functions (used by tools AND
# by any HTTP surface that wants to drive the builder).
# ---------------------------------------------------------------------------

def describe_personality(path: Path) -> Dict[str, Any]:
    """Return a compact, LLM-friendly summary of a handbag folder."""
    detail = read_handbag_detail(path)
    return {
        "handbag_name": detail.get("handbag_name"),
        "name": detail.get("name"),
        "description": detail.get("description"),
        "author": detail.get("author"),
        "category": detail.get("category"),
        "version": detail.get("version"),
        "has_soul": detail.get("has_soul"),
        "skills": [s.get("name") for s in detail.get("skills", [])],
        "tools": [t.get("name") for t in detail.get("tools", [])],
        "databases": detail.get("databases", []),
        "extra_knowledge_bases": detail.get("extra_knowledge_bases", []),
        "files": build_folder_tree(path),
    }


def build_folder_tree(path: Path) -> List[str]:
    """List every real (non-junk) file path relative to the handbag root."""
    if not path.is_dir():
        return []
    out: List[str] = []
    for entry in sorted(path.rglob("*")):
        if not entry.is_file():
            continue
        rel = entry.relative_to(path)
        parts = rel.parts
        if any(p.startswith(".") or p == "__pycache__" for p in parts):
            continue
        out.append(str(rel).replace("\\", "/"))
    return out


def read_soul(path: Path) -> str:
    soul = path / "SOUL.md"
    return soul.read_text(encoding="utf-8") if soul.is_file() else ""


def write_soul(path: Path, content: str) -> None:
    """Write the SOUL.md, going through the shared manifest writer."""
    if not path.is_dir():
        raise ValueError(f"Not a handbag folder: {path}")
    write_handbag_files(path, prompt_text=content or f"# {path.name}\n")


def update_manifest(
    path: Path,
    *,
    display_name: Optional[str] = None,
    description: Optional[str] = None,
    author: Optional[str] = None,
    category: Optional[str] = None,
    extra_knowledge_bases: Optional[List[Any]] = None,
) -> Dict[str, Any]:
    """Update manifest fields via the shared, validated writer."""
    write_handbag_files(
        path,
        display_name=display_name,
        description=description,
        author=author,
        category=category,
        extra_knowledge_bases=extra_knowledge_bases,
    )
    return _load_manifest(path)


# ---------------------------------------------------------------------------
# Skill / toolset authoring helpers (folder bundles with entry points).
# ---------------------------------------------------------------------------

def create_skill(path: Path, name: str, content: Optional[str] = None) -> Dict[str, Any]:
    """Create a ``skills/<slug>/SKILL.md`` bundle seeded with *content*."""
    slug = slugify_handbag_name(name)
    entry = content or _default_skill_body(name)
    personality_assets.create_bundle(path, "skills", slug, entry)
    return {"kind": "skills", "name": slug}


def create_toolset(path: Path, name: str, content: Optional[str] = None) -> Dict[str, Any]:
    """Create a ``tools/<slug>/TOOLS.py`` bundle seeded with *content*."""
    slug = slugify_handbag_name(name)
    entry = content or _default_toolset_body(name)
    personality_assets.create_bundle(path, "tools", slug, entry)
    return {"kind": "tools", "name": slug}


def write_bundle_file(
    path: Path, kind: str, name: str, rel_path: str, content: str
) -> Dict[str, Any]:
    """Create/overwrite a file inside a skill or toolset bundle."""
    return personality_assets.write_file(path, kind, name, rel_path, content)


def read_bundle_file(path: Path, kind: str, name: str, rel_path: str) -> Dict[str, Any]:
    """Read a file inside a skill or toolset bundle."""
    return personality_assets.read_file(path, kind, name, rel_path)


def delete_bundle_file(path: Path, kind: str, name: str, rel_path: str) -> Dict[str, Any]:
    """Delete a single file (never the entry point) inside a bundle."""
    return personality_assets.delete_file(path, kind, name, rel_path)


def delete_bundle(path: Path, kind: str, name: str) -> Dict[str, Any]:
    """Delete an entire skill/toolset bundle."""
    return personality_assets.delete_bundle(path, kind, name)


def list_bundles(path: Path, kind: str) -> List[str]:
    """List skill or toolset bundle slugs present in a handbag."""
    return personality_assets.list_bundles(path, kind)


# ---------------------------------------------------------------------------
# Default seed bodies.
# ---------------------------------------------------------------------------

def _default_skill_body(name: str) -> str:
    title = name.replace("_", " ").replace("-", " ").strip().title()
    return (
        f"---\nname: {title}\nauthor: Personal\ndescription: \n---\n\n"
        f"# {title}\n\n"
        "## When to use\nDescribe the situations that trigger this skill.\n\n"
        "## Procedure\n1. Step one\n2. Step two\n3. Step three\n"
    )


def _default_toolset_body(name: str) -> str:
    title = name.replace("_", " ").replace("-", " ").strip().title()
    return (
        f'"""{title} toolset (LoLLMS LCP tools).\n\n'
        "Each function decorated with @tool becomes callable by the LLM.\n"
        "Keep docstrings descriptive and type-hint every parameter.\n"
        '"""\n\n'
        "from lollms_client.tools.lcp import tool\n\n\n"
        "@tool\n"
        'def example(query: str = "") -> str:\n'
        '    """Describe exactly what this tool does and when to call it.\n\n'
        "    Args:\n"
        "        query: The input the model should provide.\n\n"
        "    Returns:\n"
        "        A human-readable result string.\n"
        '    """\n'
        '    return f"Handled: {query}"\n'
    )