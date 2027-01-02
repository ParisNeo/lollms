
"""Studio companion personalities — one real handbag per studio.

Every studio companion (Apps, Music, Image, Voice, Comic, Personality) is a
**fully-fledged LoLLMS personality**: a handbag folder holding a
``handbag.yaml``, a ``SOUL.md`` system prompt, skills documenting the studio
workflow, and toolsets under ``tools/<slug>/TOOLS.py`` carrying the studio's
own tools (console reader, asset inspector, texture generator, ...).

This module owns the *studio* half of that contract:

* ``ensure_studio_handbag(profile_id)`` — idempotently seed the handbag
  (manifest, soul, skills, toolsets) into the global personalities root, never
  overwriting a user-customised file;
* ``get_studio_personality(discussion, user, db)`` — resolve the handbag that
  belongs to a project discussion and load it as a runtime personality.

``backend/generation/llm.py`` therefore stays a pure chat engine: it asks this
service which personality to use and chats with it. No studio tool is ever
constructed inside the generation loop.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from ascii_colors import ASCIIColors

from backend.personalities import (
    global_personalities_root,
    load_personality_from_handbag,
)
from backend.studio_companion import STUDIO_COMPANION_PROFILES
from backend.studio_tool_sources import TOOLSET_SOURCES

# --------------------------------------------------------------------------- #
# Identity
# --------------------------------------------------------------------------- #
# Global handbag folder name per companion profile. The ``studio-`` prefix keeps
# the seeded companions distinguishable from user personalities in the catalog.
HAND_BAG_SLUGS: Dict[str, str] = {
    "apps": "studio-apps-companion",
    "music": "studio-music-companion",
    "image": "studio-image-companion",
    "voice": "studio-voice-companion",
    "comic": "studio-comic-companion",
    "personality": "studio-personality-companion",
}

# discussion metadata key -> companion profile id.
#
# Mirrors the profile mapping already published by
# ``backend.studio_companion.discussion_profile_id`` (a project kind metadata
# key), so a project discussion always resolves to the same profile the UI shows.
_PROJECT_KIND_KEYS: Tuple[Tuple[str, str], ...] = (
    ("app_project_kind", "apps"),
    ("music_project_kind", "music"),
    ("image_project_kind", "image"),
    ("voice_project_kind", "voice"),
    ("comic_project_kind", "comic"),
    ("personality_project_kind", "personality"),
)


def handbag_slug_for(profile_id: str) -> Optional[str]:
    """Return the global handbag folder name for a companion profile."""
    return HAND_BAG_SLUGS.get(str(profile_id or "").strip().lower())


def profile_id_for_discussion(discussion: Any) -> Optional[str]:
    """Resolve the companion profile id a project discussion belongs to."""
    meta = getattr(discussion, "metadata", None) or {}
    for key, profile_id in _PROJECT_KIND_KEYS:
        value = meta.get(key)
        if not value:
            continue
        # ``voice_project_kind`` carries the voice studio sub-kind
        # ("visualizer"/"meeting"); any truthy value means the voice companion.
        return profile_id
    return None


# --------------------------------------------------------------------------- #
# Handbag content
# --------------------------------------------------------------------------- #
def _manifest_for(profile_id: str) -> str:
    profile = STUDIO_COMPANION_PROFILES.get(profile_id, {})
    title = str(profile.get("title") or f"{profile_id.title()} Companion")
    mission = str(profile.get("mission") or "").strip().splitlines()
    summary = mission[0] if mission else f"The {profile_id} studio companion."
    return (
        f"name: {title}\n"
        f"description: {summary}\n"
        "author: LoLLMS\n"
        "category: Studio Companion\n"
    )


def _soul_for(profile_id: str) -> str:
    profile = STUDIO_COMPANION_PROFILES.get(profile_id, {})
    title = str(profile.get("title") or f"{profile_id.title()} Companion")
    mission = str(profile.get("mission") or "").strip()
    extra_tools = [str(t) for t in (profile.get("extraTools") or [])]

    lines: List[str] = [f"# {title}", ""]
    if mission:
        lines += [mission, ""]

    if extra_tools:
        lines += ["## What you can do", ""]
        lines += [f"- {tool}" for tool in extra_tools]
        lines.append("")

    lines += [
        "## How you work",
        "",
        "- You operate on the live project owned by this discussion; never ask the",
        "  user to paste code you can read yourself.",
        "- Use your tools to SEE the result of your work before declaring it done.",
        "- Keep changes minimal, verified and explained.",
        "",
    ]
    return "\n".join(lines)


# Skills shipped with each companion: slug -> SKILL.md body.
_SKILLS: Dict[str, Dict[str, str]] = {
    "apps": {
        "debugging-apps": """\
