
---
title: Personalities
summary: How personalities define behaviour, tools and private knowledge — and how to build your own.
group: getting-started
order: 3
audience: beginner
icon: sparkles
aliases: persona, personality
---
# Personalities

A **personality** is LoLLMs' unit of behaviour: it bundles a system prompt, example dialogue, optional tools and optional knowledge. Switching personality changes *how* the AI answers, not *which* model answers.

## Switching personality

- Click the **personality name** in the top header (under the model name) to open the picker.
- Pick any personality from the **Zoo**, your **personal** handbag, or one shared with you.
- The choice is remembered per discussion, so you can use a *Coder* in one chat and a *Creative Writer* in another.

## Anatomy of a personality

A personality is a folder ("handbag") with a small, portable layout:

```
my-personality/
├─ handbag.yaml     # name, description, model hints, defaults
├─ SOUL.md          # the system prompt / character definition
├─ icon.png         # optional avatar
├─ skills/<slug>/SKILL.md
├─ tools/<slug>/TOOLS.py    # python tools the model can call
└─ rag/             # private documents (optional)
```

- **SOUL.md** is the character: tone, rules, expertise. This is what the model reads as its system prompt.
- **handbag.yaml** carries metadata and defaults (temperature, recommended model).
- **Skills** are reusable instructions the personality can invoke.
- **Tools** are Python functions exposed to the model as callable actions.

## The Personality Zoo

Open **Personality Studio** → **Zoo** to browse the community catalog:

- **Install** adds a personality to your personal handbag (an administrator can install to the global handbag for everyone).
- **Share** publishes your own personality to the Zoo.
- **Export** produces a clean ZIP of the folder that you can import elsewhere.

## Building your own

There are two ways to create a personality:

1. **Describe it to the AI** — open **Personality Studio**, choose *Generate*, and describe the character. The **Personality Builder** agent writes `SOUL.md`, the manifest and starter skills for you.
2. **Edit by hand** — use the editor in Personality Studio: the **Soul** tab edits `SOUL.md`, **Skills** and **Tools** add capabilities, **Assets** holds the icon and documents.

> Tip: keep the Soul short and concrete. A two-paragraph character with four or five crisp rules outperforms a page of adjectives.

## Data zone (per-conversation knowledge)

Each personality can have a **data zone**: extra context injected before every reply. Fill it in the **Data Zone** tab of the Personality Studio.

Use it for facts the AI must always know (the project's name, the tone to avoid, the user's role). For documents, use a **[Data store](/help?topic=data-stores-rag)** instead.

## Tools and skills

- **Tools** are Python functions a personality can call. They run server-side with the server's permissions — only install personalities you trust.
- **Skills** are markdown instruction bundles. A skill teaches *how* to do something (e.g. "write a release note") without changing the persona.

## Related

- Browse the catalog → **[The Zoos](/help?topic=zoos-and-extensions)**
- Build an app with a personality → **[Apps Studio](/help?topic=apps-studio-guide)**
