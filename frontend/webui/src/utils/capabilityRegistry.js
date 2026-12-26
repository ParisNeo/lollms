
// Comprehensive lollms_client discussion.chat() flag registry.
// Shared by ChatInput.vue (Generation Controls popover) and the Apps companion
// (Capabilities tab) so both surfaces stay in lock-step.
// Each `key` maps 1:1 to a `users.*` column and is toggled via a user-preference update.

export const capabilityFlags = [
    // Conversation & Artefacts
    { key: 'artefacts_enabled',          label: 'Workspace Artefacts',  emoji: '📄', group: 'conversation', description: 'Create versioned files, documents & code inside the discussion workspace.' },
    { key: 'auto_activate_artefacts',    label: 'Auto-Activate Files',  emoji: '📂', group: 'conversation', description: 'Newly created files become immediately visible to the AI between rounds.' },
    { key: 'note_generation_enabled',    label: 'AI Notes',             emoji: '📝', group: 'conversation', description: 'The AI can emit structured <note> blocks saved to your library.' },
    { key: 'inline_widgets_enabled',     label: 'Inline Widgets',       emoji: '🧩', group: 'conversation', description: 'Render live sandbox HTML mini-apps inline in the message stream.' },
    { key: 'form_building_enabled',      label: 'Interactive Forms',    emoji: '📋', group: 'conversation', description: 'Let the AI deploy interactive forms with fields, selects, sliders.' },
    { key: 'enable_books',               label: 'Book Building',        emoji: '📚', group: 'conversation', description: 'The AI can write book chapters as document artefacts (keyword-gated).' },

    // Skills
    { key: 'skills_building_enabled',    label: 'Skill Building',       emoji: '⚙️', group: 'skills', description: 'The AI captures useful patterns as reusable skills.' },
    { key: 'skills_library_enabled',     label: 'Skill Auto-Search',    emoji: '🔎', group: 'skills', description: 'Inject the most relevant saved skill automatically per turn.' },
    { key: 'enable_skill_editing',       label: 'Skill Editing',        emoji: '📝', group: 'skills', description: 'AI can read/patch/test SKILL.md files in-place (requires LCP binding).' },
    { key: 'enable_skillmaker',          label: 'Skill Maker (RSI)',    emoji: '🧪', group: 'skills', description: 'Enables the heavy child-agent + auto-commit cycle for skill creation.' },

    // Memory
    { key: 'memory_enabled',             label: 'Long-Term Memory',     emoji: '🧠', group: 'memory', description: 'Deep recall and new memory recording on every turn.' },
    { key: 'auto_memory_enabled',        label: 'Auto-Dream Cycle',     emoji: '💤', group: 'memory', description: 'Auto-consolidate, reinforce & decay memories in background.' },
    { key: 'enable_episodic_memory',     label: 'Episodic Memory',      emoji: '📖', group: 'memory', description: 'Persist meaningful conversation turns as episodic memories.' },
    { key: 'enable_deep_memory_pulling', label: 'Deep Memory Pull',     emoji: '🪝', group: 'memory', description: 'Pre-retrieve relevant deep memories into working memory per turn.' },

    // Knowledge & RAG
    { key: 'prehydrate_rag',             label: 'Pre-Hydrate RAG',      emoji: '🔗', group: 'knowledge', description: 'Query RAG before generation and inject context (50k char cap).' },
    { key: 'enable_data_tools',          label: 'Data Tools',           emoji: '🗃️', group: 'knowledge', description: 'Auto-mount SQL/pandas tools when data files exist in workspace.' },

    // Images
    { key: 'image_generation_enabled',   label: 'Image Generation',     emoji: '🎨', group: 'images', description: '<generate_image> tag renders via the active TTI binding.' },
    { key: 'image_editing_enabled',      label: 'Image Editing',        emoji: '🖌️', group: 'images', description: 'Modify previously generated images via <edit_image>.' },

    // Office
    { key: 'powerpoint_enabled',         label: 'PowerPoint',           emoji: '📊', group: 'office', description: 'Generate .pptx presentation slides when needed.' },
    { key: 'word_enabled',               label: 'Word',                 emoji: '📄', group: 'office', description: 'Generate .docx Word documents when needed.' },
    { key: 'excel_enabled',              label: 'Excel',                emoji: '📈', group: 'office', description: 'Generate .xlsx Excel spreadsheets when needed.' },
    { key: 'enable_pptx_builder',        label: 'PPTX Builder',         emoji: '📽️', group: 'office', description: 'Mount the pptx_builder toolset (build/edit/read decks via sandboxed recipe code).' },
    { key: 'enable_pdf',                 label: 'PDF Tools',            emoji: '📕', group: 'office', description: 'Read/inspect/annotate PDFs (auto-mounts if a PDF is present).' },
    { key: 'enable_powerbi',             label: 'Power BI',             emoji: '📉', group: 'office', description: 'Build/edit/read Power BI semantic models (.bim/.tmdl/.pbip) with DAX measures (auto-mounts if such a file is present).' },
    { key: 'enable_outlook',             label: 'Outlook',              emoji: '✉️', group: 'office', description: 'Compose/read Outlook items — .eml emails, .ics invites, .vcf contacts (auto-mounts if such a file is present).' },

    // Media
    { key: 'enable_generate_video',      label: 'Video Generation',     emoji: '🎬', group: 'media', description: '<generate_video> via TTV binding.' },
    { key: 'enable_edit_video',          label: 'Video Editing',        emoji: '✂️', group: 'media', description: '<edit_video> via TTV binding.' },
    { key: 'enable_generate_music',      label: 'Music Generation',     emoji: '🎵', group: 'media', description: '<generate_music> via TTM binding.' },
    { key: 'enable_edit_music',          label: 'Music Editing',        emoji: '🎼', group: 'media', description: '<edit_music> via TTM binding.' },
    { key: 'enable_synthesize_speech',   label: 'Text-to-Speech',       emoji: '🔊', group: 'media', description: '<synthesize_speech> via TTS binding.' },
    { key: 'enable_stt',                 label: 'Speech-to-Text',       emoji: '🎤', group: 'media', description: '<speech_to_text> via STT binding (transcribe / diarize audio).' },

    // Vision
    { key: 'suppress_images',            label: 'Suppress Vision',      emoji: '🙈', group: 'vision', description: 'Withhold ALL image pixels from model context this turn (negative polarity).' },
    { key: 'enable_vlm_query',           label: 'VLM Query Fallback',   emoji: '👁️', group: 'vision', description: 'Mount tool_vlm_query as vision fallback when active model is blind.' },
    { key: 'enable_computer_use',        label: 'Computer Use',         emoji: '🖱️', group: 'vision', description: 'Desktop automation (screenshots, clicks, typing). Requires vision model.' },

    // Code & Tools
    { key: 'enable_code_execution',      label: 'Code Execution',       emoji: '🐍', group: 'tools', description: 'Python execution toolset (workspace CWD). Security-sensitive.' },
    { key: 'allow_dynamic_tools',        label: 'Dynamic Tools',        emoji: '🧰', group: 'tools', description: 'Register model-authored .py artefacts as executable LCP tools. Security-sensitive.' },
    { key: 'enable_toolset_editing',     label: 'Toolset Editing',      emoji: '🧷', group: 'tools', description: 'AI can stage/patch/test LCP toolsets in-place (requires LCP binding).' },
    { key: 'enable_toolsmith',           label: 'Toolsmith (RSI)',      emoji: '🛠️', group: 'tools', description: 'Enables the heavy child-agent + auto-commit cycle for tool creation.' },
    { key: 'compact_workspace_tree',     label: 'Compact Workspace Tree', emoji: '🌲', group: 'tools', description: 'Just-in-time workspace discovery via tool_show_workspace_tree (for big repos).' },

    // Orchestration & Advanced
    { key: 'orchestrator_mode',          label: 'Orchestrator Mode',    emoji: '🎛️', group: 'advanced', description: 'Route turn through AgenticRunner sub-agents with sealed reports.' },
    { key: 'dynamic_effort',             label: 'Dynamic Effort',       emoji: '📶', group: 'advanced', description: 'Model adjusts its own reasoning effort between rounds via <effort>.' },
    { key: 'list_available_models',      label: 'Model Discovery',      emoji: '🔭', group: 'advanced', description: 'Allow the AI to list loaded models/bindings and propose switches.' },

    // Streaming & Diagnostics
    { key: 'forward_artefact_chunks',    label: 'Stream Artefact Chunks', emoji: '📡', group: 'diagnostics', description: 'Forward live artefact body chunks to the UI while streaming.' },
    { key: 'enable_in_message_status',   label: 'In-Message Status',    emoji: '💬', group: 'diagnostics', description: 'Emit progress lines inside <processing> blocks while working.' },
    { key: 'clean_reasoning_at_save',    label: 'Clean Reasoning',      emoji: '🧽', group: 'diagnostics', description: 'Strip reasoning markup from saved assistant message content.' },
    { key: 'verbose',                    label: 'Verbose Telemetry',    emoji: '📊', group: 'diagnostics', description: 'Per-round timing, TTFT, and token-fill telemetry in console.' },
    { key: 'debug',                      label: 'Debug Toolset',        emoji: '🐞', group: 'diagnostics', description: 'Mount debug_toolset and dump the active tool registry.' },
    { key: 'debug_export',               label: 'Debug Export',         emoji: '💾', group: 'diagnostics', description: 'Write per-round prompt dumps to workspace/_debug_dumps/.' },

    // Lifestyle
    { key: 'herd_mode_enabled',          label: 'Herd Mode',            emoji: '🐑', group: 'lifestyle', description: 'Multiple AI agents debate & critique before answering (multi-agent).' },
    { key: 'scheduler_enabled',          label: 'Task Scheduler',       emoji: '⏰', group: 'lifestyle', description: 'Schedule recurring prompts using cron syntax.' },
    { key: 'street_view_enabled',        label: 'Street View',          emoji: '🗺️', group: 'lifestyle', description: 'Fetch Google Street View images for a location.' },
];