---
name: debugging-apps
description: How the Apps companion finds and fixes runtime problems in the running preview.
---

# Debugging an app

1. **Look first.** `read_app_console` returns the browser console captured from
   the served preview: JavaScript errors, uncaught exceptions, unhandled
   promise rejections and failed network requests.
2. **Reload when needed.** `start_app_and_check` clears the buffer, asks the
   browser to reload the preview, waits for the app to boot and returns the
   console. Use it right after an edit.
3. **Slow async steps.** `wait_app_console` reads again without reloading, so a
   delayed failure has time to happen.
4. **Visual problems.** `capture_app_screenshot` returns the rendered preview;
   combine it with the console report when the layout (not the logic) is wrong.
5. Only after the console is clean, report the fix to the user.
""",
        "working-with-assets": """\
---
name: working-with-assets
description: How the Apps companion creates and verifies the binary assets an app uses.
---

# Working with assets

- `list_app_assets` enumerates textures, models and audio with their real shape
  (image dimensions, power-of-two verdict, glTF counts, referenced or not).
- `inspect_asset` looks at ONE file in depth before code depends on it.
- `generate_app_texture` creates a texture through the image binding, wrapped in
  material constraints so the result tiles, and writes it into the app's served
  assets. Sizes snap to 256/512/1024.
- `generate_app_icon` / `set_app_icon_svg` set the app icon.
- Never reference an asset you have not confirmed exists.
""",
    },
}


def _toolsets_for(profile_id: str) -> Dict[str, str]:
    """Toolset sources seeded into this companion's handbag."""
    return dict(TOOLSET_SOURCES.get(profile_id) or {})


# --------------------------------------------------------------------------- #
# Seeding
# --------------------------------------------------------------------------- #
def ensure_studio_handbag(profile_id: str) -> Optional[Path]:
    """Seed (idempotently) the global handbag of one studio companion.

    Files are only written when missing, so a user who customises the SOUL or a
    toolset keeps their edits. Returns the handbag path (``None`` for an unknown
    profile).
    """
    profile = str(profile_id or "").strip().lower()
    slug = handbag_slug_for(profile)
    if not slug:
        return None

    root = global_personalities_root()
    root.mkdir(parents=True, exist_ok=True)
    target = root / slug
    target.mkdir(parents=True, exist_ok=True)

    manifest = target / "handbag.yaml"
    if not manifest.is_file():
        manifest.write_text(_manifest_for(profile), encoding="utf-8")

    soul = target / "SOUL.md"
    if not soul.is_file():
        soul.write_text(_soul_for(profile), encoding="utf-8")

    for skill_slug, body in (_SKILLS.get(profile) or {}).items():
        skill_dir = target / "skills" / skill_slug
        skill_dir.mkdir(parents=True, exist_ok=True)
        entry = skill_dir / "SKILL.md"
        if not entry.is_file():
            entry.write_text(body, encoding="utf-8")

    for toolset_slug, source in _toolsets_for(profile).items():
        bundle = target / "tools" / toolset_slug
        bundle.mkdir(parents=True, exist_ok=True)
        entry = bundle / "TOOLS.py"
        _write_generated(entry, source)

    _stamp_generated_version(target)
    return target


