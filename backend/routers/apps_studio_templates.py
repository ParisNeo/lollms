
# backend/routers/apps_studio_templates.py
"""
Template, theme and companion-configuration surface for Apps Studio.

Two concerns, deliberately in one router because both are "how the companion is
configured for this app":

**Design template** - a theme x blueprint x device choice, materialised into the
    project as real files (see `apps_studio_design_system`). Applying one is a
    normal file write through `_write_text_file`, so it goes through the artefact
    history and shows up in the Versions tab like any other edit.

**Companion configuration** - capability toggles and attached skills. These are
    persisted in the discussion metadata and injected into the generation
    preamble, so they actually change behaviour rather than decorating a panel.

Storage note
------------
Both live under their own metadata keys (`DESIGN_KEY`, `COMPANION_KEY`) rather
than inside the project settings dict: `_normalize_settings` whitelists known
keys, so storing them there would be silently dropped on the next read.
"""

import traceback
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from backend.models import UserAuthDetails
from backend.session import get_current_active_user
from backend.routers.apps_studio_design_system import (
    build_catalog,
    build_template_files,
    get_blueprint,
    get_device,
    get_theme,
)
from backend.routers.apps_studio_template_presets import (
    get_preset,
    normalize_feature_ids,
    preset_seed,
)

DESIGN_KEY = "app_design"
COMPANION_KEY = "companion_config"

# Capability keys the UI may toggle. Anything outside this set is rejected, so a
# malformed client cannot smuggle arbitrary keys into the prompt.
CAPABILITY_KEYS = {
    # App-build specific capabilities (drive the companion's design contract).
    "backend": "Real SQLite backend (app.backend.json + appDB)",
    "multi_file": "Split code across logical files",
    "a11y": "Enforce accessibility baseline",
    "self_verify": "Self-review the output before finishing",
    "console": "Read the runtime console when debugging",
    "images": "Generate and consume images (text-to-image)",
    "assets": "Generate and inspect art assets (TTI textures, 3D models)",
    "multiplayer": "Real-time multiplayer via platform WebSocket rooms",

    # Full chat capability flag set (mirrors capabilityRegistry.js). Each key is
    # a `users.*` column; when set here it OVERRIDES the user's own flag for the
    # companion's turns, so the settings panel controls the app build the same
    # way the composer controls a normal discussion.
    "artefacts_enabled": "Workspace artefacts",
    "auto_activate_artefacts": "Auto-activate new files",
    "note_generation_enabled": "AI notes",
    "inline_widgets_enabled": "Inline widgets",
    "form_building_enabled": "Interactive forms",
    "enable_books": "Book building",
    "skills_building_enabled": "Skill building",
    "skills_library_enabled": "Skill auto-search",
    "enable_skill_editing": "Skill editing",
    "enable_skillmaker": "Skill maker (RSI)",
    "memory_enabled": "Long-term memory",
    "auto_memory_enabled": "Auto-dream cycle",
    "enable_episodic_memory": "Episodic memory",
    "enable_deep_memory_pulling": "Deep memory pull",
    "prehydrate_rag": "Pre-hydrate RAG",
    "enable_data_tools": "Data tools",
    "image_generation_enabled": "Image generation",
    "image_editing_enabled": "Image editing",
    "powerpoint_enabled": "PowerPoint",
    "word_enabled": "Word",
    "excel_enabled": "Excel",
    "enable_pdf": "PDF tools",
    "enable_powerbi": "Power BI",
    "enable_outlook": "Outlook",
    "enable_generate_video": "Video generation",
    "enable_edit_video": "Video editing",
    "enable_generate_music": "Music generation",
    "enable_edit_music": "Music editing",
    "enable_synthesize_speech": "Text-to-speech",
    "suppress_images": "Suppress vision",
    "enable_vlm_query": "VLM query fallback",
    "enable_computer_use": "Computer use",
    "enable_code_execution": "Code execution",
    "auto_approve_python": "Auto-approve Python",
    "allow_dynamic_tools": "Dynamic tools",
    "enable_toolset_editing": "Toolset editing",
    "enable_toolsmith": "Toolsmith (RSI)",
    "compact_workspace_tree": "Compact workspace tree",
    "orchestrator_mode": "Orchestrator mode",
    "dynamic_effort": "Dynamic effort",
    "list_available_models": "Model discovery",
    "forward_artefact_chunks": "Stream artefact chunks",
    "enable_in_message_status": "In-message status",
    "clean_reasoning_at_save": "Clean reasoning",
    "verbose": "Verbose telemetry",
    "debug": "Debug toolset",
    "debug_export": "Debug export",
    "herd_mode_enabled": "Herd mode",
    "scheduler_enabled": "Task scheduler",
    "street_view_enabled": "Street view",
}

