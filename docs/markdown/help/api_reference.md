
---
title: API reference
summary: The LoLLMs native, OpenAI-compatible and Ollama-compatible REST API surfaces, endpoint by endpoint.
group: power-users
order: 4
audience: expert
icon: code
aliases: api, rest, openai, ollama, lollms api
---
# API Reference

LoLLMs exposes three HTTP API surfaces. All of them are documented below.
Detailed request/response examples live in `backend/routers/services/README.md`.

## Authentication

Send your API key on every request unless the administrator disabled key enforcement:

    Authorization: Bearer lollms_<prefix>_<secret>

Service toggles (Admin Panel > Global Settings):

- `lollms_services_enabled` / `lollms_services_require_key`
- `openai_api_service_enabled` / `openai_api_require_key`
- `ollama_service_enabled` / `ollama_require_key`

## 1. LoLLMs Native API - base path `/lollms/v1`

### Discovery

- `GET /lollms/v1/capabilities` - active capabilities, active bindings and all
  available models per modality. The payload is cached and rebuilt only when the
  bindings, their model aliases or the advertisement-mode settings change.
  Add `?refresh=true` to force a rebuild.
- `GET /lollms/v1/models?binding_type=llm` - convenience model listing.
- `GET /lollms/v1/{binding_type}/models` - models for one modality.
  `binding_type`: `llm`, `tti`, `tts`, `stt`, `ttv`, `ttm`, `rag`
  (aliases: `text`, `image`, `speech`, `audio`, `transcription`, `video`,
  `music`, `embeddings`). Optional query: `binding_alias`, `mode`.

### Diagnostics

- `POST /lollms/v1/tokenize` - text -> token IDs.
- `POST /lollms/v1/detokenize` - token IDs -> text.
- `POST /lollms/v1/context_size` - context window of a model.
- `POST /lollms/v1/long_context_process` - process documents longer than the window.

### RAG

- `GET /lollms/v1/rag/databases` - accessible SafeStore databases.
- `POST /lollms/v1/rag/query` - semantic or hybrid query against a datastore.

### Speech

- `POST /lollms/v1/audio/speech` - text to speech (binding voices, custom voices,
  zero-shot cloning via `audio_sample`).
- `GET /lollms/v1/audio/voices` - available voices.
- `POST /lollms/v1/audio/transcriptions` - speech to text.
- `POST /lollms/v1/audio/translations` - speech to English text.

### Media

- `POST /lollms/v1/images/edit` - image editing / inpainting.
- `POST /lollms/v1/audio/music` - text to music.
- `POST /lollms/v1/video/generations` - text/image to video (synchronous).
- `POST /lollms/v1/videos` - submit an async video job.
- `GET /lollms/v1/videos/{video_id}` - poll a video job.
- `GET /lollms/v1/videos/{video_id}/content` - download the generated video.
- `POST /lollms/v1/videos/sync` - synchronous video generation variant.

### Catalog

- `GET /lollms/v1/personalities` - personalities handbag catalog (global,
  personal, shared scopes).

## 2. OpenAI Compatibility API - base path `/v1`

Compatible with the official `openai` SDKs and most OpenAI-based tools.

- `GET /v1/models` - model catalog.
- `POST /v1/chat/completions` - chat completions (streaming, tools, vision,
  JSON schema structured output, reasoning tokens).
- `POST /v1/responses` - OpenAI Responses API.
- `POST /v1/audio/speech` - text to speech.
- `POST /v1/audio/transcriptions` - speech to text.
- `POST /v1/audio/translations` - speech to English text.
- `POST /v1/images/generations` - image generation.
- `POST /v1/images/edits` - image editing / inpainting (multipart).
- `POST /v1/embeddings` - text embeddings.
- `GET /v1/personalities` - personalities catalog (OpenAI-shaped).
- `POST /v1/images/variations` - image variations.
- `POST /v1/tokenize` - tokenize text (utility).
- `POST /v1/detokenize` - detokenize token IDs (utility).
- `POST /v1/count_tokens` - token count for a payload (utility).
- `POST /v1/context_size` - context window of a model (utility).
- `POST /v1/extract_text` - extract text from base64 documents.

## 3. Ollama Compatibility API - base path `/ollama/v1`

Set `OLLAMA_HOST=http://localhost:9642/ollama`.

- `GET /ollama/v1/models` - active models in Ollama format.
- `POST /ollama/v1/chat/completions` - chat completions (streaming, tools, images).

## Error Codes

| Code | Meaning |
|------|---------|
| 200  | OK |
| 400  | Bad request / unsupported binding type |
| 401  | Missing or invalid API key |
| 403  | Service disabled by administrator |
| 404  | Resource not found |
| 413  | Payload too large |
| 429  | Rate limited |
| 501  | Requested modality binding not installed |
