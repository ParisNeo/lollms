
---
title: Comic & Character studios
summary: Build a consistent character from a reference image, then turn a script into a multi-panel comic.
group: studios
order: 3
audience: intermediate
icon: image
aliases: comic, character, story
---
# Comic & Character studios

Two studios for visual storytelling: **Character Studio** keeps a character consistent across generations; **Comic Book Studio** turns a script into panels, pages and a CBZ.

## Character Studio

A **character** is a reusable identity for generated images: name, description, reference images and a locked style.

1. Open **Character Studio** from the sidebar.
2. **Create a character**: give it a name and a short description.
3. Upload **reference images** or generate a reference sheet (front, side, expression).
4. Optionally lock a **style** (seed, LoRA-ish prompt tokens, palette) so every future generation matches.

Once created, a character can be picked in **Image Studio** and in **Comic Studio**, and its reference is added to the prompt so faces and outfits stay consistent.

> The studio can also run a *consistency check* between two generations and tell you how close they are, so you catch drift before generating 40 panels.

## Comic Book Studio

A **comic project** is a sequence of pages, each holding panels.

1. Open **Comic Book Studio** from the sidebar.
2. **Create a project** and describe the story (or paste a script).
3. The AI proposes a **page and panel breakdown** — edit the panels and their captions.
4. Choose a **character** for each panel (from Character Studio) and generate the images.
5. Arrange the layout: panels per page, gutters, speech bubbles.
6. **Export**: a **CBZ** archive, a PDF, or individual page images.

### Panel text

- **Captions** are drawn from the panel's description.
- **Speech bubbles** are generated from dialogue in the script and placed automatically; drag them to adjust.
- Use the **refine** action on a panel to regenerate just that image with a new prompt.

## Tips

- Build the **character sheet first** — it makes every panel better.
- Keep **one scene per page**: the AI plans layouts better with clear beats.
- Generate panels before the final layout so you can swap an image without redoing the page.

## Related

- **[Image generation & editing](/help?topic=image-generation)** — the underlying engine
- **[Personalities](/help?topic=personalities)** — a *storyteller* persona writes better scripts
- **[API reference](/help?topic=api-reference)** — `/lollms/v1/images/*`
