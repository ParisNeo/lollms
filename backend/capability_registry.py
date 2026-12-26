
"""
Single source of truth for the lollms_client ``LollmsDiscussion.chat()``
capability flags that LoLLMs exposes to users and administrators.

Every surface that enumerates capabilities derives from this module so the
chat composer (``ChatInput.vue``), the Apps Studio companion, the admin
per-user configuration editor, the Settings-Policy matrix and the new-user
defaults / bulk-apply endpoints can never drift apart again:

    * ``backend/user_setting_policies.py`` — group membership of the flags
    * ``backend/routers/admin/settings_policy.py`` — human labels
    * ``backend/routers/apps_studio_templates.py`` — companion toggles
    * ``backend/generation/llm.py`` — companion override set
    * ``frontend/webui/src/utils/capabilityRegistry.js`` — the mirror of this
      list consumed by the WebUI (kept in the same order & labels)

``auto_approve_python`` was REMOVED from lollms_client (breaking change — use
``python_family_permissions`` or ``python_autonomy_level="full_access"``).
The DB column is kept for backward compatibility but is intentionally NOT part
of this registry, so no surface can offer a flag the engine no longer honours.

The order of ``CAPABILITY_FLAGS`` is the display order inside each group, and
``GROUP_ORDER`` is the display order of the groups themselves.
"""
from __future__ import annotations

from typing import Dict, List, Tuple

# (group_id, group_label) — display order shared with the WebUI + admin matrix.
GROUP_ORDER: Tuple[Tuple[str, str], ...] = (
    ("conversation", "Conversation & Artefacts"),
    ("skills", "Skills"),
    ("memory", "Memory"),
    ("knowledge", "Knowledge & RAG"),
    ("images", "Images"),
    ("office", "Office Documents"),
    ("media", "Media Generation"),
    ("vision", "Vision & Automation"),
    ("tools", "Code & Tools"),
    ("advanced", "Orchestration"),
    ("diagnostics", "Streaming & Diagnostics"),
    ("lifestyle", "Lifestyle"),
)

