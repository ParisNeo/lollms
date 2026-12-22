
---
title: Bindings & models
summary: How LoLLMs connects to LLM, TTI, TTS, STT, video and music engines — and how to choose a model.
group: power-users
order: 2
audience: expert
icon: cpu
aliases: expert, level_4_expert, bindings, models, context size
---
# Bindings & models

A **binding** is the adapter that connects LoLLMs to an engine. Each modality has its own binding type; each binding exposes one or more **models**; and every model can be selected as a **profile** in the top header.

## Binding types

| Type | What it drives | Example engines |
|---|---|---|
| **LLM** | Text generation | llama.cpp, Ollama, vLLM, OpenAI, LM Studio |
| **TTI** | Text to image | Stable Diffusion, Flux, DALL·E |
| **TTS** | Text to speech | Piper, XTTS, OpenAI TTS |
| **STT** | Speech to text | Whisper, faster-whisper |
| **TTV** | Text to video | video-capable services |
| **TTM** | Text to music | MiniMax Music |
| **RAG** | Embeddings / vectorizers | sentence-transformers, Ollama embeddings |

Administrators install and configure bindings in **Admin → Bindings**. Users choose which profile answers them from the header.

## Choosing a model

Click the **model name** in the top header:

- **LLM profile** — the model that answers your text.
- **TTI / TTS / STT / TTV / TTM profiles** — the engines for the other modalities.
- The eye icon marks **vision-capable** LLMs: those can see attached images.

Switching the model mid-conversation keeps the history; the next reply simply uses the new model.

## Context size

A model can only see a limited **context window** (tokens). LoLLMs shows it in the model picker and uses it to decide how much history to send.

- Raising the context size makes the model remember more **at the cost of VRAM**.
- For consumer GPUs, prefer **quantized GGUF** models to fit a larger context.
- The **Context explorer** in a discussion shows exactly what fits and what is truncated.

## Generation parameters

Per discussion (and per user default) you can tune:

- **temperature** — creativity (lower = focused),
- **top_k / top_p** — sampling breadth,
- **repeat penalty / repeat last N** — reduce repetition in long writing,
- **stop sequences** — stop generation at e.g. `User:`.

The effective parameters are shown in the Context explorer.

## The Zoos

Models, personalities, apps and MCP servers install from the **Zoos** — see **[The Zoos](/help?topic=zoos-and-extensions)**.

## Related

- **[API keys](/help?topic=api-keys)** — calling models from code
- **[API reference](/help?topic=api-reference)** — `/lollms/v1/capabilities`
- **[Data stores & RAG](/help?topic=data-stores-rag)** — the RAG binding in practice
