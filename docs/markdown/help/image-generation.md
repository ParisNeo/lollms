
---
title: Image generation & editing
summary: Generate images from the chat, from Image Studio, or edit existing pictures with inpainting and outpainting.
group: features
order: 2
audience: intermediate
icon: photo
aliases: tti, image studio, inpainting
---
# Image generation & editing

If your administrator configured a **TTI (text-to-image)** binding, LoLLMs can create images — and edit them.

## Generate from the chat

The simplest way: ask.

> *"Draw a picture of a neon city in the rain, cinematic, wide angle."*

When a TTI profile is active, the model turns your request into an image prompt and generates it. The result appears in the conversation as an **artefact**: click to open it full-screen, copy it, or edit it.

If nothing is generated, check the **TTI profile** selector in the top header — a modality that is not configured cannot answer.

## Image Studio

Open **Image Studio** for full control:

- **Prompt + negative prompt** with model-specific parameters (steps, guidance, seed, aspect ratio).
- **Batch generation** to compare several seeds side by side.
- **Albums** to organise results.
- **Environment profiles** (`/image-studio/environments`) to pin a model + settings combination and reuse it.

Every generated image is saved, so you can return to it from the studio or from the discussion's artefact zone.

## Editing an image

Open an image → **Edit** to reach the editor:

| Tool | What it does |
|---|---|
| **Inpainting** | Repaint a masked region with a new prompt. |
| **Outpainting** | Expand the canvas beyond the original borders. |
| **Variations** | Generate a similar image from the same prompt. |
| **Upscale / format export** | Export at a chosen size and format. |

The editor keeps your prompt history, so you can iterate on the same mask.

## Timelapse

**Image Studio → Timelapse** renders a sequence of frames that share a prompt and change a parameter over time (seed, guidance, or a prompt keyword), producing a short movie-like progression.

## Vision (image understanding)

The reverse direction: attach an image in the chat and ask about it. This needs a **vision-capable** LLM profile — the header marks those with an eye icon.

- Works with photos, screenshots, diagrams and charts.
- Combine with RAG to ask *"what does this chart say about Q4?"* against your documents.
- Vision can also drive **live camera** flows in apps: see **[Apps Studio — live vision](/help?topic=apps-studio-guide)**.

## Related

- **[The chat](/help?topic=the-chat)** — attaching images
- **[Bindings & models](/help?topic=bindings-and-models)** — configuring TTI profiles
- **[API reference](/help?topic=api-reference)** — `/v1/images/generations`, `/lollms/v1/images/edit`
