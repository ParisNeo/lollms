
---
title: The chat
summary: Everything on the conversation screen — attachments, branching, export and the context explorer.
group: getting-started
order: 2
audience: beginner
icon: chat
---
# The chat

The chat is the heart of LoLLMs. This guide covers the controls around a conversation: the composer, attachments, message actions, branching and export.

## The composer

At the bottom of the screen is the input bar.

- **Enter** sends your message. **Shift + Enter** adds a new line.
- The **send** button is disabled while another answer is streaming.
- Use the **model** picker in the top header to change which LLM answers — a conversation keeps its history when you switch.

### Attachments

You can drop files straight into the composer:

| Attachment | What it does |
|---|---|
| Image | Sent to a **vision-capable** model, or used as the source to edit the image. |
| Text / code / PDF / DOCX | Injected as context (or added to RAG). |
| Audio | Transcribed with your configured **STT** binding, then sent as text. |

If the selected model has no vision support, the image is attached to the message so you can switch to a vision model and retry.

### AI capabilities

The tune button in the composer opens **Generation Controls**, where the **AI Capabilities** section lets you switch individual engine features on or off for your account — workspace artefacts, memory, RAG pre-hydration, image/video/music/speech generation, Office toolsets, code execution, diagnostics and more.

Capabilities are the *same* list everywhere they appear: the composer, the Apps Studio companion and the administrator's per-user editor all read one shared registry. A capability your administrator locked or pinned appears disabled with an explanatory tooltip.

See **[AI capabilities](/help?topic=capabilities)** for the full flag reference.

## Message actions

Hover over a message (or tap it on mobile) to reveal its actions:

| Action | Meaning |
|---|---|
| **Copy** | Copies the raw markdown to your clipboard. |
| **Regenerate** | Re-runs the model from that point, discarding the old answer. |
| **Edit** | Rewrites the message and regenerates the continuation. |
| **Branch / clone** | Copies the discussion up to this message into a new conversation. |
| **Delete** | Removes this message *and everything after it*. |

> Deleting a message is destructive to the conversation tree — there is no undo. Branch first if you are unsure.

## The discussion tree

LoLLMs stores a conversation as a **tree**, not a flat list. Editing an earlier message or branching from it creates a sibling branch, so you can keep two alternative endings side by side.

Open **Discussion tree** from the discussion's context menu to see — and switch between — the branches.

## Organising conversations

- **Folders / Groups**: drag a discussion onto a group in the sidebar, or use the group menu.
- **Star**: pins the discussion to the top of your list.
- **Search**: the input at the top of the conversations panel filters by title, and **All sources search** searches across chats, notes and artefacts.
- **Rename / Auto-title**: rename by double-clicking the title. At higher UI levels the AI can title the chat for you.

## Export and sharing

The discussion menu (AX: context menu) offers:

- **Copy as Markdown** — the whole conversation as clean markdown.
- **Compress** — a summary-only copy.
- **Export** — txt, markdown, HTML, PDF, DOCX, XLSX or PPTX (availability depends on server settings).
- **Share** — make the discussion readable by a friend on the same server. See **[Social & friends](/help?topic=social-friends)**.
- **Clear conversation** — empties the messages but keeps the discussion (and its artefacts).

## The Context explorer

The model can only see what fits in its **context window**. The **Context explorer** (in the discussion toolbar) shows exactly what will be sent to the model next time, block by block:

- the system prompt and personality,
- your **user data zone** and **personality data zone**,
- retrieved RAG chunks,
- the recent conversation,
- any web / tool results.

Use it when the answer surprises you — it is the fastest way to see *why*.

## Keyboard and mobile

- The sidebar collapses to a drawer below the `md` breakpoint; the hamburger at the bottom-left opens it.
- On the Help page, **/** focuses the documentation search.
- **Esc** closes open modals and the mobile drawer.

## What next

- Teach the AI about **you** → **[Settings & themes](/help?topic=settings-and-themes)**
- Give it your documents → **[Data stores & RAG](/help?topic=data-stores-rag)**
- Change its personality → **[Personalities](/help?topic=personalities)**
