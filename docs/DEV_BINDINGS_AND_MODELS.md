
# Developer Guide: Bindings & Universal Model Profiles

This document explains **how Simplified LoLLMs turns a physical AI engine into a usable model**, and points to the **exact code locations** where bindings are created and models are configured.

It is the developer-facing companion to the user guide *“Custom Model Configuration from a Binding's `description.yaml`”*. Read this when you need to change how connections are created, how models are configured, or how a request reaches the engine.

---

## 1. Mental Model: Three Layers

```
┌────────────────────────────────────────────────────────────┐
│  Physical Binding  (a row in DB: alias + engine + config)  │
│    e.g. alias="local_llama", name="llama_cpp_server"       │
└────────────────────────────────────────────────────────────┘
                           │
                           │  model_aliases JSON (dict)
                           ▼
┌────────────────────────────────────────────────────────────┐
│  Universal Model Profile  (a dict entry inside the binding)│
│    key = profile identity, cfg.model_name = engine model   │
└────────────────────────────────────────────────────────────┘
                           │
                           │  resolved at request time
                           ▼
┌────────────────────────────────────────────────────────────┐
│  Live `LollmsClient`  (from the global client registry)    │
└────────────────────────────────────────────────────────────┘
```

| Layer | Stored in | Role |
|-------|-----------|------|
| **Physical Binding** | `LLMBinding` (and `TTIBinding`, `TTSBinding`, ...) DB table | The *connection*: which engine, at what host/port/path. |
| **Universal Model Profile** | `binding.model_aliases` (JSON dict) | The *usable model*: which engine model to load, with per-model knobs (`ctx_size`, `n_gpu_layers`, ...). |
| **Live Client** | `_global_client_registry` in `backend/session.py` | The instantiated `LollmsClient` that actually talks to the engine. |

**Rule:** the physical binding's `config` carries **connection settings only**. Per-model knobs (`model_name`, `ctx_size`, `forced_context_size`, `n_gpu_layers`, ...) belong to the **model profile** entry.

---

## 2. Where a Binding Is Created

### 2.1 Backend endpoint

**`backend/routers/admin/bindings_management.py`**, function `create_binding`:

```python
@bindings_management_router.post("/bindings", response_model=LLMBindingPublicAdmin, status_code=201)
async def create_binding(binding_data: LLMBindingCreate, db: Session = Depends(get_db)):
    # 1) Uniqueness check
    if db.query(DBLLMBinding).filter(DBLLMBinding.alias == binding_data.alias).first():
        raise HTTPException(status_code=400, detail="A binding with this alias already exists.")

    # 2) Coerce declared config fields to their YAML-declared types
    if binding_data.config:
        binding_data.config = _process_binding_config(binding_data.name, binding_data.config, "llm")

    # 3) Persist the new physical connection
    new_binding = DBLLMBinding(**binding_data.model_dump())
    db.add(new_binding)
    db.commit()
    db.refresh(new_binding)

    # 4) Invalidate caches so the next request sees the new connection
    invalidate_model_cache(db)
    manager.broadcast_sync({"type": "bindings_updated"})
    return new_binding
```

Companion endpoints, same file:

| Concern | Endpoint | Function |
|---------|----------|----------|
| List all bindings | `GET /bindings` | `get_all_bindings` |
| Read | `PUT /bindings/{id}` | `update_binding` |
| Delete | `DELETE /bindings/{id}` | `delete_binding` |
| Available engine types | `GET /bindings/available_types` | `get_available_binding_types` |

### 2.2 Modality parity

Every modality follows the **same shape** (identical code, prefixed paths and different DB model):

- `POST /tti-bindings` → `create_tti_binding`
- `POST /tts-bindings` → `create_tts_binding`
- `POST /stt-bindings` → `create_stt_binding`
- `POST /ttv-bindings` → `create_ttv_binding`
- `POST /ttm-bindings` → `create_ttm_binding`

