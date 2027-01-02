
"""Shared studio companion registry (backend side of the unified companion UI).

Mirrors ``frontend/webui/src/utils/studioCompanionProfiles.js``: the ONE thing
that differs between studio companions is their profile — mission, relevant
capability flags and the studio-specific extra tools they own. Everything else
(the overlay UI) is shared.

This module is the canonical server-side description so:
  * a studio can seed its companion config on discussion creation
    (``seed_studio_companion``) with the right forced capabilities,
  * the per-turn generator can append the studio mission to the companion's
    system context (``mission_for_discussion``),
  * the frontend can fetch the profiles instead of hard-coding them.

It deliberately reuses ``apps_studio_templates.read_companion`` / ``write_companion``
so there is a single companion-config storage key (``metadata.companion_config``).
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

# profile_id -> metadata used to seed + describe a studio companion.
STUDIO_COMPANION_PROFILES: Dict[str, Dict[str, Any]] = {
    "apps": {
        "id": "apps",
        "title": "Apps Companion",
        "icon": "🧩",
        "accent": "indigo",
        "project_label": "App",
        "discussion_metadata_key": "app_project_slug",
        "mission": (
            "You are the Apps Studio companion. You write, edit, run and test the app "
            "inside its sandboxed workspace: create and patch files, read the console "
            "output, inspect the running preview and generated assets, fix runtime "
            "errors, and iterate until the app works end to end."
        ),
        "capability_groups": ["conversation", "images", "media", "vision", "tools", "advanced"],
        "default_capabilities": [
            "artefacts_enabled",
            "auto_activate_artefacts",
            "enable_code_execution",
            "inline_widgets_enabled",
        ],
        "extra_tools": [
            "read/write/patch app files in the project workspace",
            "run the app sandbox and read its console output",
            "open the preview and inspect the rendered page",
            "list and inspect binary assets (textures, images, glTF/GLB models)",
            "generate textures via the image binding",
        ],
    },
    "music": {
        "id": "music",
        "title": "Music Companion",
        "icon": "🎵",
        "accent": "fuchsia",
        "project_label": "Track",
        "mission": (
            "You are the Music Studio companion. You craft lyrics, refine style "
            "descriptions, plan arrangements and iterate on generated tracks with the "
            "music binding."
        ),
        "capability_groups": ["conversation", "media", "tools"],
        "default_capabilities": ["enable_generate_music", "enable_edit_music"],
        "extra_tools": [
            "generate instrumental music (TTM)",
            "generate songs with lyrics (TTM)",
            "edit / extend an existing track",
        ],
    },
    "image": {
        "id": "image",
        "title": "Image Companion",
        "icon": "🎨",
        "accent": "pink",
        "project_label": "Image",
        "discussion_metadata_key": "image_project_kind",
        "mission": (
            "You are the Image Studio companion. You generate, edit and inspect images: "
            "analyse composition, colour and detail, composite several images into one, "
            "build masks/collages, and refine prompts until the result matches the brief."
        ),
        "capability_groups": ["conversation", "images", "vision", "tools"],
        "default_capabilities": [
            "image_generation_enabled",
            "image_editing_enabled",
            "enable_vlm_query",
        ],
        "extra_tools": [
            "generate images (TTI) and edit existing ones",
            "inspect an image: dimensions, format, dominant colours, detailed description",
            "composite multiple images into a single canvas",
            "apply masks, crops, resizes and colour adjustments",
        ],
    },
    "voice": {
        "id": "voice",
        "title": "Voice Companion",
        "icon": "🎙️",
        "accent": "emerald",
        "project_label": "Voice Project",
        "discussion_metadata_key": "voice_project_kind",
        "mission": (
            "You are the Voice Studio companion. You synthesise speech, transcribe audio "
            "with timestamps, and build an HTML visualisation that stays in sync with the "
            "audio using the timed transcription. You can run that visualisation and "
            "record it into a video in the requested format (landscape or short/vertical)."
        ),
        "capability_groups": ["conversation", "media", "vision", "tools"],
        "default_capabilities": [
            "enable_synthesize_speech",
            "enable_generate_music",
            "enable_edit_music",
            "enable_stt",
        ],
        "extra_tools": [
            "synthesize speech from text (TTS)",
            "transcribe audio with word/segment timestamps (STT)",
            "build an HTML visualisation synced to the audio via the timed transcript",
            "run the visualisation and record it to a video (landscape 16:9 or short 9:16)",
        ],
    },
    "comic": {
        "id": "comic",
        "title": "Comic Companion",
        "icon": "💥",
        "accent": "amber",
        "project_label": "Comic Book",
        "discussion_metadata_key": "comic_project_kind",
        "mission": (
            "You are the Comic Studio companion. You convert a storyboard into finished "
            "comic pages: lay out panels, write lettering and captions, and build "
            "consistent characters that stay on-model across every page so the whole "
            "book can be generated consistently."
        ),
        "capability_groups": ["conversation", "images", "vision", "tools"],
        "default_capabilities": [
            "image_generation_enabled",
            "image_editing_enabled",
            "enable_vlm_query",
        ],
        "extra_tools": [
            "convert a storyboard into laid-out comic pages",
            "create and edit characters with a consistent design sheet",
            "generate panels keeping characters on-model",
            "build the whole book as PDF / CBZ / ZIP / HTML",
        ],
    },
    "personality": {
        "id": "personality",
        "title": "Personality Companion",
        "icon": "🎭",
        "accent": "violet",
        "project_label": "Personality",
        "discussion_metadata_key": "personality_project_kind",
        "mission": (
            "You are the Personality Studio companion. You help author the persona: soul, "
            "tone, skills and tools, keeping everything consistent with the personality "
            "handbag on disk."
        ),
        "capability_groups": ["conversation", "skills", "tools", "advanced"],
        "default_capabilities": ["artefacts_enabled"],
        "extra_tools": [
            "edit the personality soul and manifest",
            "create skills and toolsets for the persona",
        ],
    },
}

# Map a studio's project-kind metadata key -> companion profile id, so the
# generator can resolve the mission for any project discussion automatically.
PROFILE_BY_METADATA_KEY: Dict[str, str] = {
    meta_key: profile["id"]
    for profile in STUDIO_COMPANION_PROFILES.values()
    for meta_key in ([profile["discussion_metadata_key"]] if profile.get("discussion_metadata_key") else [])
}


def list_profiles() -> List[Dict[str, Any]]:
    """Public list of every studio companion profile."""
    return [
        {
            "id": p["id"],
            "title": p["title"],
            "icon": p["icon"],
            "accent": p["accent"],
            "project_label": p["project_label"],
            "mission": p["mission"],
            "capability_groups": p["capability_groups"],
            "default_capabilities": p["default_capabilities"],
            "extra_tools": p["extra_tools"],
        }
        for p in STUDIO_COMPANION_PROFILES.values()
    ]


def get_profile(profile_id: str) -> Optional[Dict[str, Any]]:
    return STUDIO_COMPANION_PROFILES.get(str(profile_id or "").lower())


def mission_for_discussion(discussion) -> str:
    """Return the companion mission text for a project discussion (or "")."""
    metadata = getattr(discussion, "metadata", None) or {}
    for meta_key, profile_id in PROFILE_BY_METADATA_KEY.items():
        if metadata.get(meta_key):
            profile = STUDIO_COMPANION_PROFILES.get(profile_id)
            if profile:
                return profile["mission"]
    return ""


def seed_studio_companion(discussion, profile_id: str) -> Dict[str, Any]:
    """Seed a discussion's companion config AND its companion handbag.

    Two things are seeded:

    * the companion config (capability toggles + profile id) — reusing
      ``apps_studio_templates.read_companion/write_companion`` so the single
      companion-config storage key stays authoritative;
    * the companion's OWN personality handbag (``SOUL.md`` + ``handbag.yaml`` +
      skills + the studio's toolsets), through ``backend.studio_personality``.
      The generation loop then just chats with that personality; the studio's
      tools reach the model because they live in the handbag.

    Never raises.
    """
    profile = get_profile(profile_id)
    if not profile:
        return {}
    try:
        from backend.studio_personality import ensure_studio_handbag

        ensure_studio_handbag(profile["id"])
    except Exception:
        pass
    try:
        from backend.routers.apps_studio_templates import read_companion, write_companion

        seed = read_companion(discussion)
        caps = dict(seed.get("capabilities") or {})
        caps.update({key: True for key in profile["default_capabilities"]})
        seed["capabilities"] = caps
        seed["profile"] = profile["id"]
        write_companion(discussion, seed)
        try:
            discussion.commit()
        except Exception:
            pass
        return seed
    except Exception:
        return {}
