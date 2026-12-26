
---
title: Settings & themes
summary: UI levels, light/dark themes, the twelve vibes, language, font size and your user context.
group: getting-started
order: 4
audience: beginner
icon: cog
aliases: theme, vibe, preferences, ui level
---
# Settings & themes

Open **Settings** from the gear icon at the bottom of the sidebar. The settings page is split into sections shown in its own sidebar.

## Account

- **Profile** — display name, avatar (upload or AI-generate), short bio.
- **Password** — change your password; existing sessions are invalidated.
- **UI level** — how much of the interface you see:

| Level | Name | What you see |
|---|---|---|
| 0 | **Beginner** | Chat, personalities, settings. Advanced controls are hidden. |
| 2 | **Intermediate** | Adds studios, social feed posting, comments, multi-model tools. |
| 4 | **Advanced / Expert** | Adds discussion toolbox, auto-title, sharing and developer options. |

Your administrator can lock a setting (it then appears read-only) or force a default across the instance. This includes the AI capability switches — the policy matrix uses the same capability catalog as the chat composer, so a locked/pinned capability shows up disabled everywhere it appears. See **[AI capabilities](/help?topic=capabilities)**.

## General

- **Default home page** — the view opened after signing in.
- **AI response language** — the language the model is asked to answer in.
- **Message font size** — scales the chat text.
- **Theme** — `light` or `dark`.
- **Vibe** — a visual skin on top of the theme. LoLLMs ships twelve: *indigo* (default), *midnight*, *glass*, *paper*, *skeuo*, *ocean*, *forest*, *lavender*, *sunset*, *monochrome*, *flat*, *cyberpunk*. Each is a self-contained stylesheet, so components stay consistent with all of them.
- **Custom theme** — build your own palette in the **Theme lab** and apply it.

> Themes and vibes are remembered in this browser (`localStorage`), not on your account — you can use a different look on your phone and your desktop.

## User tools & context

### The user data zone

Your **user context** is a block of text the AI reads before *every* reply, in every conversation. Put durable facts here:

- who you are and what you do,
- your preferred language, tone and formatting,
- facts you are tired of repeating.

Keep it short and stable. Volatile facts belong in the conversation; documents belong in a **[Data store](/help?topic=data-stores-rag)**.

### Placeholders

Inside the data zone and system prompts you can use placeholders that are resolved at send time:

| Placeholder | Expands to |
|---|---|
| `{{date}}` | Today's date (YYYY-MM-DD) |
| `{{time}}` | Current time (HH:MM:SS) |
| `{{user_name}}` | Your username |

## Prompts, MCPs and Apps

- **Prompts** — your saved prompt templates, reusable from the composer.
- **MCPs** — Model Context Protocol servers connected to your account (see **[The Zoos](/help?topic=zoos-and-extensions)**).
- **Apps** — preferences for apps you built or installed (see **[Apps Studio](/help?topic=apps-studio-guide)**).

## Model bindings

The lower half of the Settings sidebar configures the model engines for your account:

- **LLM** — text generation profiles (the model that answers you).
- **RAG** — embeddings & vectorizer used by data stores.
- **TTI** — text-to-image profiles.
- **TTS** / **STT** — text-to-speech and speech-to-text.
- **API Keys** — personal keys for calling the REST API. See **[API keys](/help?topic=api-keys)**.

Each modality has a **profile** selector in the top header, so you can switch models per conversation without returning to Settings.

## Related

- **[Bindings & models](/help?topic=bindings-and-models)** — deeper configuration
- **[The chat](/help?topic=the-chat)** — where the settings take effect