# Each entry: key (users.* column) -> metadata. ``default`` mirrors the ORM
# column server_default so the registry can describe a flag without reflection.
CAPABILITY_FLAGS: List[Dict[str, object]] = [
    # ── Conversation & Artefacts ────────────────────────────────────────────
    {"key": "artefacts_enabled", "label": "Workspace Artefacts", "group": "conversation", "default": True,
     "description": "Create versioned files, documents & code inside the discussion workspace."},
    {"key": "auto_activate_artefacts", "label": "Auto-Activate Files", "group": "conversation", "default": True,
     "description": "Newly created files become immediately visible to the AI between rounds."},
    {"key": "note_generation_enabled", "label": "AI Notes", "group": "conversation", "default": False,
     "description": "The AI can emit structured <note> blocks saved to your library."},
    {"key": "inline_widgets_enabled", "label": "Inline Widgets", "group": "conversation", "default": True,
     "description": "Render live sandbox HTML mini-apps inline in the message stream."},
    {"key": "form_building_enabled", "label": "Interactive Forms", "group": "conversation", "default": True,
     "description": "Let the AI deploy interactive forms with fields, selects, sliders."},
    {"key": "enable_books", "label": "Book Building", "group": "conversation", "default": False,
     "description": "The AI can write book chapters as document artefacts (keyword-gated)."},

    # ── Skills ──────────────────────────────────────────────────────────────
    {"key": "skills_building_enabled", "label": "Skill Building", "group": "skills", "default": False,
     "description": "The AI captures useful patterns as reusable skills."},
    {"key": "skills_library_enabled", "label": "Skill Auto-Search", "group": "skills", "default": False,
     "description": "Inject the most relevant saved skill automatically per turn."},
    {"key": "enable_skill_editing", "label": "Skill Editing", "group": "skills", "default": False,
     "description": "AI can read/patch/test SKILL.md files in-place (requires LCP binding)."},
    {"key": "enable_skillmaker", "label": "Skill Maker (RSI)", "group": "skills", "default": False,
     "description": "Enables the heavy child-agent + auto-commit cycle for skill creation."},

    # ── Memory ──────────────────────────────────────────────────────────────
    {"key": "memory_enabled", "label": "Long-Term Memory", "group": "memory", "default": False,
     "description": "Deep recall and new memory recording on every turn."},
    {"key": "auto_memory_enabled", "label": "Auto-Dream Cycle", "group": "memory", "default": False,
     "description": "Auto-consolidate, reinforce & decay memories in background."},
    {"key": "enable_episodic_memory", "label": "Episodic Memory", "group": "memory", "default": False,
     "description": "Persist meaningful conversation turns as episodic memories."},
    {"key": "enable_deep_memory_pulling", "label": "Deep Memory Pull", "group": "memory", "default": False,
     "description": "Pre-retrieve relevant deep memories into working memory per turn."},

    # ── Knowledge & RAG ─────────────────────────────────────────────────────
    {"key": "prehydrate_rag", "label": "Pre-Hydrate RAG", "group": "knowledge", "default": True,
     "description": "Query RAG before generation and inject context (50k char cap)."},
    {"key": "enable_data_tools", "label": "Data Tools", "group": "knowledge", "default": True,
     "description": "Auto-mount SQL/pandas tools when data files exist in workspace."},

    # ── Images ──────────────────────────────────────────────────────────────
    {"key": "image_generation_enabled", "label": "Image Generation", "group": "images", "default": False,
     "description": "<generate_image> tag renders via the active TTI binding."},
    {"key": "image_editing_enabled", "label": "Image Editing", "group": "images", "default": False,
     "description": "Modify previously generated images via <edit_image>."},

    # ── Office Documents ────────────────────────────────────────────────────
    {"key": "powerpoint_enabled", "label": "PowerPoint", "group": "office", "default": False,
     "description": "Generate .pptx presentation slides when needed."},
    {"key": "word_enabled", "label": "Word", "group": "office", "default": False,
     "description": "Generate .docx Word documents when needed."},
    {"key": "excel_enabled", "label": "Excel", "group": "office", "default": False,
     "description": "Generate .xlsx Excel spreadsheets when needed."},
    {"key": "enable_pptx_builder", "label": "PPTX Builder", "group": "office", "default": False,
     "description": "Mount the pptx_builder LCP toolset (build/edit/read decks via sandboxed recipe code)."},
    {"key": "enable_pdf", "label": "PDF Tools", "group": "office", "default": False,
     "description": "Read/inspect/annotate PDFs (auto-mounts if a PDF is present)."},
    {"key": "enable_powerbi", "label": "Power BI", "group": "office", "default": False,
     "description": "Build/edit/read Power BI semantic models (.bim/.tmdl/.pbip) with DAX measures (auto-mounts if such a file is present)."},
    {"key": "enable_outlook", "label": "Outlook", "group": "office", "default": False,
     "description": "Compose/read Outlook items — .eml emails, .ics invites, .vcf contacts (auto-mounts if such a file is present)."},

    # ── Media Generation ────────────────────────────────────────────────────
    {"key": "enable_generate_video", "label": "Video Generation", "group": "media", "default": False,
     "description": "<generate_video> via TTV binding."},
    {"key": "enable_edit_video", "label": "Video Editing", "group": "media", "default": False,
     "description": "<edit_video> via TTV binding."},
    {"key": "enable_generate_music", "label": "Music Generation", "group": "media", "default": False,
     "description": "<generate_music> via TTM binding."},
    {"key": "enable_edit_music", "label": "Music Editing", "group": "media", "default": False,
     "description": "<edit_music> via TTM binding."},
    {"key": "enable_synthesize_speech", "label": "Text-to-Speech", "group": "media", "default": False,
     "description": "<synthesize_speech> via TTS binding."},
    {"key": "enable_stt", "label": "Speech-to-Text", "group": "media", "default": False,
     "description": "<speech_to_text> via STT binding (transcribe / diarize audio)."},

    # ── Vision & Automation ─────────────────────────────────────────────────
    {"key": "suppress_images", "label": "Suppress Vision", "group": "vision", "default": False,
     "description": "Withhold ALL image pixels from model context this turn (negative polarity)."},
    {"key": "enable_vlm_query", "label": "VLM Query Fallback", "group": "vision", "default": False,
     "description": "Mount tool_vlm_query as vision fallback when active model is blind."},
    {"key": "enable_computer_use", "label": "Computer Use", "group": "vision", "default": False,
     "description": "Desktop automation (screenshots, clicks, typing). Requires vision model."},

    # ── Code & Tools ────────────────────────────────────────────────────────
    {"key": "enable_code_execution", "label": "Code Execution", "group": "tools", "default": False,
     "description": "Python execution toolset (workspace CWD). Security-sensitive."},
    {"key": "allow_dynamic_tools", "label": "Dynamic Tools", "group": "tools", "default": False,
     "description": "Register model-authored .py artefacts as executable LCP tools. Security-sensitive."},
    {"key": "enable_toolset_editing", "label": "Toolset Editing", "group": "tools", "default": False,
     "description": "AI can stage/patch/test LCP toolsets in-place (requires LCP binding)."},
    {"key": "enable_toolsmith", "label": "Toolsmith (RSI)", "group": "tools", "default": False,
     "description": "Enables the heavy child-agent + auto-commit cycle for tool creation."},
    {"key": "compact_workspace_tree", "label": "Compact Workspace Tree", "group": "tools", "default": False,
     "description": "Just-in-time workspace discovery via tool_show_workspace_tree (for big repos)."},

    # ── Orchestration ───────────────────────────────────────────────────────
    {"key": "orchestrator_mode", "label": "Orchestrator Mode", "group": "advanced", "default": False,
     "description": "Route turn through AgenticRunner sub-agents with sealed reports."},
    {"key": "dynamic_effort", "label": "Dynamic Effort", "group": "advanced", "default": False,
     "description": "Model adjusts its own reasoning effort between rounds via <effort>."},
    {"key": "list_available_models", "label": "Model Discovery", "group": "advanced", "default": False,
     "description": "Allow the AI to list loaded models/bindings and propose switches."},

    # ── Streaming & Diagnostics ─────────────────────────────────────────────
    {"key": "forward_artefact_chunks", "label": "Stream Artefact Chunks", "group": "diagnostics", "default": True,
     "description": "Forward live artefact body chunks to the UI while streaming."},
    {"key": "enable_in_message_status", "label": "In-Message Status", "group": "diagnostics", "default": True,
     "description": "Emit progress lines inside <processing> blocks while working."},
    {"key": "clean_reasoning_at_save", "label": "Clean Reasoning", "group": "diagnostics", "default": True,
     "description": "Strip reasoning markup from saved assistant message content."},
    {"key": "verbose", "label": "Verbose Telemetry", "group": "diagnostics", "default": False,
     "description": "Per-round timing, TTFT, and token-fill telemetry in console."},
    {"key": "debug", "label": "Debug Toolset", "group": "diagnostics", "default": False,
     "description": "Mount debug_toolset and dump the active tool registry."},
    {"key": "debug_export", "label": "Debug Export", "group": "diagnostics", "default": False,
     "description": "Write per-round prompt dumps to workspace/_debug_dumps/."},

    # ── Lifestyle ───────────────────────────────────────────────────────────
    {"key": "herd_mode_enabled", "label": "Herd Mode", "group": "lifestyle", "default": False,
     "description": "Multiple AI agents debate & critique before answering (multi-agent)."},
    {"key": "scheduler_enabled", "label": "Task Scheduler", "group": "lifestyle", "default": False,
     "description": "Schedule recurring prompts using cron syntax."},
    {"key": "street_view_enabled", "label": "Street View", "group": "lifestyle", "default": False,
     "description": "Fetch Google Street View images for a location."},
]

# Convenience lookups.
_FLAG_BY_KEY: Dict[str, Dict[str, object]] = {f["key"]: f for f in CAPABILITY_FLAGS}
_GROUP_LABEL: Dict[str, str] = dict(GROUP_ORDER)


def capability_keys() -> Tuple[str, ...]:
    """All capability flag keys, in display order."""
    return tuple(_FLAG_BY_KEY.keys())


def capability_flag_map() -> Dict[str, Dict[str, object]]:
    """``key -> metadata`` mapping (the canonical descriptor for one flag)."""
    return dict(_FLAG_BY_KEY)


def capability_label(key: str) -> str:
    """Human label for a flag, falling back to a de-slugged key."""
    entry = _FLAG_BY_KEY.get(key)
    if entry and entry.get("label"):
        return str(entry["label"])
    return key.replace("_", " ").replace("enable ", "").strip().title()


def capability_group(key: str) -> str:
    """Group id a flag belongs to (``misc`` when not a registry flag)."""
    entry = _FLAG_BY_KEY.get(key)
    return str(entry["group"]) if entry else "misc"


def group_label(group_id: str) -> str:
    """Display label for a group id."""
    return _GROUP_LABEL.get(group_id, group_id.replace("_", " ").title())