# Effort ladder mirrors the chat composer so the two behave identically.
EFFORT_LEVELS = ("none", "low", "medium", "high", "max")
DEFAULT_EFFORT: Optional[str] = None


def _trace(exc: Exception) -> None:
    print(f"[apps-studio-templates] {exc}")
    traceback.print_exc()


# --------------------------------------------------------------------------- #
# Metadata helpers
# --------------------------------------------------------------------------- #
def normalize_design(design: Any) -> Dict[str, Any]:
    """
    Coerce a design choice onto the catalog, filling gaps with defaults.

    Every id is validated here rather than at the render sites: a *partial*
    selection (for example a new-app wizard where the user picked only a theme)
    must still produce a complete, renderable triple, and an unknown id must
    never reach ``build_template_files`` and generate empty CSS.

    Two extras travel alongside the triple:

    ``preset`` - the named combination the choice came from, kept even after the
        axes are edited, so the gallery can highlight what the app started as.
        It is provenance only: it never overrides the three explicit ids.
    ``features`` - the multi-select build contract. Stored as a de-duplicated
        list of catalog ids so the palette survives a round-trip through JSON
        metadata and can be handed straight to ``build_design_brief``.
    """
    source = design if isinstance(design, dict) else {}
    preset = get_preset(source.get("preset"))
    return {
        "blueprint": get_blueprint(source.get("blueprint"))["id"],
        "theme": get_theme(source.get("theme"))["id"],
        "device": get_device(source.get("device"))["id"],
        "preset": preset["id"] if preset else "",
        "features": normalize_feature_ids(source.get("features")),
        # False until a template has actually been written to the project, which
        # is what tells the prompt "these files already exist, read them".
        "applied": bool(source.get("applied")),
    }


def read_design(discussion) -> Dict[str, Any]:
    """The stored design choice, normalised and defaulted."""
    meta = discussion.metadata or {}
    return normalize_design(meta.get(DESIGN_KEY))


def write_design(discussion, design: Dict[str, Any]) -> Dict[str, Any]:
    """Persist a design choice, normalised so the stored triple is renderable."""
    resolved = normalize_design(design)
    discussion.set_metadata_item(DESIGN_KEY, resolved)
    return resolved


def read_companion(discussion) -> Dict[str, Any]:
    """The stored companion configuration, normalised and defaulted."""
    meta = discussion.metadata or {}
    stored = meta.get(COMPANION_KEY)
    stored = stored if isinstance(stored, dict) else {}

    raw_capabilities = stored.get("capabilities")
    raw_capabilities = raw_capabilities if isinstance(raw_capabilities, dict) else {}
    # Keep ONLY the keys the client explicitly stored (whitelisted). Storing a
    # forced-False for every known key would override the user's own flags for
    # the companion; an absent key means "inherit the user's flag".
    capabilities = {
        key: bool(raw_capabilities.get(key, False))
        for key in CAPABILITY_KEYS
        if key in raw_capabilities
    }

    raw_effort = stored.get("effort")
    effort = raw_effort if raw_effort in EFFORT_LEVELS else DEFAULT_EFFORT

    raw_skills = stored.get("skills")
    skills: List[str] = []
    if isinstance(raw_skills, list):
        for entry in raw_skills:
            name = str(entry or "").strip()
            if name and name not in skills:
                skills.append(name)

    return {
        "capabilities": capabilities,
        "effort": effort,
        "skills": skills[:20],
    }


def write_companion(discussion, config: Dict[str, Any]) -> Dict[str, Any]:
    discussion.set_metadata_item(COMPANION_KEY, config)
    return config


# --------------------------------------------------------------------------- #
# Request models
# --------------------------------------------------------------------------- #
class ApplyTemplatePayload(BaseModel):
    blueprint: Optional[str] = None
    theme: Optional[str] = None
    device: Optional[str] = None
    # Provenance of the axes above, and the multi-select build contract.
    preset: Optional[str] = None
    features: Optional[List[str]] = None
    # Applying overwrites the four template files. The UI asks first; this flag
    # is the second lock so an accidental call cannot erase hand-written code.
    overwrite: bool = Field(default=True)