Each one calls `_process_binding_config(binding_name, config, "<modality>")`. This helper reads `description.yaml` via `get_binding_desc` and coerces every value declared as `int` / `float` / `bool` in the YAML to the correct Python type. This is what makes raw form strings truthful in the DB.

### 2.3 Config field discovery

The frontend form **never hard-codes field names**. It fetches the exposed parameters from:

```python
@bindings_management_router.get("/bindings/available_types", response_model=List[Dict])
async def get_available_binding_types():
    for name in list_bindings("llm"):
        raw = get_binding_desc(name, "llm")
        desc_list.append(_normalize_binding_desc(name, raw, "llm"))
    return desc_list
```

`_normalize_binding_desc` normalizes the `description.yaml` tiers (`global_input_parameters`, `input_parameters`, `parameters`) into a single `input_parameters` list. The dynamic form in `BindingSettingsPanel.vue` iterates that list.

**Reference — file / function:**

| File | Function |
|------|----------|
| `backend/routers/admin/bindings_management.py` | `_normalize_binding_desc` |
| `backend/routers/admin/bindings_management.py` | `_process_binding_config` |
| `frontend/webui/src/components/admin/bindings/BindingSettingsPanel.vue` | `newFormParameters` (computed) |

### 2.4 Where the frontend calls `create_binding`

**`frontend/webui/src/components/admin/bindings/BindingSettingsPanel.vue`**, `submitNewBinding()`:

```js
async function submitNewBinding() {
    ...
    const fn = adminStore[actions.value.add];
    await fn.call(adminStore, {
        alias: newBinding.value.alias,
        name: newBinding.value.name,
        config: newBinding.value.config || {},
        is_active: newBinding.value.is_active,
        default_model_name: newBinding.value.default_model_name || null,
    });
    ...
}
```

`actions.value.add` resolves via **`frontend/webui/src/components/admin/bindings/bindingConfigs.js`** (the `bindingActions` map) to the correct `adminStore.addBinding` / `addTtiBinding` / … action, so the panel itself is binding-agnostic.

---

## 3. Where a Model Is Configured

A **model profile** is written into `binding.model_aliases` by `update_model_alias`.

### 3.1 Backend endpoint

**`backend/routers/admin/bindings_management.py`**, `update_model_alias`:

```python
@bindings_management_router.put("/bindings/{binding_id}/alias", response_model=LLMBindingPublicAdmin)
async def update_model_alias(binding_id: int, payload: ModelAliasUpdate, db: Session = Depends(get_db)):
    binding = db.query(DBLLMBinding).filter(DBLLMBinding.id == binding_id).first()
    ...
    alias_dict = payload.alias.model_dump()
    alias_dict["binding_profile_name"] = binding.alias

    # ``target_key`` = the profile's IDENTITY (dict key), ``model_name`` = engine model.
    target_key = payload.new_model_name or payload.original_model_name
    if not alias_dict.get("model_name"):
        alias_dict["model_name"] = alias_dict.get("original_model_name") or target_key

    # Write new entry FIRST, then prune the old key only on a genuine rename.
    binding.model_aliases[target_key] = alias_dict
    if payload.new_model_name and payload.new_model_name != payload.original_model_name:
        if payload.original_model_name in binding.model_aliases:
            del binding.model_aliases[payload.original_model_name]

    flag_modified(binding, "model_aliases")
    db.commit()

    # A cached client talks to a server started with the OLD ctx_size — purge it.
    invalidate_model_cache(db)
    _purge_user_client_caches(db)
    manager.broadcast_sync({"type": "bindings_updated"})
    return binding
```

The same pattern exists for every modality (`update_tti_model_alias`, `update_tts_model_alias`, `update_stt_model_alias`, `update_ttv_model_alias`, `update_ttm_model_alias`).

**Why `_purge_user_client_caches(db)` is essential**: `invalidate_model_cache` only clears the *system* model list cache. The *per-user* `lollms_clients_cache` would keep a `LollmsClient` whose underlying engine was launched with the old context window. Dropping it forces a fresh build with the new `ctx_size`.

