
---
title: API keys
summary: Create personal keys and tokens to call the LoLLMs REST API with an OpenAI-compatible client.
group: power-users
order: 1
audience: intermediate
icon: key
aliases: api key, api-keys, token, authentication
---
# API keys

LoLLMs exposes a REST API (see **[API reference](/help?topic=api-reference)**). You authenticate with a **personal API key**.

## Create a key

1. Open **Settings → API Keys**.
2. Click **New API key**, give it a name (e.g. *my-bot*) and an optional expiry.
3. **Copy the key immediately** — it is shown once, stored hashed on the server.
4. Use it in the `Authorization` header:

```http
Authorization: Bearer lollms_<prefix>_<secret>
```

## What a key represents

- A key acts **as you**: it uses your model profiles, datastores and quotas.
- Keys can be **revoked** at any time from the same page; revocation is immediate.
- **Usage** per key is tracked — open the **Usage** tab to see calls and tokens per key over time.
- A token **quota** may apply (per user or per key) set by the administrator.

## Service toggles

Not every API surface is enabled by default. An administrator controls each service from **Admin → Global Settings**:

- `lollms_services_enabled` / `lollms_services_require_key` — the native `/lollms/v1` API
- `openai_api_service_enabled` / `openai_api_require_key` — the OpenAI-compatible `/v1` API
- `ollama_service_enabled` / `ollama_require_key` — the Ollama-compatible `/ollama/v1` API

If a service is disabled, the API answers `403`.

## Quick test

```bash
curl http://localhost:9642/v1/models \
  -H "Authorization: Bearer lollms_<prefix>_<secret>"
```

If you get a model list, your key works.

## Related

- **[API reference](/help?topic=api-reference)** — every endpoint
- **[Administration](/help?topic=admin-specific-help)** — quotas and service toggles
