
---
title: Notebooks
summary: Turn sources into long-form output — research reports, books, slide decks and video scripts.
group: features
order: 3
audience: intermediate
icon: document
aliases: notebook, report, slides
---
# Notebooks

A **notebook** turns a set of sources into a structured long-form deliverable. Instead of one prompt, a notebook runs a pipeline: it builds an outline, writes section by section, and assembles the result.

## Create a notebook

1. Open **Notebook Studio** from the sidebar.
2. Click **New notebook** and choose a **type**:

| Type | Produces |
|---|---|
| **Research report** | A structured markdown report with sections and citations. |
| **Book** | Multi-chapter book with table of contents. |
| **Slides** | A slide deck (exportable as PPTX/PDF). |
| **YouTube video** | A script with scenes, narration and visual cues. |
| **Generic** | Any custom outline you define. |

3. Pick your **sources**: upload files, select existing **datastores**, or pull from your discussion artefacts.
4. Configure the type-specific settings (tone, language, length, chapter count…).
5. Run the notebook. You can follow progress section by section.

## What happens inside

- Sources are ingested and indexed for the notebook.
- The **outline** is generated first and shown for review — edit it before continuing if you want control.
- Each section is generated with the relevant retrieved passages as context.
- The final document is assembled, including a table of contents and references.

Because each section sees only its own sources, a 40-page report stays coherent instead of hitting the context limit.

## Exporting

From the notebook view: **Download as Markdown / HTML / PDF**, or copy a section to a new discussion to keep refining it with the AI.

## Tips

- **Outline first, content second.** Editing the generated outline is the highest-leverage step.
- **Fewer, better sources** beat a large noisy corpus.
- For a slide deck, keep 3–5 bullet ideas per slide; ask the notebook for more slides rather than denser ones.

## Related

- **[Data stores & RAG](/help?topic=data-stores-rag)** — how sources are indexed
- **[Artefacts](/help?topic=artefacts)** — reuse output from chats and notebooks
- **[The chat](/help?topic=the-chat)** — refine any section interactively
