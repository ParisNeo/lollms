

---
title: Toolset configuration
summary: Configure the toolsets (LCP tools) your assistant can use — autonomy, folders, timeouts — and store their credentials safely in the secret vault.
group: power-users
order: 5
audience: intermediate
icon: wrench
aliases: toolsets, lcp, tool configuration, tool settings, host_tool_configs, secret vault, api key, autonomy
---
# Toolset configuration

A **toolset** is a bundle of tools the assistant can call during a chat
(web search, shell commands, Python execution, …). Most toolsets work out of the
box, but some are **configurable**: they expose parameters such as an autonomy
level, authorized folders, a timeout, or an API key.

LoLLMs lets you configure those parameters **per user**, validates them against
the toolset's declared schema, and — for anything that is a credential — stores
the value **only in the secret vault**, never in a config file.

## Where to configure a toolset

Open any studio's **companion** (the side panel on the right) and go to its
**Tools** tab. Below the list of studio-specific tools you will find the
**Toolset configuration** section:

1. Pick a toolset in the list to expand its fields.
2. Fill in the parameters you want to change. Fields marked with a red `*` are
   required.
3. **Save**. The configuration is validated and applied.

A toolset that has a saved configuration shows a green **configured** badge.
Selecting **Clear** removes both its saved values and its stored secrets.

## What a field can be

| Field kind | How it behaves |
|---|---|
| **Plain field** (e.g. `autonomy_level`, `execution_timeout_seconds`) | Stored in your personal configuration and passed to the toolset. |
| **Secret field** (name ends with `_key`, `_secret`, `_token`, `_password`, or flagged in the schema) | Rendered as a password input. The value is written to the secret vault; the field then shows a **(stored)** badge and the value is never displayed again. |
| **Optional / default** | Leave it empty to use the toolset's own default. |

## Which toolsets are configurable

Only toolsets that **declare a configuration schema** can be configured. Today
that is:

- **`system_shell`** — `autonomy_level` (`strict` / `safe` / `full_access`),
  `authorized_folders`, and related restrictions.
- **`execute_python`** — `autonomy_level`, `authorized_folders`,
  `execution_timeout_seconds`, `pip_install_policy`, `auto_approve`.

A toolset that declares no schema keeps behaving exactly as before and simply
does not appear in the configuration list. The set of available toolsets is
re-read from the server when the panel opens (use **refresh** after installing a
new toolset).

## Server-wide defaults (administrators)

An administrator can configure a toolset **once for everybody**:

**Admin → Bindings & Engines → Toolsets** opens the same schema-driven panel
with a **Scope** selector:

- **Server defaults (all users)** — values every user inherits unless they
  override them. This is the only scope the admin panel can *edit*.
- **‹username› (effective)** — read-only view of what one user actually runs
  with: the server defaults merged with that user's own overrides (the user's
  value wins, field by field).

Server-wide credentials go to the hidden `__global__` tenant of the secret
vault, so they are never written to the config row either. Changing a server
default invalidates every live client so the next request picks it up.

The admin API mirrors the user one under `/api/admin/toolsets`:
`GET` (with optional `?username=‹name›` for a user's effective view),
`PUT /{library}`, `DELETE /{library}` and `POST /refresh`.

## Secrets: where they live

A credential is never written to the database, a personality manifest, a prompt
or a log line. It is stored in the **tenant secret vault** and referenced from
the configuration by a pointer. When the assistant is about to use the toolset,
the host resolves the secret **at the boundary** (in memory, right before the
toolset is initialised) and hands it to the toolset.

If a required secret is missing, the toolset is **not** initialised with an empty
value — the configuration step fails loudly so a tool never silently runs
unauthenticated.

> If you are an administrator, the vault backend itself is configured under
> **Admin → Security / Secrets**. The Help topic [Users, SSO & security](users-and-security.md)
> covers the security tooling.

## API

The same configuration is available from the REST API, authenticated with your
personal [API key](apis-and-keys.md):

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/api/toolsets` | List configurable toolsets, their schemas and your saved values (secrets redacted, reported as *stored*). |
| `GET` | `/api/toolsets/{library}` | One toolset's schema + your redacted configuration. |
| `PUT` | `/api/toolsets/{library}` | Save parameters (`values`) and secrets (`secrets`). Secrets go to the vault. |
| `DELETE` | `/api/toolsets/{library}` | Clear the configuration and its secrets. |
| `POST` | `/api/toolsets/refresh` | Re-scan the installed toolsets for new schemas. |

Administrators additionally have `/api/admin/toolsets` (see *Server-wide
defaults*) to manage the server-wide defaults and inspect any user's effective
configuration.

Example — configure the shell toolset's autonomy and provide an API key:

    curl -X PUT http://localhost:9642/api/toolsets/system_shell \
      -H "Authorization: Bearer lollms_<prefix>_<secret>" \
      -H "Content-Type: application/json" \
      -d '{
            "values":  { "autonomy_level": "safe", "authorized_folders": "/data/work" },
            "secrets": { "api_key": "sk-..." }
          }'

The response never echoes the secret back.

## Relation to capabilities

Toolset configuration controls **how** a tool behaves (its parameters and
credentials). Whether the assistant may use tools at all is controlled by the
[chat capabilities](capabilities.md) — the `enable_tools` capability — which is
per-user and can be locked by an administrator. Configuring a toolset does not
switch it on: the tool must also be enabled and mounted by the engine.
