
---
title: AI capabilities
summary: The per-user chat capability switches — what each one does, where to toggle it, and how admins can lock or force them.
group: power-users
order: 3
audience: intermediate
icon: sparkles
aliases: capabilities, capability flags, generation controls, feature toggles, enable_pptx_builder, auto_approve_python
---
# AI capabilities

A **capability** is a per-user switch that turns one part of the engine on or off for your conversations. Every capability maps 1:1 to a column on your user record (`users.*`) and to a boolean flag of the same name passed to `LollmsDiscussion.chat()`.

Capabilities are the **same set everywhere**: the chat composer, the Apps Studio companion, the administrator's per-user editor and the admin **Settings policy** matrix all read from one shared registry, so a flag is never offered in one place and missing in another.

## Where to toggle them

- **Chat composer** — open **Generation Controls** (the tune button in the input bar) and expand **AI Capabilities**. The header chip shows how many are on (`3/50 on`).
- **Apps Studio companion** — open the companion's **Settings** panel → **Capabilities**. The list is the same capability set plus a few app-build switches (backend database, multi-file, accessibility, self-verify, console reader, art assets, multiplayer). A companion switch **overrides** your account flag for that app's turns only — it never leaks into your other chats.
- **Administrator** — **Admin → Users → Edit** shows the same capability grid per user, and **Admin → Settings → Settings policy** can **lock** or **pin (force)** any capability for everyone.

## The groups

| Group | What it covers |
|---|---|
| 💬 Conversation & Artefacts | Workspace files, notes, inline widgets, interactive forms, book building |
| ⚙️ Skills | Skill building, skill auto-search, skill editing, Skill Maker (RSI) |
| 🧠 Memory | Long-term memory, auto-dream cycle, episodic memory, deep memory pull |
| 🔗 Knowledge & RAG | RAG pre-hydration, data tools |
| 🎨 Images | Image generation, image editing |
| 📊 Office Documents | PowerPoint, Word, Excel, **PPTX Builder**, PDF tools, Power BI, Outlook |
| 🎬 Media Generation | Video, music and speech generation/editing |
| 👁️ Vision & Automation | Suppress vision, VLM query fallback, computer use |
| 🐍 Code & Tools | Python execution, dynamic tools, toolset editing, Toolsmith (RSI), compact workspace tree |
| 🎛️ Orchestration | Orchestrator mode, dynamic effort, model discovery |
| 📡 Streaming & Diagnostics | Artefact chunk streaming, in-message status, reasoning cleanup, verbose/debug/dump |
| 🐑 Lifestyle | Herd mode, task scheduler, street view |

## Flag reference (selection)

| Flag | Default | What it does |
|---|---|---|
| `artefacts_enabled` | on | Master switch for versioned workspace files |
| `auto_activate_artefacts` | on | New files are visible to the model on the next round |
| `enable_books` | off | Keyword-gated book-chapter writing |
| `enable_episodic_memory`, `enable_deep_memory_pulling` | off | Require `memory_enabled` |
| `prehydrate_rag`, `enable_data_tools` | on | RAG context injection and SQL/pandas tools |
| `enable_pptx_builder` | off | Mounts the `pptx_builder` toolset (build/edit/read decks through sandboxed recipe code, integrity-verified saves) |
| `enable_pdf`, `enable_powerbi`, `enable_outlook` | off | Per-format tool families; auto-admitted when a matching file is in the workspace/artefacts |
| `enable_code_execution` | off | Python execution toolset — **security-sensitive** |
| `allow_dynamic_tools` | off | Model-authored `.py` artefacts become executable tools — **security-sensitive** |
| `enable_toolset_editing`, `enable_skill_editing` | off | In-place toolset / `SKILL.md` editing (needs a live LCP tools binding) |
| `enable_toolsmith`, `enable_skillmaker` | off | Heavy child-agent + auto-commit RSI cycles |
| `enable_computer_use` | off | Desktop automation — **requires a vision model** (silently skipped otherwise) |
| `suppress_images` | off | Negative polarity: *withholds* image pixels from the model |
| `compact_workspace_tree` | off | On-demand workspace discovery via `tool_show_workspace_tree` (large repos) |

Flags marked *security-sensitive* also pass through the standard code-execution confirmation flow.

## Retired: `auto_approve_python`

`auto_approve_python` was **removed** from `lollms_client` (a breaking change). Use `python_family_permissions` (a dict of `network` / `process` / `filesystem` / `env` / `delete` → `true|false`) or `python_autonomy_level="full_access"` instead. The old database column is kept for compatibility but no surface offers the flag any more.

## Admin: lock and force

Administrators can, per capability:

- **Lock** it — users see the switch disabled and cannot change it.
- **Pin (force)** a value — the value is authoritative everywhere: read + write, existing users and new ones.

Locked/forced switches render with a badge and a tooltip ("Locked by administrator" / "Managed by administrator (pinned to: …)"). Pinning a capability is pushed to every existing user by **Apply to all users**; a user's write attempt is dropped server-side regardless of the UI state.

## Related

- **[The chat](/help?topic=the-chat)** — where the composer switches live
- **[Apps Studio](/help?topic=apps-studio-guide)** — companion capabilities
- **[Toolset configuration](/help?topic=toolset-configuration)** — how toolsets are configured (autonomy, folders, credentials)
- **[Administrator guide](/help?topic=admin-specific-help)** — settings policy and user defaults
