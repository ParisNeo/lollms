
---
title: Flow Studio
summary: Chain LLM, image, speech, video, music and RAG nodes into reusable visual workflows.
group: studios
order: 1
audience: intermediate
icon: flow
aliases: flow, workflow, automation, comfyui, langflow
---
# Flow Studio

**Flow Studio** is a visual builder for multi-step AI workflows — think ComfyUI's
node graph combined with Langflow's ergonomics, wired to every LoLLMs capability.
A **flow** is a graph: nodes read input, call a model or tool, transform data or
branch, and the **connections** between them decide what feeds what.

Each node is a small Python class that runs in a locked-down sandbox and reaches
privileged operations only through its `context` object (`lollms_client`, TTI,
TTS, STT, TTV, TTM, RAG, helpers).

## Getting started

1. Open **Flow Studio** from the sidebar.
2. When no flow is selected you land on the **template gallery** — pick a starter
   graph that matches the bindings you have configured.
3. Or press **+ / New** to create a blank workflow (name + description).
4. Drag nodes from the **palette** (left) onto the canvas — double-click to drop.
5. Connect an **output dot** to an **input dot** to wire nodes together.
6. Fill unconnected inputs directly on the node, or let the runner ask for them.
7. Press **Run Flow** → fill the runner form → watch the execution timeline.

## The canvas

| Control | Action |
|---|---|
| Drag on empty canvas | Pan the view |
| Mouse wheel | Zoom |
| Bottom-right buttons | Zoom out / reset / zoom in |
| Drag a node header | Move the node |
| Click a connection | Delete it |
| Palette filter box | Search nodes by name or description |

## Node catalogue

Nodes are grouped in the palette by category.

### Input / Output

| Node | What it does |
|---|---|
| **Text Input** | A prompt or variable supplied by the runner. |
| **Number Input** | A numeric runner field. |
| **Text Output** | Surfaces a text result. |
| **Image Output** | Displays a generated image. |
| **Audio Output** | Plays an audio result. |
| **Video Output** | Plays a generated video. |

### AI

| Node | What it does |
|---|---|
| **LLM Text** | Generate text with the configured LLM (optional system prompt + model). |
| **LLM JSON** | Generate a strict JSON object; exposes both `json` and `text`. |
| **Vision (VLM)** | Ask a vision model about an image (caption, OCR, Q&A). |
| **Prompt Template** | Fill a `{template}` with values from incoming ports. |

### Media

| Node | Binding required | What it does |
|---|---|---|
| **Image Generation (TTI)** | TTI | Generate an image from a prompt. |
| **Text to Speech (TTS)** | TTS | Synthesize narration audio. |
| **Speech to Text (STT)** | STT | Transcribe an audio input. |
| **Video Generation (TTV)** | TTV | Generate a short video. |
| **Music Generation (TTM)** | TTM | Generate instrumental or song audio. |

### Data

| Node | What it does |
|---|---|
| **RAG Query** | Retrieve the most relevant passages from a datastore. |
| **Text Combiner** | Concatenate two text inputs. |
| **JSON Pick** | Read one field from JSON (dot-path supported). |
| **Regex Extract** | Extract text with a regular expression. |

### Logic

| Node | What it does |
|---|---|
| **Condition / Switch** | Compare a value and route `on_true` / `on_false`. |
| **Loop (N times)** | Re-run another node N times and collect the results. |

Administrators can define **new node types** from the *Define Node* button
(AI-assisted design + test harness included).

## Templates

The gallery ships ready-made, capability-aware graphs:

| Template | Needs | Graph |
|---|---|---|
| **Prompt Enhancer** | LLM | Input → LLM → Output |
| **Summarize Text** | LLM | Input → LLM → Output |
| **Grounded RAG Q&A** | LLM + Datastore | Input → RAG → Prompt → LLM → Output |
| **Idea to Image** | LLM + TTI | Input → LLM (prompt) → Image → Output |
| **3-Scene Storyboard** | LLM + TTI | Input → LLM → Loop → Image |
| **Narration from Text** | LLM + TTS | Input → LLM (script) → TTS → Audio |
| **Transcribe & Summarize** | STT + LLM | STT → LLM → Output |
| **Image to Social Post** | LLM (vision) | Image → Vision → LLM → Output |
| **Poem to Song** | LLM + TTM | Input → LLM (lyrics) → TTM → Audio |
| **Idea to Video** | LLM + TTV | Input → LLM (prompt) → TTV → Video |
| **Sentiment Reply Router** | LLM | Input → LLM JSON → JSON Pick → Condition → Output |
| **Product Photo Planner** | LLM + TTI | Input → LLM JSON → JSON Pick → Image |
| **Extract Structured Records** | LLM | Input → LLM JSON → JSON Pick → Output |

Templates whose required bindings are missing stay visible but are marked
*needs <capability>* — so the studio teaches you what becomes possible once you
configure a binding in **Settings → Bindings**.

## Running a flow

- **Run** opens the runner: unconnected inputs become form fields.
- During a run the **execution timeline** streams each node's start/finish
  (and any errors) live, and a progress bar tracks completion.
- Results show each terminal node's output: text, markdown, image, audio or
  video — with full-screen / download actions for images.
- Long runs also appear in the **Task manager**; runs can be cancelled there.

## Capability badges

The top bar shows which bindings are ready for you: **LLM · Image · Speech ·
STT · Video · Music · RAG**. Green means the binding is configured; grey means
it is not — the **Guide** button opens a capability-aware panel with the node
reference and the recipes you can build right now.

## Using a flow from a chat or an API

A saved flow can be:

- executed from the Flow Studio with a form,
- called through the API (`/api/flows/execute`) by an integration,
- referenced as a tool so a personality can trigger it.

## Tips

- Keep flows **small and linear** first; add branching once the path works.
- Use **LLM JSON** + **JSON Pick** when a later node needs a specific field.
- Give LLM nodes a strict system prompt when a later node parses the output.
- The **execution timeline** shows intermediate steps, not just the end result.

## Related

- **[Personalities](/help?topic=personalities)** — tools and skills a flow can use
- **[The Zoos](/help?topic=zoos-and-extensions)** — MCP servers as flow nodes
- **[Bindings & Models](/help?topic=bindings-and-models)** — configure the bindings templates need
- **[API reference](/help?topic=api-reference)** — calling flows from code
