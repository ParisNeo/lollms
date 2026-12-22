
---
title: Image editor
summary: Non-destructive editing for any image: crop, mask, inpaint, outpaint and export.
group: studios
order: 4
audience: intermediate
icon: photo
aliases: image editor, inpaint, outpaint
---
# Image editor

The **Image Editor** (`/image-studio/edit/<id>`) opens any image — generated, uploaded or attached to a conversation — for non-destructive editing.

## The workspace

- **Canvas**: zoom, pan, and switch between the original and the edited result.
- **Tool rail** on the left: select / move, brush mask, eraser, crop, text, shapes, layers.
- **Prompt panel** on the right: the image model prompt, its parameters and history.
- **Toolbar**: undo/redo, compare, save, export.

## Tools

| Tool | Use it for |
|---|---|
| **Crop / resize** | Re-frame or change the canvas size. |
| **Brush mask** | Paint the region to inpaint. |
| **Inpaint** | Regenerate the masked region with a prompt. |
| **Outpaint** | Extend the canvas; the model fills the new area. |
| **Variations** | Produce a new image from the same prompt. |
| **Text / shapes** | Add labels and simple overlays. |
| **Layers** | Combine edits non-destructively. |

## The prompt panel

The prompt panel is the editor's brain:

- **Prompt / negative prompt** with per-model parameters (steps, guidance, seed).
- **History**: every generation is listed; click one to compare or restore it.
- **Masks** are kept with the generation, so re-running the same prompt reproduces the same masked edit.

## Saving and export

- **Save** stores the edited image as a new artefact (the original is preserved).
- **Export** offers size and format options (PNG, JPEG, WebP, and PDF for printing).
- **Send to discussion** attaches the result back to a chat as context.

> Edits never overwrite the original file — you can always compare or revert.

## Related

- **[Image generation & editing](/help?topic=image-generation)** — the TTI side
- **[Artefacts](/help?topic=artefacts)** — versioning and downloads
- **[Comic & Character studios](/help?topic=comic-and-character)** — batch panel editing