# Marker file holding the generator version last written into the handbag.
_GENERATED_VERSION_FILE = ".studio_companion_version"
# Bump when a seeded toolset changes shape, so shipped tool *names* stay in
# sync with the docs on already-created companions. A user who edited a seeded
# file keeps their edit; an untouched generated file is replaced.
_GENERATOR_VERSION = 5


def _write_generated(entry: Path, source: str) -> None:
    """Write a seeded file, replacing only an unmodified older generation.

    A missing file is created. An existing file is replaced ONLY when it still
    matches the previously generated content (a stale companion from an older
    version of the platform); a file the user has customised is preserved.
    """
    if not entry.is_file():
        entry.write_text(source, encoding="utf-8")
        return
    try:
        current = entry.read_text(encoding="utf-8")
    except OSError:
        return
    if current == source:
        return
    if _looks_generated(entry.name, current):
        entry.write_text(source, encoding="utf-8")


def _looks_generated(entry_name: str, content: str) -> bool:
    """True when ``content`` is unmodified platform-generated toolset source."""
    if entry_name == "TOOLS.py":
        return (
            "def tool_" in content
            or "def read_app_console(" in content     # pre-prefix generation
            or "def generate_app_texture(" in content
        )
    return False


def _stamp_generated_version(target: Path) -> None:
    try:
        stamp = target / _GENERATED_VERSION_FILE
        current = stamp.read_text(encoding="utf-8").strip() if stamp.is_file() else ""
        if current != str(_GENERATOR_VERSION):
            stamp.write_text(str(_GENERATOR_VERSION), encoding="utf-8")
    except OSError:
        pass


def ensure_all_studio_handbags() -> List[Path]:
    """Seed every known studio companion handbag (idempotent)."""
    seeded: List[Path] = []
    for profile_id in HAND_BAG_SLUGS:
        try:
            path = ensure_studio_handbag(profile_id)
            if path is not None:
                seeded.append(path)
        except Exception as exc:
            ASCIIColors.warning(
                f"[studio_personality] could not seed '{profile_id}' handbag: {exc}"
            )
    return seeded


# --------------------------------------------------------------------------- #
# Runtime resolution
# --------------------------------------------------------------------------- #
def studio_handbag_path(profile_id: str) -> Optional[Path]:
    """Resolve the handbag folder of a companion profile (seeding it if absent)."""
    slug = handbag_slug_for(profile_id)
    if not slug:
        return None
    path = global_personalities_root() / slug
    manifest = path / "handbag.yaml"
    stamp = path / _GENERATED_VERSION_FILE
    current_version = ""
    try:
        if stamp.is_file():
            current_version = stamp.read_text(encoding="utf-8").strip()
    except OSError:
        current_version = ""

    # Re-seed when the handbag is absent OR was generated by an older version of
    # the platform: an unmodified generated TOOLS.py is replaced (a user-edited
    # file is preserved), so shipped tool signatures stay in sync with the
    # runtime without a manual reset.
    if not manifest.is_file() or current_version != str(_GENERATOR_VERSION):
        ensure_studio_handbag(profile_id)
    return path if path.is_dir() else None


def get_studio_personality(
    discussion: Any,
    user: Any = None,
    db: Any = None,
    lollms_client: Any = None,
):
    """Load the studio companion personality a project discussion belongs to.

    Returns ``None`` for a plain (non-studio) discussion, so the caller keeps
    its normal personality resolution. The loaded personality carries the
    companion's SOUL, its skills and — mounted by lollms_client — its toolsets.
    """
    profile_id = profile_id_for_discussion(discussion)
    if not profile_id:
        return None

    path = studio_handbag_path(profile_id)
    if path is None:
        ASCIIColors.warning(
            f"[studio_personality] no handbag for companion profile '{profile_id}'."
        )
        return None

    user_id = str(getattr(user, "username", "") or "").strip() or None
    return load_personality_from_handbag(
        path, user_id=user_id, lollms_client=lollms_client
    )
