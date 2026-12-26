
---
title: Administrator guide
summary: Run the server: dashboard, hardware monitoring, backups, server settings, bindings and model zoos.
group: administration
order: 1
audience: admin
icon: settings
aliases: admin, administration, administrator
---
# Administrator guide

The **Admin Panel** is the command centre for the server: monitoring, configuration, users, bindings and the zoos. Open it from the user menu (visible only to administrators).

## Dashboard

### Key metrics

- **Total users** — all registered accounts.
- **Active (24h)** — users who interacted in the last day.
- **Pending approval** — accounts waiting when *Admin approval* registration is on (click the card to open the approval manager).

### System health

- **Global activity** — AI generation usage over time.
- **CPU & RAM** — load indicators.
- **Disks** — free space on the *code* (application) and *data* (user files) drives.
- **GPU** — for NVIDIA cards: VRAM use, compute load and a list of running processes. Stuck processes can be terminated from here.
- **Log analysis** — *Analyze logs* sends recent error logs to the default LLM and returns probable causes and fixes.

### Quick actions

- **Secure backup** — creates an AES-encrypted ZIP of the `data/` folder. You must set a password.
- **Purge temp files** — deletes temporary uploads and generated assets older than 24 hours.
- **Broadcast** — send a pop-up message to every connected user.

## Server settings

Under **Admin → Settings**.

### Connectivity

- **Host / port** — the listening address (`0.0.0.0` for network access) and port.
- **HTTPS / TLS** — *generate* a self-signed certificate, *upload* your own `.pem` + key, or *download* the active one.

### User defaults

- **Registration mode** — *Direct* or *Admin approval*.
- **Default profile** — the model, context size and UI level a new user starts with.
- **Settings policy** — lock or force settings (e.g. force a model, hide a section, pin an AI capability) for every user. The catalog is derived from the same capability registry the chat composer and companion use, so a flag offered to users is always governable here too.
- **Token quotas** — cap token consumption per user, per key or per source.

## Users

**Admin → Users** lists every account, filterable by status.

| Action | Effect |
|---|---|
| **Promote** | Make a user moderator or administrator. |
| **Reset password** | Issue a new temporary password. |
| **Allocate resources** | Change context size, quotas, or the model profile. |
| **Deactivate** | Block sign-in without deleting the account. |
| **Batch** | Send emails or apply a settings preset to a selection. |
| **Edit** | Per-user configuration: roles, landing page, default models and the full AI capability grid (the same set as the chat composer). |

See **[Users, SSO & security](/help?topic=users-and-security)** for registration modes, SSO, SCIM and moderation.

## Bindings

The core of the server is its **bindings** — the adapters to each engine.

- **LLM bindings** — Llama.cpp, Ollama, vLLM, OpenAI, …
- **TTI bindings** — Stable Diffusion, Flux, DALL·E.
- **TTS / STT** — voice services.
- **TTV / TTM** — video and music engines.
- **RAG bindings** — vectorizers for the datastores.

For each binding you can add **profiles** (a model + settings), mark one as the **beginner default**, and set it as the **instance default**.

## The Zoos

**Admin → Zoos** installs **system-wide**: apps, personalities, skills, prompts, MCP servers and model downloads. A system install lands in the global handbag and is available to every user.

## Operations

- **Task manager** — every server-side job (notebooks, videos, backups) with progress, logs and a cancel button.
- **System logs** — the live server log buffer.
- **Alerts** — scheduled or triggered notifications (disk full, model errors).
- **Services management** — enable/disable the REST APIs and set their key requirements.

## Related

- **[Users, SSO & security](/help?topic=users-and-security)**
- **[Bindings & models](/help?topic=bindings-and-models)**
- **[The Zoos](/help?topic=zoos-and-extensions)**