class DesignChoicePayload(BaseModel):
    blueprint: Optional[str] = None
    theme: Optional[str] = None
    device: Optional[str] = None
    preset: Optional[str] = None
    features: Optional[List[str]] = None


class CompanionPayload(BaseModel):
    capabilities: Optional[Dict[str, bool]] = None
    effort: Optional[str] = None
    skills: Optional[List[str]] = None


# --------------------------------------------------------------------------- #
# Router
# --------------------------------------------------------------------------- #
def build_app_templates_router(router: APIRouter) -> None:
    # The `apps_studio` helpers are imported lazily *inside* each endpoint, not
    # here: this builder is invoked while `apps_studio`'s own module body is
    # still executing (its router is being assembled), so importing them at this
    # point would be circular. Same contract as `apps_studio_sharing`.
    @router.get("/design/catalog", response_model=Dict[str, Any])
    async def get_design_catalog(
        current_user: UserAuthDetails = Depends(get_current_active_user),
    ):
        """The themes, blueprints and device strategies the companion may use."""
        return build_catalog()

    @router.get("/apps/{project_id}/config", response_model=Dict[str, Any])
    async def get_app_config(
        project_id: str,
        current_user: UserAuthDetails = Depends(get_current_active_user),
    ):
        """
        The design choice and companion configuration for one app.

        Reading is a USE operation (owner, share recipient or zoo viewer) to match
        the module-wide rule that only writes require EDIT rights. The response
        therefore also reports whether the caller may change anything, so the
        panel can render read-only instead of erroring.
        """
        from backend.routers.apps_studio import (
            _can_edit,
            _load_project_for_any_user,
            _owner_of,
            _read_settings,
        )

        discussion = _load_project_for_any_user(project_id, current_user)
        owner = _owner_of(discussion)
        settings = _read_settings(discussion)
        is_admin = bool(getattr(current_user, "is_admin", False))

        return {
            "design": read_design(discussion),
            "companion": read_companion(discussion),
            "can_edit": _can_edit(
                settings["source"], is_admin, owner == current_user.username
            ),
            "capability_catalog": [
                {"key": key, "label": label} for key, label in CAPABILITY_KEYS.items()
            ],
            "effort_levels": list(EFFORT_LEVELS),
        }


    @router.put("/apps/{project_id}/design", response_model=Dict[str, Any])
    async def update_design_choice(
        project_id: str,
        payload: DesignChoicePayload,
        current_user: UserAuthDetails = Depends(get_current_active_user),
    ):
        """
        Record a design choice **without** writing files.

        This is the "choose now, generate later" path: the prompt already honours
        it on the next turn, and nothing of the user's own code is touched.
        """
        from backend.routers.apps_studio import _load_project_editable

        discussion = _load_project_editable(project_id, current_user)
        design = read_design(discussion)

        # A preset is an all-or-nothing shortcut: it may only fill axes the
        # caller left untouched, so an explicit id always wins over it.
        if payload.preset:
            seed = preset_seed(payload.preset)
            if not seed:
                raise HTTPException(
                    status_code=400,
                    detail=f"Unknown preset: '{payload.preset}'.",
                )
            design["preset"] = seed["preset"]
            if payload.blueprint is None:
                design["blueprint"] = seed["blueprint"]
            if payload.theme is None:
                design["theme"] = seed["theme"]
            if payload.device is None:
                design["device"] = seed["device"]

        if payload.blueprint is not None:
            design["blueprint"] = get_blueprint(payload.blueprint)["id"]
        if payload.theme is not None:
            design["theme"] = get_theme(payload.theme)["id"]
        if payload.device is not None:
            design["device"] = get_device(payload.device)["id"]
        if payload.features is not None:
            design["features"] = normalize_feature_ids(payload.features)

        design = write_design(discussion, design)
        discussion.commit()
        return {"design": design}

    @router.post("/apps/{project_id}/apply-template", response_model=Dict[str, Any])
    async def apply_template(
        project_id: str,
        payload: ApplyTemplatePayload,
        current_user: UserAuthDetails = Depends(get_current_active_user),
    ):
        """
        Materialise the chosen template into the project.

        Writes `index.html`, `styles/theme.css`, `styles/layout.css` and `app.js`
        through the normal artefact pipeline, so everything is versioned and the
        Versions tab shows exactly what changed. The previous content is never
        lost: reverting is one click.
        """
        from backend.routers.apps_studio import (
            _bump_files_rev,
            _full_bundle,
            _is_context_file,
            _list_file_artefacts,
            _load_project_editable,
            _owner_of,
            _read_settings,
            _write_settings,
            _write_text_file,
        )

        discussion = _load_project_editable(project_id, current_user)

        design = read_design(discussion)

        # Explicit ids win; a preset only fills the axes it was given.
        if payload.preset:
            seed = preset_seed(payload.preset)
            if not seed:
                raise HTTPException(
                    status_code=400,
                    detail=f"Unknown preset: '{payload.preset}'.",
                )
            design["preset"] = seed["preset"]
            design["features"] = seed["features"]

        blueprint = get_blueprint(payload.blueprint or design["blueprint"])["id"]
        theme = get_theme(payload.theme or design["theme"])["id"]
        device = get_device(payload.device or design["device"])["id"]
        features = normalize_feature_ids(
            payload.features if payload.features is not None else design["features"]
        )

        # `_list_file_artefacts` already excludes soft-deleted entries and keys
        # by path, so it is the authoritative "what exists" view.
        existing_paths = set(_list_file_artefacts(discussion).keys())
        files = build_template_files(
            blueprint,
            theme,
            device,
            _read_settings(discussion)["title"],
            preset_id=design.get("preset") or None,
            feature_ids=features,
        )

        overwritten: List[str] = []
        created: List[str] = []
        skipped: List[str] = []

        for path, content in files.items():
            already_present = path in existing_paths
            if already_present and not payload.overwrite:
                skipped.append(path)
                continue
            try:
                _write_text_file(
                    discussion,
                    path,
                    content,
                    current_user.username,
                    active=_is_context_file(path),
                )
            except Exception as exc:
                _trace(exc)
                raise HTTPException(
                    status_code=500,
                    detail=f"Could not write '{path}' while applying the template: {exc}",
                )
            (overwritten if already_present else created).append(path)

        design.update(
            {
                "blueprint": blueprint,
                "theme": theme,
                "device": device,
                "features": features,
                "applied": True,
            }
        )
        design = write_design(discussion, design)

        # The bundle content changed, so the serve-time materialisation cache
        # must be invalidated (same contract as `write_app_file`).
        try:
            _write_settings(discussion, _bump_files_rev(_read_settings(discussion)))
        except Exception as exc:
            _trace(exc)

        discussion.commit()

        bundle = _full_bundle(discussion, _owner_of(discussion), current_user)
        return {
            "design": design,
            "created": created,
            "overwritten": overwritten,
            "skipped": skipped,
            "bundle": bundle,
        }

    @router.put("/apps/{project_id}/companion", response_model=Dict[str, Any])
    async def update_companion_config(
        project_id: str,
        payload: CompanionPayload,
        current_user: UserAuthDetails = Depends(get_current_active_user),
    ):
        """Set the companion's capabilities, effort level and attached skills."""
        from backend.routers.apps_studio import _load_project_editable

        discussion = _load_project_editable(project_id, current_user)
        config = read_companion(discussion)

        if payload.capabilities is not None:
            unknown = sorted(set(payload.capabilities) - set(CAPABILITY_KEYS))
            if unknown:
                raise HTTPException(
                    status_code=400,
                    detail=f"Unknown capability key(s): {', '.join(unknown)}.",
                )
            for key, enabled in payload.capabilities.items():
                config["capabilities"][key] = bool(enabled)

        if payload.effort is not None:
            if payload.effort and payload.effort not in EFFORT_LEVELS:
                raise HTTPException(
                    status_code=400,
                    detail=f"'effort' must be one of: {', '.join(EFFORT_LEVELS)} (or empty).",
                )
            config["effort"] = payload.effort or None

        if payload.skills is not None:
            cleaned: List[str] = []
            for entry in payload.skills:
                name = str(entry or "").strip()
                if name and name not in cleaned:
                    cleaned.append(name)
            config["skills"] = cleaned[:20]

        write_companion(discussion, config)
        discussion.commit()
        return {"companion": config}