### 3.2 Dynamic per-model schema

The per-model configuration form (context size, `n_gpu_layers`, `flash_attn`, …) is driven by an endpoint:

```python
@bindings_management_router.get("/bindings/{binding_id}/model-profile-schema")
async def get_binding_model_profile_schema(binding_id, modality="llm", ...):
    raw_desc = get_binding_desc(binding.name, mod)
    desc = _normalize_binding_desc(binding.name, raw_desc, mod)
    fields = _normalize_model_profile_fields(desc)
    return {"binding_id": ..., "modality": mod, "fields": fields, "count": len(fields)}
```

`_normalize_model_profile_fields` emits the per-model launch knobs from **`model_input_parameters`** (the `model_profiles_input_parameters` tier was deprecated in `lollms_client`) into a stable `{name, label, type, default, options, mandatory, group}` contract. Selection-only fields such as `model_name` are filtered out (they are rendered by the dedicated Model picker). `type` is one of `text · integer · float · boolean · select · list`.

**Reference — file / function:**

| File | Function |
|------|----------|
| `backend/routers/admin/bindings_management.py` | `get_binding_model_profile_schema` |
| `backend/routers/admin/bindings_management.py` | `_normalize_model_profile_fields` |
| `frontend/webui/src/components/admin/bindings/ModelProfilesGrid.vue` | `loadEditorSchema`, `setSchemaValue` |
| `frontend/webui/src/stores/admin.js` | `fetchModelProfileSchema` |

### 3.3 Where the frontend calls `update_model_alias`

**`frontend/webui/src/components/admin/bindings/ModelProfilesGrid.vue`**, `saveEditor()`:

```js
// Engine model and profile name are independent:
alias.model_name = engineModel || alias.model_name;   // what the engine loads

// On LLM, fuse ctx_size / forced_context_size onto both keys:
alias.ctx_size = fusedCtx;
alias.forced_context_size = fusedCtx;

await saveFn.call(adminStore, binding.id, {
    original_model_name: sourceKey,   // old dict key
    new_model_name: profileName,      // new dict key (rename / identity)
    alias,
});
```

`saveFn` is resolved by **`bindingConfigs.js`** → `resolveBindingAction(adminStore, "llm", "saveAlias")` → `adminStore.saveModelAlias`. Modality is a single-variable swap.

### 3.4 Bulk / auto-profile builders

Two flows populate profiles for many models without per-model clicks:

| Endpoint | Function | UI trigger |
|----------|----------|------------|
| `POST /bindings/{id}/auto-create-profiles` | `auto_create_profiles_for_binding` | “Auto-Profiles” button in `BindingSettingsPanel` and `BindingModelsManager` |
| (frontend-only, multiple saves) | `buildProfilesForAllDetected` in `ModelProfilesGrid.vue` | “Build profiles for all (N)” |

Both build the payload via `buildDefaultProfilePayload(binding, type, modelName, taken)` in **`bindingConfigs.js`** — a single source of truth for profile naming, vision detection, and defaults.

### 3.5 Detecting the zoo / installed models

**`backend/routers/admin/bindings_management.py`**:

- `_get_binding_zoo(binding, type)` — catalogue path (`GET /bindings/{id}/zoo`). Falls back from a live instance → binding class → live-served `list_models()` when there is no static zoo.
- `_extract_zoo_from_object` — unpacks the catalogue from `get_zoo` / `list_models_zoo` / `get_models_zoo`.
- `_zoo_from_live_models(obj)` — surfaces `list_models()` results as zoo-shaped entries for engines without a downloadable catalogue (Ollama, vLLM, LM Studio, OpenAI-compatible).
- `_install_from_zoo_task` — the actual install (`POST /bindings/{id}/zoo/install`), drives `service.install_model(...)` with a progress callback.

These four functions are the **only** place that reads zoo data. The frontend just consumes the returned dicts (`BindingZoo.vue`, `BindingModelsManager.vue`).