// Section headers used by the Capabilities hub and the AI Character Sheet.
export const capabilityGroupMeta = [
    { id: 'conversation', label: '💬 Conversation & Artefacts' },
    { id: 'skills',       label: '⚙️ Skills' },
    { id: 'memory',       label: '🧠 Memory' },
    { id: 'knowledge',    label: '🔗 Knowledge & RAG' },
    { id: 'images',       label: '🎨 Images' },
    { id: 'office',       label: '📊 Office Documents' },
    { id: 'media',        label: '🎬 Media Generation' },
    { id: 'vision',       label: '👁️ Vision & Automation' },
    { id: 'tools',        label: '🐍 Code & Tools' },
    { id: 'advanced',     label: '🎛️ Orchestration' },
    { id: 'diagnostics',  label: '📡 Streaming & Diagnostics' },
    { id: 'lifestyle',    label: '🐑 Lifestyle' },
];

// Grouped view of capability flags consumed by the UIs.
export const capabilityGroups = capabilityGroupMeta
    .map(g => ({ ...g, items: capabilityFlags.filter(c => c.group === g.id) }))
    .filter(g => g.items.length > 0);

// Apps companion shows a focused subset: building an app is about producing
// code/artefacts, not memory/skills/lifestyle side quests. Keep only the groups
// that actually help an app build. Keys remain shared with ChatInput.
const APP_CAPABILITY_GROUP_IDS = new Set([
    'conversation', 'images', 'office', 'media', 'vision', 'tools', 'advanced',
]);

export const appCapabilityGroups = capabilityGroups.filter(g => APP_CAPABILITY_GROUP_IDS.has(g.id));
