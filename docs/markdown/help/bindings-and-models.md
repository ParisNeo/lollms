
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

## Secret providers (credentials for MCP servers)

LoLLMs can authenticate to **MCP servers** without ever storing a credential in a server row, a prompt or a log. Credentials live in a **secret provider** and the MCP server only holds a *reference* to one.

- Configure a secret provider in **Administration → Bindings & Engines → Secrets (Secret Providers)**. The available backends are:
  - **env_file** — read-through from process env / `.env` (`LOLLMS_SECRET_<UPPER_KEY>`), for dev and CI.
  - **vault_file** — a single Argon2id + AES-256-GCM encrypted vault file, locked by default.
  - **os_keyring** — the OS credential store (Windows Credential Manager, macOS Keychain, Linux Secret Service).
- Each provider is a **profile binding**: a named *secret profile* holds a **MCP matrix** that maps a server name to a secret key (e.g. `filesystem → mcp:filesystem:token`).
- When creating/editing an **MCP server** (Services Management), set **Secret ref** / **Secret profile** instead of typing an API key. LoLLMs then resolves the credential at transport time, per user, and injects it only into the outgoing request header.
- The **multi-user** isolation is automatic: each user gets a verified tenant context from their authenticated session, so a tenant-scoped reference fails closed if the context is missing.

> A literal credential in an MCP row still works (legacy path) but is deprecated; prefer a **secret reference**.

## Predefined MCPs (Google Workspace)

Besides registering your own MCP servers, **Settings → MCPs** lists a built-in catalog of ready-made integrations — the Google Workspace services (Gmail, Drive, Docs, Sheets, Slides, Calendar, Tasks, Chat). They point at Google-hosted MCP endpoints (`https://<service>mcp.googleapis.com/mcp/v1self`) and sign in with **your own** Google account.

The deployment operator configures one OAuth Web Client (never committed):

| Variable | Required | Description |
|---|---|---|
| `GOOGLE_CLIENT_ID` | yes | OAuth Web Client id |
| `GOOGLE_CLIENT_SECRET` | yes | its secret |
| `GOOGLE_REDIRECT_URI` | yes | the registered callback URL — `<server>/api/predefined-mcps/oauth/callback` |
| `LOLLMS_VAULT_PASSPHRASE` | yes (to store tokens) | unlocks the encrypted secret vault |

Enable the matching APIs in the GCP project (e.g. `gmail.googleapis.com` and `gmailmcp.googleapis.com` for Gmail).

**How it works**

1. **Enable** an entry — a personal MCP row is created carrying only a *secret reference* (`tenant:mcp:<id>:access_token`), never a literal credential.
2. **Connect** — you are sent through Google's consent screen; the callback exchanges the code and stores the tokens (access token, refresh token, expiry, scopes, account e-mail) in the **secret vault**, tenant-scoped to your username.
3. At call time the MCP binding resolves that secret reference and injects `Authorization: Bearer <token>` inside the transport layer only — the value never appears in prompts, logs or config.
4. **Disconnect** revokes both tokens at Google and clears the stored refs; **Remove** deletes the MCP row as well.

The hosted MCPs are read-only oriented (draft/read scopes). Writing operations (e.g. sending mail, Chat messages) need broader scopes and, for Gmail deletion, are blocked by Google for third-party apps.

## The Zoos

Models, personalities, apps and MCP servers install from the **Zoos** — see **[The Zoos](/help?topic=zoos-and-extensions)**.

## Related

- **[API keys](/help?topic=api-keys)** — calling models from code
- **[API reference](/help?topic=api-reference)** — `/lollms/v1/capabilities`
- **[Data stores & RAG](/help?topic=data-stores-rag)** — the RAG binding in practice