---

## 4. Where a Request Reaches the Engine

The live `LollmsClient` is built (and cached) in **`backend/session.py`**, `build_lollms_client_from_params`.

### 4.1 Profile resolution

```python
llm_binding_profiles, llm_model_profiles, default_llm_prof = \
    _build_universal_profiles_for_modality(
        db=db,
        binding_model_cls=DBLLMBinding,
        active_binding_alias=target_binding_alias,
        active_model_name=target_model_name,
        user_overrides=final_user_params,
        forced_ctx_size=forced_ctx,
    )
```

`_build_universal_profiles_for_modality` produces the **two-tier profile registry** passed to `LollmsClient`:
- `binding_profiles`: `alias -> {binding_name, binding_config, is_default}`
- `model_profiles`: `key -> {binding_profile_name, model_name, ctx_size, …}`

**Neither `model_name` nor `ctx_size` is ever put into `binding_config`** — that would flatten the two tiers into one, which the profile doctrine forbids.

### 4.2 Context-size precedence

`active_ctx` is resolved **before** the alias params are merged, in this order (highest first):

1. `force_context_size` (global god-mode)
2. caller-supplied `llm_params["ctx_size"]` / `["forced_context_size"]`
3. stored profile's `forced_context_size` / `ctx_size`
4. primary binding's raw `config["ctx_size"]`
5. hard default `32000`

Then `_configure_client(lc, active_ctx, runtime)` runs on **every return path** (two registry-cache-hit paths *and* two fresh-build paths), so a cached client never serves a stale window.

### 4.3 Client build & cache

```python
registry_key = _registry_key(registry_payload)   # volatile keys stripped
lc = _registry_get(registry_key)
if lc is not None:
    _configure_client(lc, active_ctx, runtime)   # re-assert ctx on cache hit
    return lc

build_lock = _registry_build_lock(registry_key)  # serialise per key
...
lc = LollmsClient(**registry_payload, callback=callback)
_configure_client(lc, active_ctx, runtime)
_registry_put(registry_key, lc)
return lc
```

Volatile per-request keys (`temperature`, `top_p`, reasoning flags, `think`, …) are **excluded** from `registry_key` and pushed at call time — this is why changing a user's temperature doesn't rebuild the client.

### 4.4 Call-site example

**`backend/generation/llm.py`**, `chat_in_existing_discussion`:

```python
user_model_full = current_user.lollms_model_name
binding_alias, target_model = (user_model_full.split('/', 1) if '/' in user_model_full
                               else (None, user_model_full))

lc = await async_get_user_lollms_client(
    username=owner_username,
    binding_alias_override=binding_alias,
    model_name_override=target_model,
    llm_params=runtime_llm_params,
    load_mcp=bool(mcp_servers_infos),
    servers_infos=mcp_servers_infos
)
```

`async_get_user_lollms_client` offloads `build_lollms_client_from_params` to a worker thread so the event loop is free.

---

## 5. Step-by-Step: Add a New Binding/Profile Flow

1. **Frontend form** → user fills `alias`, engine type, config fields.
2. **`submitNewBinding()`** in `BindingSettingsPanel.vue` → `adminStore.addBinding({alias, name, config, ...})`.
3. **`create_binding`** in `bindings_management.py`:
   - validates alias uniqueness
   - coerces config via `_process_binding_config`
   - inserts DB row
   - calls `invalidate_model_cache(db)` + broadcasts `bindings_updated`.
4. **Frontend profiles tab** (`ModelProfilesGrid.vue`) → user creates a profile:
   - `saveEditor()` → `adminStore.saveModelAlias(id, {original_model_name, new_model_name, alias})`.
5. **`update_model_alias`**:
   - writes `binding.model_aliases[key] = alias_dict`
   - commits
   - `invalidate_model_cache(db)` + `_purge_user_client_caches(db)` + broadcast.
6. **Next chat request** → `build_lollms_client_from_params` → profile resolved → `LollmsClient` built → engine uses the configured `ctx_size`.

---

## 6. Quick Reference: File Map

| Concern | File | Symbols |
|---------|------|---------|
| Create/list/update/delete binding | `backend/routers/admin/bindings_management.py` | `create_binding`, `get_all_bindings`, `update_binding`, `delete_binding` + `*_tti_*` / `*_tts_*` / … |
| Coerce config types | `backend/routers/admin/bindings_management.py` | `_process_binding_config`, `_normalize_binding_desc` |
| Create/update profile | `backend/routers/admin/bindings_management.py` | `update_model_alias`, `delete_model_alias` + `*_tti_*` / `*_tts_*` / … |
| Dynamic profile schema | `backend/routers/admin/bindings_management.py` | `get_binding_model_profile_schema`, `_normalize_model_profile_fields` |
| Bulk profile builder | `backend/routers/admin/bindings_management.py` | `auto_create_profiles_for_binding` |
| Zoo / catalogue | `backend/routers/admin/bindings_management.py` | `_get_binding_zoo`, `_extract_zoo_from_object`, `_zoo_from_live_models`, `_install_from_zoo_task` |
| Bindings UI (physical) | `frontend/webui/src/components/admin/bindings/BindingSettingsPanel.vue` | `submitNewBinding` |
| Profiles UI (universal) | `frontend/webui/src/components/admin/bindings/ModelProfilesGrid.vue` | `saveEditor`, `loadEditorSchema`, `buildProfilesForAllDetected` |
| Modality routing table | `frontend/webui/src/components/admin/bindings/bindingConfigs.js` | `BINDING_TYPES`, `bindingActions`, `resolveBindingAction`, `buildDefaultProfilePayload` |
| Universal profile resolver | `backend/session.py` | `_build_universal_profiles_for_modality`, `get_universal_model_profile` |
| Client build & cache | `backend/session.py` | `build_lollms_client_from_params`, `_configure_client`, `_purge_user_client_caches` |
| Chat call site | `backend/generation/llm.py` | `chat_in_existing_discussion` |
| Binding/profile command schema adapter | `backend/routers/admin/binding_command_schema.py` | `normalize_declared_commands`, `build_profile_dict`, `resolve_options`, `resolve_default`, `extract_rich_outputs`, `command_scope` |
| Command execution runner | `backend/routers/admin/bindings_management.py` | `_execute_binding_command_task`, `_interpret_command_result`, `_resolve_command_parameter_safe`, `_is_profile_command` |
| Commands UI | `frontend/webui/src/components/admin/bindings/BindingCard.vue` | `allCommands`, `bindingProfiles`, `selectedProfileAlias`, `executeCommand` |
| Commands store actions | `frontend/webui/src/stores/admin.js` | `execute{Binding,Tti,Tts,Stt,Ttv,Ttm}BindingCommand`, `resolve{Binding,Tts,Tti,Stt,Ttv,Ttm}BindingCommandParam` |

---

## 7. Do / Don't

- ✅ **Do** build the config dict for a new model by iterating the fields returned by `get_binding_model_profile_schema`. New/renamed YAML fields then flow into the UI with zero code changes.
- ✅ **Do** call `_purge_user_client_caches(db)` whenever a profile's `ctx_size` / `model_name` changes. Not purging can leave a cached client pointing at a server started with the old window.
- ✅ **Do** keep `model_name` only in `model_profiles[key]`, never flatten into `binding_config`.
- ❌ **Don't** hard-code parameter names (`ctx_size`, `n_gpu_layers`, …) in the frontend beyond the **structural** ones (`title`, `description`, `model_name`, `ctx_size`, `forced_context_size`, `has_vision`). Every other field must come from the schema endpoint.
- ❌ **Don't** rely on `binding_list()` cache without calling `invalidate_model_cache(db)` after a write — the admin UI shows stale data otherwise.
- ❌ **Don't** put connection host/port/path in a **profile** — that belongs to the binding `config`.
