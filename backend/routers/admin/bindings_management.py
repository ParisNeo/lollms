# backend/routers/admin/bindings_management.py
import json
import io
import base64
import inspect
import time
import asyncio
import threading
from concurrent.futures import ThreadPoolExecutor
from typing import List, Dict, Any, Optional, Tuple
from PIL import Image
from pydantic import BaseModel

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified
from sqlalchemy.exc import IntegrityError
from sqlalchemy import text
from lollms_client import LollmsClient, list_bindings, get_binding_desc
from backend.lollms_init_watcher import lollms_init_watcher
from backend.routers.admin.binding_command_schema import (
    SCOPE_PROFILE,
    build_profile_dict,
    command_by_name,
    command_scope,
    extract_rich_outputs,
    normalize_declared_commands,
    resolve_default,
    resolve_options,
)
from backend.db import get_db
from backend.db.models.user import User as DBUser
from backend.db.models.config import (
    GlobalConfig,
    LLMBinding as DBLLMBinding, 
    TTIBinding as DBTTIBinding, 
    TTSBinding as DBTTSBinding, 
    STTBinding as DBSTTBinding, 
    TTVBinding as DBTTVBinding, 
    TTMBinding as DBTTMBinding, 
    RAGBinding as DBRAGBinding,
    SecretsBinding as DBSecretsBinding
)
from backend.models import UserAuthDetails, ForceSettingsPayload, ModelInfo, TaskInfo
from backend.models.admin import (
    LLMBindingCreate, LLMBindingUpdate, LLMBindingPublicAdmin,
    TTIBindingCreate, TTIBindingUpdate, TTIBindingPublicAdmin,
    TTSBindingCreate, TTSBindingUpdate, TTSBindingPublicAdmin,
    STTBindingCreate, STTBindingUpdate, STTBindingPublicAdmin,
    TTVBindingCreate, TTVBindingUpdate, TTVBindingPublicAdmin,
    TTMBindingCreate, TTMBindingUpdate, TTMBindingPublicAdmin,
    SecretsBindingCreate, SecretsBindingUpdate, SecretsBindingPublicAdmin,
    SecretsProfileAliasUpdate,
    ModelAliasUpdate, TtiModelAliasUpdate, TtsModelAliasUpdate, SttModelAliasUpdate,
    TtvModelAliasUpdate, TtmModelAliasUpdate,
    ModelAliasDelete, BindingModel, ModelNamePayload
)
from backend.models.personality_generation import GenerateIconRequest
from backend.session import (
    get_current_admin_user,
    user_sessions,
    get_user_lollms_client,
    build_lollms_client_from_params,
)


# --- Binding-probe hardening ------------------------------------------------
#
# `list_binding_models` is a SYNCHRONOUS lollms_client helper that performs
# network I/O with no timeout of its own (remote Ollama / LM Studio / llama.cpp
# servers). `asyncio.wait_for` only abandons the await — the worker thread keeps
# blocking. With 6 `/api/config/*-models` requests arriving at boot and several
# bindings each, the shared default executor filled up with stuck probes and
# **no thread was left for FastAPI's sync dependencies** (auth / DB), so every
# other endpoint hung until the browser's 60 s timeout. See the boot logs where
# the OPTIONS preflights answer 200 and the GETs never do.
#
# Fix: probes run on their own small executor, results are cached for a few
# seconds, and concurrent callers share one in-flight future.
_PROBE_EXECUTOR = ThreadPoolExecutor(max_workers=4, thread_name_prefix="binding-probe")
_PROBE_CACHE_TTL_S = 20.0
_probe_cache: Dict[Tuple[str, str, str], Tuple[float, List[Any]]] = {}
_probe_inflight: Dict[Tuple[str, str, str], Any] = {}
_probe_lock = threading.Lock()


def _clear_probe_cache() -> None:
    with _probe_lock:
        _probe_cache.clear()


def invalidate_model_cache(db: Session) -> None:
    """Invalidate the cached list of available models.

    Historically lived in ``backend.session``. It is defined locally here so the
    admin bindings router does not depend on a symbol that module no longer
    exports. The available-models endpoint caches its result under the
    ``cache_available_models`` key via ``get_system_cache`` / ``set_system_cache``;
    clearing that key forces the next request to rebuild the list from the live
    bindings. Any other per-user client caches are handled separately by
    ``_purge_user_client_caches``.
    """
    try:
        # ``get_available_models`` only consumes the cache when it is truthy
        # (``if cached_models:``). Writing an empty list therefore forces a
        # rebuild on the next request while staying compatible with every
        # ``set_system_cache`` implementation.
        set_system_cache(db, "cache_available_models", [])
    except Exception as e:
        trace_exception(e)

    # The LoLLMs v1 service caches its capabilities + models payload; drop it so
    # the next /lollms/v1/capabilities call reflects the new bindings.
    try:
        from backend.routers.services.lollms_v1 import invalidate_capabilities_cache
        invalidate_capabilities_cache(db)
    except Exception as e:
        trace_exception(e)

    # Model lists are about to change; drop the live probe cache too.
    _clear_probe_cache()


def _purge_user_client_caches(db: Session) -> None:
    """Force every live user session to rebuild its LLM client.

    ``invalidate_model_cache(db)`` only clears the *system* model list cache; it
    deliberately leaves each user's in-memory ``lollms_clients_cache`` intact.
    That is fine for cosmetic profile edits, but a context-size (``ctx_size`` /
    ``n_ctx``) change is NOT cosmetic: the ``llama-server`` process is spawned
    (or the client constructed) with the context window it had at build time.
    If we keep the cached client, a profile edited from 4096 to, say, 32768
    keeps serving requests against a 4096-token server and every longer prompt
    fails with ``exceed_context_size_error``.

    Clearing the per-user cache is cheap (the entries are lazily rebuilt on the
    next request) and guarantees the freshly-saved profile — including its
    context window — is actually applied.
    """
    for session_data in user_sessions.values():
        if isinstance(session_data, dict):
            session_data["lollms_clients_cache"] = {}

from backend.settings import settings
from backend.ws_manager import manager
from backend.task_manager import task_manager, Task
from backend.utils import get_system_cache, set_system_cache
from ascii_colors import trace_exception, ASCIIColors

bindings_management_router = APIRouter()

class BindingCommandRequest(BaseModel):
    command_name: str
    parameters: Dict[str, Any] = {}
    # Profile scope: when the command is declared under ``profile_commands`` the
    # runner passes the full profile dict (see ``build_profile_dict``) as the
    # ``profile`` kwarg. ``profile_alias`` selects which alias to assemble
    # (omitted -> the binding's default profile).
    profile_alias: Optional[str] = None
    profile: Optional[Dict[str, Any]] = None

class ZooInstallRequest(BaseModel):
    index: int

class ForceProfilesPayload(BaseModel):
    mode: str = "force_always" # "force_always", "force_once", "set_default", "set_beginner"
    lollms_model_name: Optional[str] = None
    tti_binding_model_name: Optional[str] = None
    tts_binding_model_name: Optional[str] = None
    stt_binding_model_name: Optional[str] = None
    ttv_binding_model_name: Optional[str] = None
    ttm_binding_model_name: Optional[str] = None
    rag_vectorizer_name: Optional[str] = None
    context_size: Optional[int] = None
    vlm_model_profile: Optional[str] = None

def _format_model_alias_dict(alias_data: Any) -> Optional[Dict[str, Any]]:
    if not alias_data:
        return None
    if isinstance(alias_data, dict):
        return alias_data.get('alias', alias_data) if 'alias' in alias_data else alias_data
    return {"title": str(alias_data)}

def _filter_models_by_modality(models: List[str], modality: str) -> List[str]:
    """Filters raw provider model listings to strictly isolate models relevant to the specified modality."""
    if not models:
        return []

    mod = (modality or "llm").lower()

    if mod == "tti":
        image_keywords = {
            'image', 'dall-e', 'flux', 'stable-diffusion', 'sdxl', 'sd-', 'sd_', 'diffusion',
            'imagen', 'dreamshaper', 'deliberate', 'photoreal', 'safetensors', 'ckpt',
            'recraft', 'ideogram', 'playground', 'aurora', 'aura-flow', 'pixart', 'kolors',
            'kandinsky', 'bria', 'proteus', 'midjourney', 'inpaint', 'paint', 'canvas', 'illustrious'
        }
        matched = [m for m in models if any(k in m.lower() for k in image_keywords)]
        return matched if matched else models

    elif mod == "ttv":
        video_keywords = {'video', 'svd', 'cogvideox', 'luma', 'kling', 'runway', 'gen-2', 'gen-3', 'hunyuan-video', 'animate', 'animatediff', 'pika', 'sora', 'mochi', 'wan'}
        matched = [m for m in models if any(k in m.lower() for k in video_keywords)]
        return matched if matched else models

    elif mod == "ttm":
        music_keywords = {'music', 'audio', 'audioldm', 'musicgen', 'stable-audio', 'suno', 'udio', 'bark', 'riffusion'}
        matched = [m for m in models if any(k in m.lower() for k in music_keywords)]
        return matched if matched else models

    elif mod == "tts":
        tts_keywords = {'tts', 'speech', 'voice', 'elevenlabs', 'kokoro', 'chatter', 'f5-tts', 'fish-speech', 'xtts', 'vits', 'piper', 'coqui', 'alloy', 'echo', 'fable', 'onyx', 'nova', 'shimmer'}
        matched = [m for m in models if any(k in m.lower() for k in tts_keywords)]
        return matched if matched else models

    elif mod == "stt":
        stt_keywords = {'whisper', 'transcribe', 'stt', 'asr', 'conformer', 'sensevoice', 'moonshine'}
        matched = [m for m in models if any(k in m.lower() for k in stt_keywords)]
        return matched if matched else models

    elif mod == "rag":
        rag_keywords = {'embed', 'embedding', 'bge', 'e5', 'minilm', 'text-embedding', 'gte', 'nomic', 'voyage', 'cohere'}
        matched = [m for m in models if any(k in m.lower() for k in rag_keywords)]
        return matched if matched else models

    elif mod == "llm":
        excluded_exts = {'.safetensors', '.ckpt', '.pt'}
        matched = [m for m in models if not any(m.lower().endswith(ext) for ext in excluded_exts)]
        return matched if matched else models

    return models

# Commands that must never be handed a progress hook even when their method
# accepts **kwargs (they are pure diagnostics and would ignore/misuse it).
_NO_PROGRESS_COMMANDS = frozenset({
    "status", "ps", "binary_info", "list_models", "list_binary_versions",
    "list_tuned_models", "get_active_model_info", "test_connection",
    "get_user_balance", "get_credits", "validate_key", "info", "check_installation",
    "get_zoo",
})


# Declared command name -> real method name on the binding class, per modality.
# Needed where a ``description.yaml`` advertises a descriptive command name while
# the implementing class exposes a shorter one (upstream manifest drift). The
# alias only applies when the declared name is NOT itself a method.
_COMMAND_METHOD_ALIASES: Dict[str, Dict[str, str]] = {
    "secrets": {
        "unlock_vault": "unlock",
        "lock_vault": "lock",
        "rotate_key": "rotate_key",
        "test_profile": "test_profile",
    },
}


# Parameters the host must expose for a declared command when the manifest omits
# them but the implementation needs them (e.g. a server-side ``unlock`` cannot
# call ``getpass``). Keyed by modality -> declared command -> param declarations.
_COMMAND_EXTRA_PARAMETERS: Dict[str, Dict[str, List[Dict[str, Any]]]] = {
    "secrets": {
        "unlock_vault": [
            {
                "name": "passphrase",
                "type": "password",
                "mandatory": True,
                "description": "Vault passphrase used to derive the master key.",
                "is_secret": True,
            }
        ],
    },
}


def _augment_command_parameters(desc: Dict[str, Any], binding_type: str) -> Dict[str, Any]:
    """Add host-declared parameters to commands whose manifest omits them.

    A binding may declare a command without its inputs while the implementing
    method needs them (secret ``unlock`` reads a ``passphrase`` kwarg and would
    otherwise fall back to ``getpass`` — impossible in a server task). Only
    missing names are added, so the manifest stays authoritative.
    """
    extras = _COMMAND_EXTRA_PARAMETERS.get(binding_type)
    if not extras or not isinstance(desc, dict):
        return desc
    for scope_key in ("commands", "profile_commands"):
        for cmd in (desc.get(scope_key) or []):
            if not isinstance(cmd, dict):
                continue
            wanted = extras.get(cmd.get("name"))
            if not wanted:
                continue
            existing = cmd.get("parameters") or []
            known = {p.get("name") for p in existing if isinstance(p, dict)}
            for extra in wanted:
                if extra["name"] not in known:
                    existing = [*existing, dict(extra)]
            cmd["parameters"] = existing
    return desc


def _resolve_command_method_name(service: Any, command_name: str, binding_type: str) -> Optional[str]:
    """Return the method name to call on *service* for a declared command.

    A declared command name wins when the binding actually implements it. Else
    the modality alias table is consulted (manifest drift), and only a target
    that exists on the instance is accepted. Returns None when neither matches.
    """
    if service is None or not command_name:
        return None
    if callable(getattr(service, command_name, None)):
        return command_name
    alias = _COMMAND_METHOD_ALIASES.get(binding_type, {}).get(command_name)
    if alias and callable(getattr(service, alias, None)):
        return alias
    return None


def _resolve_binding_command_methods(name: str, binding_type: str) -> Optional[set]:
    """Return the set of method names exposed by a binding's implementing class.

    Imported lazily and defensively: a binding whose optional dependencies are
    missing must not break manifest discovery. Returns ``None`` when the class
    cannot be resolved (callers then treat no command as invocable rather than
    claiming every declared command is runnable).
    """
    if binding_type not in ("llm", "tti", "tts", "stt", "ttm", "ttv", "rag", "secrets"):
        return None
    if binding_type == "secrets":
        # Secret providers live in their own package family (managed by the
        # secret-binding manager), not under ``<modality>_bindings``.
        module_name = f"lollms_client.secret_bindings.{name}"
    else:
        module_name = f"lollms_client.{binding_type}_bindings.{name}"
    try:
        import importlib
        module = importlib.import_module(module_name)
    except Exception:
        return None
    binding_cls = None
    for attr in dir(module):
        obj = getattr(module, attr)
        if isinstance(obj, type) and attr != "LollmsBaseBinding" and "Binding" in attr:
            binding_cls = obj
            break
    if binding_cls is None:
        return None
    method_names = set()
    for cmd_name in dir(binding_cls):
        if cmd_name.startswith("_"):
            continue
        try:
            if callable(getattr(binding_cls, cmd_name)):
                method_names.add(cmd_name)
        except Exception:
            continue
    # A manifest may declare a command under a descriptive name while the class
    # exposes it under a shorter one (e.g. secret bindings declare ``unlock_vault``
    # but implement ``unlock``). Expose the aliases so the admin UI can mark those
    # declared commands as invocable instead of dead.
    for declared, target in _COMMAND_METHOD_ALIASES.get(binding_type, {}).items():
        if target in method_names:
            method_names.add(declared)
    return method_names


def _normalize_binding_desc(name: str, desc: Dict[str, Any], binding_type: str = "llm") -> Dict[str, Any]:
    base_info = {
        "name": name,
        "binding_name": name,
        "title": name.replace('_', ' ').title(),
        "input_parameters": [],
        "model_parameters": [],
        "commands": [],
        "description": "",
        "is_degraded": False
    }

    if not desc or not isinstance(desc, dict):
        base_info["is_degraded"] = False
        base_info["description"] = f"{name.replace('_', ' ').title()} {binding_type.upper()} engine."

        if name in ("minimax", "minimax_music"):
            base_info["title"] = "MiniMax Music 3"
            base_info["description"] = "MiniMax Music 3 API for full-length songs with vocals and arrangement."
            base_info["input_parameters"] = [
                {"name": "api_key", "type": "str", "mandatory": True, "description": "MiniMax API Key"},
                {"name": "group_id", "type": "str", "mandatory": False, "description": "MiniMax Group ID"},
                {"name": "host_address", "type": "str", "mandatory": False, "description": "API Base URL (https://api.minimax.chat/v1)"},
                {"name": "model_name", "type": "str", "mandatory": False, "description": "Default model (music-01)"}
            ]
        elif name == "diffusers":
            base_info["title"] = "HuggingFace Diffusers"
            base_info["description"] = "Local open-weights diffusion model pipeline."
            base_info["input_parameters"] = [
                {"name": "model_name", "type": "str", "mandatory": False, "description": "HuggingFace model ID or local path"},
                {"name": "device", "type": "str", "mandatory": False, "options": ["cuda", "cpu", "mps"], "description": "Inference device"}
            ]
        elif name in ("musicgen", "audiocraft"):
            base_info["title"] = "Meta MusicGen"
            base_info["description"] = "Meta AudioCraft MusicGen model."
            base_info["input_parameters"] = [
                {"name": "model_size", "type": "str", "mandatory": False, "options": ["small", "medium", "melody", "large"], "description": "Model size"},
                {"name": "device", "type": "str", "mandatory": False, "options": ["cuda", "cpu"], "description": "Device"}
            ]
        elif name in ("whisper_local", "whisper_cpp"):
            base_info["title"] = name.replace('_', ' ').title()
            base_info["input_parameters"] = [
                {"name": "model_name", "type": "str", "mandatory": False, "description": "Model size (tiny, base, small, medium, large-v3)"},
                {"name": "device", "type": "str", "mandatory": False, "options": ["cuda", "cpu"], "description": "Device"}
            ]
        return base_info

    if "error" in desc:
        base_info["is_degraded"] = True
        base_info["description"] = f"⚠️ **Binding Notice**: {desc['error']}"
        base_info["name"] = desc.get("name", name)
        base_info["binding_name"] = desc.get("binding_name", name)
        return base_info

    desc['binding_name'] = desc.get('binding_name', name)
    desc['name'] = desc.get('name', name)
    desc['title'] = desc.get('title', desc.get('name', name).replace('_', ' ').title())
        
    if not desc.get('input_parameters'):
        if desc.get('global_input_parameters'):
            desc['input_parameters'] = desc['global_input_parameters']
        elif desc.get('parameters'):
            desc['input_parameters'] = desc['parameters']
        elif desc.get('config'): 
            desc['input_parameters'] = desc['config']
        else:
            desc['input_parameters'] = []
            
    if not desc.get('model_parameters'):
        if desc.get('model_input_parameters'):
            desc['model_parameters'] = desc['model_input_parameters']
        else:
            desc['model_parameters'] = []

    # -- Command help normalization ----------------------------------------
    # Normalize BOTH command families declared in description.yaml via the
    # shared lollms_client command schema (``binding_command_schema``):
    #   * ``commands:``         -> binding scope   (binding.<name>(**params))
    #   * ``profile_commands:`` -> profile scope   (binding.<name>(profile=..., **params))
    # Each entry carries scope/interactive/co_commands and the full parameter
    # vocabulary (options_from, default_from, show_if, widget, is_secret) so the
    # admin UI renders every declared control without binding-specific knowledge.
    #
    # ``invocable`` must be True only when the binding actually exposes the
    # command's method - exactly like ``LollmsBaseBinding.get_command_help()``.
    # Discovery happens without instantiating the binding, so we reflect on the
    # binding CLASS: declared-but-unimplemented commands then surface as
    # greyed-out in the UI instead of failing at run time.
    command_methods = _resolve_binding_command_methods(name, binding_type)
    normalized = normalize_declared_commands(desc, command_methods)
    desc['commands'] = normalized.get("commands", [])
    desc['profile_commands'] = normalized.get("profile_commands", [])

    return desc

def _process_binding_config(binding_name: str, config: Dict[str, Any], binding_type: str = "llm") -> Dict[str, Any]:
    raw_desc = get_binding_desc(binding_name, binding_type)
    binding_desc = _normalize_binding_desc(binding_name, raw_desc, binding_type)
    
    if "error" in binding_desc:
        return config

    all_params = binding_desc.get("input_parameters", []) + binding_desc.get("model_parameters", [])
    param_types = {p["name"]: p["type"] for p in all_params}
    
    processed_config = {}
    for key, value in config.items():
        if value is None or value == '':
            processed_config[key] = value
            continue

        target_type = param_types.get(key)
        if not target_type:
            processed_config[key] = value
            continue

        normalised_type = str(target_type).lower()
        try:
            if normalised_type in ('int', 'integer'):
                processed_config[key] = int(value)
            elif normalised_type in ('float', 'double', 'number'):
                processed_config[key] = float(value)
            elif normalised_type in ('bool', 'boolean'):
                processed_config[key] = str(value).lower() in ('true', '1', 'yes', 'on')
            else:
                processed_config[key] = value
        except (ValueError, TypeError):
            processed_config[key] = value


    return processed_config

def _get_effective_config(binding_data: Any) -> Dict[str, Any]:
    if isinstance(binding_data, dict):
        config = binding_data.get('config', {}).copy() if binding_data.get('config') else {}
        default_model = binding_data.get('default_model_name')
        model_aliases = binding_data.get('model_aliases')
    else:
        config = binding_data.config.copy() if binding_data.config else {}
        default_model = binding_data.default_model_name
        model_aliases = binding_data.model_aliases

    if default_model and model_aliases:
        try:
            if isinstance(model_aliases, str):
                model_aliases = json.loads(model_aliases)
            
            if isinstance(model_aliases, dict) and default_model in model_aliases:
                alias_wrapper = model_aliases[default_model]
                alias_config = alias_wrapper.get('alias', {}) if isinstance(alias_wrapper, dict) and 'alias' in alias_wrapper else alias_wrapper
                metadata_keys = ['title', 'description', 'icon', 'original_model_name', 'name', 'ctx_size', 'forced_context_size', 'temperature', 'top_k', 'top_p', 'repeat_penalty', 'repeat_last_n', 'reasoning_effort', 'reasoning_activation', 'reasoning_summary', 'has_vision', 'vision_enabled', 'ctx_size_locked', 'allow_parameters_override', 'routing_config', 'vlm_model_profile']
                for k, v in alias_config.items():
                    if k not in metadata_keys and v is not None:
                        config[k] = v
        except Exception as e:
            ASCIIColors.warning(f"Error merging alias config for {default_model}: {e}")
            
    return config

_MODALITY_BINDING_SPEC = {
    # binding_type -> (constructor kwarg for the binding name/config, attr)
    "llm": ("llm_binding_name", "llm"),
    "tti": ("tti_binding_name", "tti"),
    "tts": ("tts_binding_name", "tts"),
    "stt": ("stt_binding_name", "stt"),
    "ttv": ("ttv_binding_name", "ttv"),
    "ttm": ("ttm_binding_name", "ttm"),
    "rag": ("rag_binding_name", "rag"),
    "secrets": ("secret_binding_name", "secrets"),
}


def _get_binding_instance(binding_type: str, binding_name: str, config: Dict[str, Any], alias: Optional[str] = None):
    """Build a DEDICATED client bound to *binding_name* and return its live binding.

    Binding commands are maintenance operations on the SPECIFIC binding named by
    ``binding_name`` (e.g. 'llama_cpp_server'), NOT on the user's active model.
    Bindings are lazily loaded, so we build a dedicated single-binding client and
    explicitly ensure that binding is mounted before returning the instance.
    This keeps every modality (llm/tti/tts/stt/ttv/ttm/rag) independent of the
    user's currently-active default, and works uniformly for all bindings that
    expose ``commands:`` in their description.yaml.
    """
    safe_config = config.copy() if config else {}
    safe_config['model_name'] = None

    spec = _MODALITY_BINDING_SPEC.get(binding_type)
    if spec is None:
        return None
    name_kwarg, attr = spec

    # Pass ONLY real constructor kwargs for the target modality. ``load_*``
    # flags are not LollmsClient parameters (they fall into **kwargs); loading
    # is driven by the registered profile plus the explicit ensure_*() call
    # below, so we do not leak bogus kwargs into the client/binding.
    client_kwargs: Dict[str, Any] = {
        name_kwarg: binding_name,
        f"{binding_type}_binding_config": safe_config,
    }

    _lc = LollmsClient(**client_kwargs)

    # Lazily-mounted bindings: ensure the instance exists before reading it.
    ensure_fn = getattr(_lc, f"ensure_{binding_type}", None)
    if callable(ensure_fn):
        try:
            ensure_fn(alias)
        except TypeError:
            try:
                ensure_fn()
            except Exception:
                pass
        except Exception:
            pass
    return getattr(_lc, attr, None)

def _resolve_command_parameter_safe(
    binding_data: Dict[str, Any],
    binding_type: str,
    payload: Dict[str, Any],
) -> Dict[str, Any]:
    """Shared implementation for dynamic parameter option/default resolution.

    Never raises: any failure (missing binding class, hook error, ...) yields an
    empty ``options`` list and ``default: None`` so the UI keeps its static form.
    """
    try:
        command_name = str(payload.get("command_name") or "")
        param_name = str(payload.get("parameter") or "")
        profile_alias = payload.get("profile_alias")
        raw_desc = get_binding_desc(binding_data.get("name"), binding_type) or {}
        decl = command_by_name(raw_desc, command_name) or {}
        pdecl = None
        for p in (decl.get("parameters") or []):
            if isinstance(p, dict) and p.get("name") == param_name:
                pdecl = p
                break
        if not pdecl:
            return {"options": [], "default": None}
        effective_config = _get_effective_config(binding_data)
        service = _get_binding_instance(binding_type, binding_data["name"], effective_config, binding_data.get("alias"))
        profile = build_profile_dict(binding_data, profile_alias) if command_scope(raw_desc, command_name) == SCOPE_PROFILE else None
        options = resolve_options(service, pdecl, profile=profile) if pdecl.get("options_from") else (pdecl.get("options") or [])
        default = resolve_default(service, pdecl, profile=profile) if pdecl.get("default_from") else pdecl.get("default")
        return {"options": options or [], "default": default}
    except Exception as e:
        trace_exception(e)
        return {"options": [], "default": None}


def _is_profile_command(binding_name: Optional[str], binding_type: str, command_name: str) -> bool:
    """True when ``command_name`` is declared under ``profile_commands:``."""
    if not binding_name or not command_name:
        return False
    try:
        raw = get_binding_desc(binding_name, binding_type)
    except Exception:
        return False
    return command_scope(raw or {}, command_name) == SCOPE_PROFILE


def _execute_binding_command_task(
    task: Task,
    binding_type: str,
    binding_data: Dict,
    command_name: str,
    parameters: Dict[str, Any],
    username: str,
    profile_alias: Optional[str] = None,
    profile: Optional[Dict[str, Any]] = None,
):
    task.log(f"Starting execution of command '{command_name}' for {binding_type.upper()} binding '{binding_data['alias']}'...")
    task.set_progress(10)
    try:
        service = None
        lc = None
        if binding_type == "llm":
            # Binding commands are maintenance operations on the SPECIFIC binding
            # identified by ``binding_data['name']`` (e.g. 'llama_cpp_server'),
            # NOT on the user's currently-active model. LLM bindings are lazily
            # loaded, so ``lc.llm`` of a shared user client may be None or may be
            # an unrelated binding (the global default, e.g. vllm). Binding
            # configuration must therefore be decorrelated from the user's active
            # use: build a DEDICATED client bound directly to this binding name.
            effective_config = _get_effective_config(binding_data)
            try:
                service = _get_binding_instance(binding_type, binding_data['name'], effective_config, binding_data.get('alias'))
            except Exception as dedicated_err:
                task.log(f"[dispatch] dedicated binding build failed: {dedicated_err}", "WARNING")
                service = None

            # Fallback: the shared user client, mounted on the profile that
            # actually belongs to THIS binding's alias (never the active default).
            if not service:
                lc = build_lollms_client_from_params(username=username, binding_alias=binding_data['alias'], llm_params=None, load_mcp=False, callback=lollms_init_watcher)
                wanted_alias = binding_data.get('alias')
                if hasattr(lc, "ensure_llm"):
                    # ensure_llm(alias) mounts that specific profile when present,
                    # avoiding the active-default (vllm) mismatch.
                    try:
                        lc.ensure_llm(wanted_alias)
                    except TypeError:
                        lc.ensure_llm()
                service = getattr(lc, "llm", None)
                # Verify the mounted binding actually matches the requested one.
                if service is not None:
                    mounted_name = getattr(service, "binding_name", None)
                    requested_name = binding_data['name']
                    if mounted_name and mounted_name != requested_name:
                        task.log(
                            f"[dispatch] mounted binding '{mounted_name}' does not "
                            f"match requested '{requested_name}'; ignoring.",
                            "WARNING",
                        )
                        service = None
            if not service:
                init_err = ""
                if lc is not None:
                    try:
                        init_err = getattr(lc, "_binding_init_errors", {}).get("llm", "")
                    except Exception:
                        init_err = ""
                task.log(
                    f"[dispatch] could not obtain an instance of binding "
                    f"'{binding_data['name']}' (alias '{binding_data.get('alias')}')"
                    + (f": {init_err}" if init_err else "")
                    + ". Check dependencies and server logs.",
                    "ERROR",
                )
        else:
            effective_config = _get_effective_config(binding_data)
            service = _get_binding_instance(binding_type, binding_data['name'], effective_config, binding_data.get('alias'))
        
        if not service:
             raise Exception(f"{binding_type.upper()} engine could not be initialized.")

        _method_name = _resolve_command_method_name(service, command_name, binding_type)
        if _method_name:
             method = getattr(service, _method_name)
             if callable(method):
                 sig = inspect.signature(method)

                 # Profile-scope commands (``profile_commands:`` in
                 # description.yaml) are invoked as
                 # ``binding.<name>(profile=<profile dict>, **params)``. The full
                 # profile dict aggregates the per-profile config keys plus an
                 # ``alias`` entry. It is injected ONLY when the method declares
                 # a ``profile`` parameter (or accepts **kwargs) so binding-scope
                 # commands are unaffected.
                 _profile_dict: Optional[Dict[str, Any]] = None
                 if profile is not None or profile_alias:
                     _profile_dict = build_profile_dict(binding_data, profile_alias)
                     # An explicit profile payload from the caller wins over the
                     # assembled one (lets a UI pass a dirty profile).
                     if isinstance(profile, dict):
                         _profile_dict = {**(_profile_dict or {}), **profile}
                 elif _is_profile_command(binding_data.get('name'), binding_type, command_name):
                     _profile_dict = build_profile_dict(binding_data, None)

                 _has_profile_param = 'profile' in sig.parameters or any(
                     p.kind is inspect.Parameter.VAR_KEYWORD
                     for p in sig.parameters.values()
                 )
                 if _profile_dict is not None and _has_profile_param:
                     parameters = dict(parameters)
                     parameters['profile'] = _profile_dict

                 # Seed any undeclared/missing parameter default using the
                 # manifest's ``default_from`` dynamic hook (profile-aware),
                 # e.g. a profile command's current voice.
                 _raw_desc = None
                 try:
                     _raw_desc = get_binding_desc(binding_data.get('name'), binding_type)
                 except Exception:
                     _raw_desc = None
                 if _raw_desc:
                     _cmd_decl = command_by_name(_raw_desc, command_name)
                     for _pdecl in ((_cmd_decl or {}).get("parameters") or []):
                         if not isinstance(_pdecl, dict):
                             continue
                         _pname = _pdecl.get("name")
                         if not _pname:
                             continue
                         if parameters.get(_pname) in (None, "") and (
                             _pdecl.get("default_from") or _pdecl.get("default") is not None
                         ):
                             _resolved = resolve_default(service, _pdecl, profile=_profile_dict)
                             if _resolved is not None:
                                 parameters[_pname] = _resolved

                 # Progress hook. lollms_client bindings are NOT consistent about
                 # the kwarg name: the commands contract documents ``callback``,
                 # while several real bindings (llama_cpp_server.pull_model,
                 # ttv/ttm diffusers.pull_model, acestep_cpp.*) declare
                 # ``progress_callback`` instead. Inject whichever name the method
                 # accepts (both when it accepts both - acestep_cpp does).
                 _has_var_kw = any(
                     p.kind is inspect.Parameter.VAR_KEYWORD
                     for p in sig.parameters.values()
                 )
                 _declares_callback = 'callback' in sig.parameters
                 _declares_progress_callback = 'progress_callback' in sig.parameters

                 def _progress_reporter(data: dict):
                     payload = data if isinstance(data, dict) else {"message": str(data)}
                     status = (
                         payload.get('status')
                         or payload.get('stage')
                         or payload.get('message')
                         or 'Processing...'
                     )
                     task.log(str(status))
                     total = payload.get('total', 100) or 100
                     completed = payload.get('completed', payload.get('downloaded', 0)) or 0
                     if total and total > 0:
                         task.set_progress(min(100.0, (completed / total) * 100))

                 if _declares_callback or _declares_progress_callback:
                     if _declares_callback:
                         parameters['callback'] = _progress_reporter
                     if _declares_progress_callback:
                         parameters['progress_callback'] = _progress_reporter
                 elif _has_var_kw and command_name not in _NO_PROGRESS_COMMANDS:
                     # Method accepts **kwargs - advertise progress under the
                     # documented name so bindings that read it from kwargs work.
                     parameters['callback'] = _progress_reporter

                 # Interactive commands: a method may declare ``request_input``
                 # to ask the user for structured input mid-run (e.g. pick a
                 # model from a live list). We inject a callable that blocks the
                 # task thread until the frontend answers via
                 # POST /api/tasks/{task_id}/input.
                 if 'request_input' in sig.parameters:
                     def _request_input(spec, timeout: float = 600.0):
                         task.log(f"[interactive] request_input emitted (fields: {[f.get('name') for f in (spec.get('fields') or [])]}); awaiting user answer...")
                         answer = task.request_input(spec, timeout=timeout)
                         task.log("[interactive] user answered." if answer is not None else "[interactive] no answer (cancelled/timeout).")
                         return answer
                     parameters['request_input'] = _request_input


                 # Coerce incoming values against annotated types so admin-panel
                 # string fields become ints/bools/floats as the binding expects.
                 coerced: Dict[str, Any] = {}
                 for name, value in parameters.items():
                     ann = sig.parameters[name].annotation if name in sig.parameters else None
                     if value is None or value == "":
                         coerced[name] = value
                         continue
                     try:
                         if ann in (int, "int"):
                             coerced[name] = int(value)
                         elif ann in (float, "float"):
                             coerced[name] = float(value)
                         elif ann in (bool, "bool"):
                             coerced[name] = str(value).lower() in ("true", "1", "yes", "on")
                         else:
                             coerced[name] = value
                     except (ValueError, TypeError):
                         coerced[name] = value

                 # Fail fast with an explicit, actionable message when the
                 # admin form forgot a required argument, instead of a raw
                 # Python TypeError.
                 missing: list[str] = []
                 for p_name, p_obj in sig.parameters.items():
                     if p_name in ("self", "callback", "progress_callback", "request_input", "profile"):
                         continue
                     if p_obj.kind in (inspect.Parameter.VAR_POSITIONAL, inspect.Parameter.VAR_KEYWORD):
                         continue
                     if p_obj.default is inspect.Parameter.empty and p_name not in coerced:
                         missing.append(p_name)
                 if missing:
                     raise ValueError(
                         f"Command '{command_name}' is missing required parameter(s): "
                         f"{', '.join(missing)}. Fill them in the admin command form "
                         f"and retry."
                     )

                 result = method(**coerced)

                 # Interpret the command return contract (mirrors lollms_client's
                 # ``_run_command_capture_output``): commands report failure as
                 # ``{"status": False, "message": ...}`` or a truthy ``error``
                 # key, and return a plain bool for simple outcomes. Anything
                 # else (dict without a failure flag, or a non-dict payload) is
                 # treated as success. Commands must never raise for expected
                 # failures - so honouring the dict here is what turns a
                 # reported failure into a FAILED task instead of a false
                 # "completed successfully".
                 ok, failure_message = _interpret_command_result(command_name, result)
                 if not ok:
                     raise Exception(failure_message)

                 # Rich output envelope: a command may additionally return an
                 # ``outputs[]`` list (audio clip, options list, table, action,
                 # ...) documented by the manifest. Surface it on the task result
                 # so the admin UI can render rich widgets without special-casing
                 # the binding.
                 rich_outputs = extract_rich_outputs(result)
                 if rich_outputs and isinstance(result, dict):
                     result = dict(result)
                     result["outputs"] = rich_outputs

                 task.log(f"Command '{command_name}' completed successfully.")
                 task.set_progress(100)
                 return result

        raise Exception(f"Command '{command_name}' not supported by binding '{binding_data['name']}'.")
    except Exception as e:
        task.log(f"Command execution failed: {e}", "ERROR")
        trace_exception(e)
        raise e


def _interpret_command_result(command_name: str, result: Any) -> Tuple[bool, str]:
    """Decide whether a command's return value signals success.

    Returns ``(ok, failure_message)``. ``failure_message`` is empty when ``ok``
    is True. Semantics match ``lollms_client``'s command runner:

      * ``dict``  - failed when ``status is False``, when ``success is False``,
        or when a truthy ``error`` key is present and no explicit success flag.
      * ``bool``  - used directly as the outcome.
      * anything else - success.
    """
    if isinstance(result, dict):
        status = result.get("status", result.get("success"))
        message = (
            result.get("message")
            or result.get("error")
            or result.get("result")
            or ""
        )
        if status is False or (status is None and result.get("error")):
            return False, str(message or f"Command '{command_name}' reported failure.")
        return True, ""

    if isinstance(result, bool):
        if result:
            return True, ""
        return False, f"Command '{command_name}' returned False."

    return True, ""


def _zoo_from_live_models(obj) -> List[Dict[str, Any]]:
    """Synthesizes a zoo-shaped catalogue from a binding's *live* model list.

    Some engines (Ollama, vLLM, LM Studio, most OpenAI-compatible servers)
    do not publish a static "downloadable zoo" — they only expose a
    ``list_models()`` endpoint returning the models the server already serves.
    From the admin's perspective those *are* the installable/selectable
    models, so when the static zoo is empty we present them as a zoo.

    The returned entries honour the same dict shape as ``get_zoo()``
    (``name``/``description``/``size``/``type``/``link``) so the frontend and
    install paths require zero changes.
    """
    if obj is None:
        return []
    list_models = getattr(obj, 'list_models', None)
    if not callable(list_models):
        return []

    # A class-only object has not been instantiated; ``list_models`` needs a
    # live server, so try it bound to the instance/class as-is. Instances from
    # ``_get_binding_instance`` are the useful case here.
    try:
        raw_models = list_models()
    except Exception as e:
        ASCIIColors.warning(f"[LOLLMS_DEBUG] live list_models() failed on {obj!r}: {e}")
        return []

    if not isinstance(raw_models, (list, tuple)):
        return []

    synthesized: List[Dict[str, Any]] = []
    for entry in raw_models:
        name = None
        description = ''
        size = None
        mtype = None
        link = None

        if isinstance(entry, str):
            name = entry
        elif isinstance(entry, dict):
            name = (
                entry.get('model_name')
                or entry.get('original_model_name')
                or entry.get('name')
                or entry.get('id')
            )
            description = entry.get('description') or entry.get('owned_by') or ''
            size = entry.get('size')
            mtype = entry.get('type') or entry.get('object')
            link = entry.get('link')
        else:
            # Fallback: attribute-style model records.
            name = (
                getattr(entry, 'model_name', None)
                or getattr(entry, 'original_model_name', None)
                or getattr(entry, 'name', None)
                or getattr(entry, 'id', None)
            )
            description = getattr(entry, 'description', '') or getattr(entry, 'owned_by', '') or ''
            size = getattr(entry, 'size', None)
            mtype = getattr(entry, 'type', None) or getattr(entry, 'object', None)
            link = getattr(entry, 'link', None)

        if not name:
            continue

        synthesized.append({
            'name': str(name),
            # Signal to any UI that wants to distinguish this from a
            # downloadable catalogue entry: it is already installed/served.
            'description': description or 'Model served by the binding (live catalogue).',
            'size': size,
            'type': mtype or 'served',
            'link': link,
            'is_installed': True,
            'source': 'live',
        })

    return synthesized


def _normalize_zoo_result(result) -> List[Dict[str, Any]]:
    """Normalizes any zoo getter return value into a ``List[Dict]``.

    Bindings expose their catalogue in several shapes:
      * a list of model/variant dicts (already correct),
      * ``{"models": {model_id: {...}}}`` (grouped; e.g. llama_cpp_server),
      * ``{"models": [ {...}, ... ]}`` (grouped but list-valued).

    The admin endpoint declares ``response_model=List[Dict[str, Any]]`` so a
    raw dict return previously produced a FastAPI ResponseValidationError (500).
    This flattens grouped shapes into a stable, indexed list.
    """
    if not result:
        return []
    if isinstance(result, list):
        return [e for e in result if isinstance(e, dict)]

    if isinstance(result, dict):
        models = result.get("models", result)
        if isinstance(models, list):
            return [e for e in models if isinstance(e, dict)]
        if isinstance(models, dict):
            rows: List[Dict[str, Any]] = []
            flat_index = 0
            for model_id, entry in models.items():
                if not isinstance(entry, dict):
                    continue
                repo = entry.get("repo") or model_id
                mmproj_files = entry.get("mmproj_files") or []
                mmproj_names = [
                    str(mp["file"])
                    for mp in mmproj_files
                    if isinstance(mp, dict) and mp.get("file")
                ]
                variants = entry.get("variants") or []
                if not isinstance(variants, list):
                    variants = []
                for variant in variants:
                    if not isinstance(variant, dict):
                        continue
                    rows.append(
                        {
                            "index": flat_index,
                            "model_id": model_id,
                            "name": variant.get("file") or entry.get("name") or model_id,
                            "model_name": entry.get("name") or model_id,
                            "repo": repo,
                            "filename": variant.get("file"),
                            "quant": variant.get("quant"),
                            "size_gb": variant.get("size_gb"),
                            "notes": variant.get("notes"),
                            "description": entry.get("description"),
                            "context_size": entry.get("context_size"),
                            "tags": entry.get("tags") or [],
                            "mmproj_files": mmproj_names,
                            "has_mmproj": bool(mmproj_names),
                        }
                    )
                    flat_index += 1
            return rows

    return []


def _extract_zoo_from_object(obj) -> List[Dict[str, Any]]:
    """Reads the model-zoo catalogue from a binding *or* a binding class.

    The zoo is static catalogue data (names/descriptions/sizes). It is exposed
    on the binding class (or on instances) via ``list_models_zoo`` /
    ``get_models_zoo`` / ``models_zoo``. This helper tries all three shapes so
    a class-only object (no live server) works the same as an instance.
    """
    if obj is None:
        return []

    # When ``obj`` is a *class* it has not been instantiated. Many zoo getters
    # are plain instance methods whose body never touches ``self`` (e.g. the
    # base ``LollmsLLMBinding.get_zoo`` reads a module-local ``zoo.json`` via
    # ``__file__``). Such methods can be invoked on the class by supplying
    # ``None`` as ``self``. This is the key to reading the catalogue while the
    # remote engine is offline (the connecting ``__init__`` is skipped entirely).
    is_class = isinstance(obj, type)

    for getter_name in ('get_zoo', 'list_models_zoo', 'get_models_zoo'):
        getter = getattr(obj, getter_name, None)
        if not callable(getter):
            continue
        # 1. Try the plain call (works for static/class methods and instances).
        try:
            result = getter()
            normalized = _normalize_zoo_result(result)
            if normalized:
                return normalized
        except Exception as e:
            ASCIIColors.warning(f"[LOLLMS_DEBUG] zoo getter '{getter_name}' plain call failed on {obj!r}: {e}")
        # 2. Class-only fallback: call the unbound method with ``None`` as self.
        #    Fails harmlessly for methods that genuinely need instance state.
        if is_class:
            try:
                result = getter(None)
                normalized = _normalize_zoo_result(result)
                if normalized:
                    return normalized
            except Exception as e:
                ASCIIColors.warning(f"[LOLLMS_DEBUG] zoo getter '{getter_name}' None-self call failed on {obj!r}: {e}")

    try:
        if hasattr(obj, 'models_zoo'):
            zoo = getattr(obj, 'models_zoo')
            return zoo() if callable(zoo) else (zoo or [])
    except Exception as e:
        trace_exception(e)
    return []


def _get_binding_zoo(binding_record, binding_type: str) -> List[Dict[str, Any]]:
    """Returns the model zoo for a binding in a connection-independent way.

    The zoo is *catalogue* data (no live server needed). The old implementation
    built a live binding instance first, which fails whenever the remote server
    is unreachable — even though the zoo data is available statically. We now:
      1. Try a live instance (best case: gives the exact catalogue the engine exposes).
      2. On any failure, fall back to the binding *class* and read its static zoo,
         so administrators can still browse/install models when the server is down.
    """
    # 1. Live instance path (unchanged behaviour when the server is reachable).
    try:
        config = _get_effective_config(binding_record)
        service = _get_binding_instance(binding_type, binding_record.name, config)
        zoo = _extract_zoo_from_object(service)
        if zoo:
            return zoo
        # NEW: no static zoo, but the engine may still SERVE models via
        # ``list_models()`` (Ollama / vLLM / OpenAI-compatible / LM Studio).
        # Surface those as zoo entries so admins can install/select them.
        live_zoo = _zoo_from_live_models(service)
        if live_zoo:
            return live_zoo
    except Exception as e:
        # Expected when the remote engine is offline; fall through to class path.
        ASCIIColors.warning(f"Live zoo probe failed for '{binding_record.name}' ({binding_type}); trying class-level zoo: {e}")

    # 2. Class-level static zoo path (no live connection required).
    #    The concrete binding class reads its catalogue from a local zoo.json
    #    (see ``LollmsLLMBinding.get_zoo``); calling it on the class with a
    #    ``None`` self works because the body only uses ``__file__``.
    try:
        binding_class = _resolve_binding_class(binding_type, binding_record.name)
        zoo = _extract_zoo_from_object(binding_class)
        if zoo:
            return zoo
    except Exception as e:
        trace_exception(e)

    # 3. Last resort: instantiate through the public factory. This usually
    #    fails for offline engines (the constructor connects), but a few
    #    bindings expose their zoo without a live connection.
    try:
        from lollms_client import create_binding as _create_binding
        inst = _create_binding(binding_type, binding_name=binding_record.name, binding_config={})
        zoo = _extract_zoo_from_object(inst)
        if zoo:
            return zoo
        # NEW: a live-but-uncatalogued engine (e.g. Ollama serving models).
        return _zoo_from_live_models(inst)
    except Exception:
        return []


def _resolve_binding_class(binding_type: str, binding_name: str):
    """Resolves a binding *class* for a modality without instantiating it.

    Each modality module exposes a ``create_binding`` factory plus a registry of
    binding names. ``list_bindings`` validates the name is known. Importing the
    concrete class avoids the server-connecting constructor that
    ``_get_binding_instance`` triggers.
    """
    # Concrete binding classes live in per-modality subpackages:
    #   lollms_client.llm_bindings.<name>
    #   lollms_client.tti_bindings.<name>
    #   ... etc.
    # The top-level modules (``lollms_llm_binding`` …) only expose factory
    # functions, NOT the concrete classes. We therefore look in the subpackage
    # first, then fall back to the top-level module (base class).
    modality_package_map = {
        "llm": ("llm_bindings", "lollms_llm_binding", "LLMBinding"),
        "tti": ("tti_bindings", "lollms_tti_binding", "TTIBinding"),
        "tts": ("tts_bindings", "lollms_tts_binding", "TTSBinding"),
        "stt": ("stt_bindings", "lollms_stt_binding", "STTBinding"),
        "ttv": ("ttv_bindings", "lollms_ttv_binding", "TTVBinding"),
        "ttm": ("ttm_bindings", "lollms_ttm_binding", "TTMBinding"),
    }
    entry = modality_package_map.get(binding_type)
    if not entry:
        return None
    subpkg, top_module, base_class_name = entry

    class_name_candidates = [
        "".join(part.capitalize() for part in binding_name.split("_")) + "Binding",
        binding_name + "_binding",
        binding_name,
    ]

    # 1. Try the concrete subpackage: lollms_client.<subpkg>.<name>
    try:
        submod = __import__(
            f"lollms_client.{subpkg}.{binding_name}",
            fromlist=class_name_candidates + [base_class_name],
        )
        for cand in class_name_candidates:
            cls = getattr(submod, cand, None)
            if isinstance(cls, type):
                return cls
        # Some packages re-export their class under __all__ or a "Binding" name.
        for attr_name in dir(submod):
            if attr_name.endswith("Binding") and not attr_name.startswith("_"):
                cls = getattr(submod, attr_name, None)
                if isinstance(cls, type):
                    return cls
    except Exception:
        pass

    # 2. Fall back to the top-level module (base class — may not carry a zoo).
    try:
        mod = __import__(f"lollms_client.{top_module}", fromlist=[base_class_name])
        for cand in class_name_candidates:
            cls = getattr(mod, cand, None)
            if isinstance(cls, type):
                return cls
        base_cls = getattr(mod, base_class_name, None)
        if isinstance(base_cls, type):
            return base_cls
    except Exception:
        pass
    return None

def _install_from_zoo_task(task: Task, binding_type: str, binding_data: Dict, index: int):
    task.log(f"Installing model index {index} from zoo for {binding_type.upper()} binding '{binding_data['alias']}'...")
    task.set_progress(10)
    try:
        effective_config = _get_effective_config(binding_data)
        service = _get_binding_instance(binding_type, binding_data['name'], effective_config, binding_data.get('alias'))
        if not service:
            raise Exception(f"{binding_type.upper()} engine could not be initialized.")

        if hasattr(service, 'install_model'):
            method = getattr(service, 'install_model')
            sig = inspect.signature(method)
            kwargs = {}
            if 'callback' in sig.parameters:
                def progress_callback(data: dict):
                    status = data.get('status', 'Downloading/Installing...')
                    task.log(status)
                    total = data.get('total', 100)
                    completed = data.get('completed', 0)
                    if total > 0:
                        task.set_progress((completed / total) * 100)
                kwargs['callback'] = progress_callback

            if 'index' in sig.parameters:
                method(index=index, **kwargs)
            else:
                method(index, **kwargs)
            task.log("Model installed successfully.")
            task.set_progress(100)
            return {"status": "success"}
        raise Exception(f"install_model not supported by {binding_data['name']}")
    except Exception as e:
        task.log(f"Zoo installation failed: {e}", "ERROR")
        trace_exception(e)
        raise e

def _generate_model_icon_task(task: Task, username: str, prompt: str):
    task.log("Starting model icon generation...")
    task.set_progress(10)
    try:
        lc = build_lollms_client_from_params(username=username, load_llm=False, load_tti=True)
        if not lc.tti:
            raise Exception("Text-to-Image service is not configured for this user.")

        task.log("Generating image using TTI engine...")
        img_data = lc.tti.generate_image(prompt, width=512, height=512)
        
        if isinstance(img_data, (list, tuple)):
            img_data = img_data[0]

        if isinstance(img_data, str):
            if img_data.startswith("data:"): img_data = img_data.split(",", 1)[1]
            img_data = base64.b64decode(img_data)

        task.set_progress(80)
        with Image.open(io.BytesIO(img_data)) as img:
            if img.mode not in ("RGB", "RGBA"): img = img.convert("RGBA")
            img.thumbnail((128, 128))
            buf = io.BytesIO()
            img.save(buf, format="PNG")
            icon_b64 = base64.b64encode(buf.getvalue()).decode("utf-8")

        task.log("Icon generated successfully.")
        task.set_progress(100)
        return {"icon_base64": f"data:image/png;base64,{icon_b64}"}
    except Exception as e:
        task.log(f"Icon generation failed: {e}", "ERROR")
        trace_exception(e)
        raise e

# --- Admin API Routes ---

# Per-binding model-list probe timeout (seconds). A slow or unreachable remote
# engine must not stall /universal-profiles (and therefore /api/config/*-models
# and the admin model pickers), so each probe is off-thread and hard-capped.
_MODEL_PROBE_TIMEOUT_S = 3.0


async def _probe_binding_model_list_safe(binding, mod: str):
    """
    Return the raw live model list for ``binding`` on modality ``mod``.

    Hardened against the event-loop/executor starvation described in the
    ``_PROBE_EXECUTOR`` comment above:

    * the synchronous ``list_binding_models`` helper runs on a **dedicated**
      executor (not the shared default pool FastAPI uses for sync dependencies),
    * the result is cached for ``_PROBE_CACHE_TTL_S``,
    * concurrent callers for the same binding share a single in-flight future.

    Any failure/timeout still degrades to an empty list (never raises).
    """
    if binding.name == "smart_router" or binding.alias == "smart_router":
        return []

    key = (mod, str(getattr(binding, "name", "")), str(getattr(binding, "alias", "")))
    now = time.monotonic()
    inflight = None
    with _probe_lock:
        cached = _probe_cache.get(key)
        if cached and cached[0] > now:
            return list(cached[1])
        inflight = _probe_inflight.get(key)
    # Never `await` while holding `_probe_lock`: the lock lives on the event-loop
    # thread and _run_probe's `finally` needs it — awaiting inside the lock
    # deadlocks the whole loop (server stops answering every request).
    if inflight is not None:
        return await inflight

    async def _run_probe() -> List[Any]:
        try:
            from lollms_client.lollms_llm_binding import list_binding_models as list_llm_binding_models

            config = binding.config or {}
            loop = asyncio.get_running_loop()

            if mod == "llm":
                fn = lambda: list_llm_binding_models(llm_binding_name=binding.name, llm_binding_config=config)
            elif mod == "tti":
                from lollms_client.lollms_tti_binding import list_binding_models as list_tti_binding_models
                fn = lambda: list_tti_binding_models(tti_binding_name=binding.name, tti_binding_config=config)
            elif mod == "tts":
                from lollms_client.lollms_tts_binding import list_binding_models as list_tts_binding_models
                fn = lambda: list_tts_binding_models(tts_binding_name=binding.name, tts_binding_config=config)
            elif mod == "stt":
                from lollms_client.lollms_stt_binding import list_binding_models as list_stt_binding_models
                fn = lambda: list_stt_binding_models(stt_binding_name=binding.name, stt_binding_config=config)
            else:
                return []

            raw = await asyncio.wait_for(
                loop.run_in_executor(_PROBE_EXECUTOR, fn),
                timeout=_MODEL_PROBE_TIMEOUT_S,
            )
            result = raw if isinstance(raw, list) else []
            with _probe_lock:
                _probe_cache[key] = (time.monotonic() + _PROBE_CACHE_TTL_S, list(result))
            return result
        except Exception:
            # Cache the empty result briefly too: a dead binding should not be
            # re-probed by every concurrent request / every page reload.
            with _probe_lock:
                _probe_cache[key] = (time.monotonic() + _PROBE_CACHE_TTL_S, [])
            return []
        finally:
            with _probe_lock:
                if _probe_inflight.get(key) is asyncio.current_task():
                    _probe_inflight.pop(key, None)

    probe_task = asyncio.ensure_future(_run_probe())
    existing = None
    with _probe_lock:
        # A concurrent caller may have registered one between our check and now.
        existing = _probe_inflight.get(key)
        if existing is None:
            _probe_inflight[key] = probe_task
    if existing is not None:
        probe_task.cancel()
        return await existing
    return await probe_task


@bindings_management_router.get("/universal-profiles", response_model=Dict[str, Any])
async def get_all_universal_profiles(
    modality: str = Query("llm", description="Modality type: 'llm', 'tti', 'tts', 'stt', 'ttv', 'ttm', 'rag'"),
    db: Session = Depends(get_db)
):
    """
    Returns all configured universal model profiles across all active bindings of the specified modality.
    Used by the Universal Profiles manager, Smart Router composition matrix, policy modals, and dashboard.
    """
    mod = (modality or "llm").lower()
    profiles = {}
    binding_cls = DBLLMBinding
    if mod == "tti":
        binding_cls = DBTTIBinding
    elif mod == "tts":
        binding_cls = DBTTSBinding
    elif mod == "stt":
        binding_cls = DBSTTBinding
    elif mod == "ttv":
        binding_cls = DBTTVBinding
    elif mod == "ttm":
        binding_cls = DBTTMBinding
    elif mod == "rag":
        binding_cls = DBRAGBinding

    active_bindings = db.query(binding_cls).filter(binding_cls.is_active == True).all()

    for binding in active_bindings:
        is_online = True
        raw_models = []
        try:
            # The lollms_client ``list_binding_models`` helpers are SYNCHRONOUS
            # and may perform network I/O (remote Ollama/LoLLMs servers, llama.cpp
            # servers...). Calling them directly on the event loop froze the whole
            # server whenever a binding was slow/unreachable (boot splash stuck,
            # /api/config/*-models timing out, admin model pickers empty). Probe
            # off-thread with a hard timeout instead.
            raw_list = await _probe_binding_model_list_safe(binding, mod)
            if isinstance(raw_list, list):
                for r in raw_list:
                    mid = r if isinstance(r, str) else (r.get("name") or r.get("id") or r.get("model_name"))
                    if mid: raw_models.append(str(mid))

            if not raw_models and binding.name != 'smart_router':
                # Avoid freezing the event loop if the underlying engine is building an environment
                if mod in ("ttm", "ttv") and binding.name in ("diffusers", "audiocraft", "musicgen"):
                    raw_models = []
                else:
                    try:
                        config = _get_effective_config(binding)
                        loop = asyncio.get_running_loop()
                        def _probe_models():
                            service = _get_binding_instance(mod, binding.name, config)
                            if service and hasattr(service, 'list_models'):
                                return service.list_models() or []
                            return []
                        raw_list = await asyncio.wait_for(loop.run_in_executor(_PROBE_EXECUTOR, _probe_models), timeout=3.0)
                        for r in raw_list:
                            mid = r if isinstance(r, str) else (r.get("name") or r.get("id") or r.get("model_name"))
                            if mid: raw_models.append(str(mid))
                    except Exception:
                        pass

            raw_models = _filter_models_by_modality(raw_models, mod)
        except Exception as e:
            is_online = False
            raw_models = []

        aliases = binding.model_aliases or {}
        if isinstance(aliases, str):
            try: aliases = json.loads(aliases)
            except Exception: aliases = {}
        if not isinstance(aliases, dict):
            aliases = {}

        for orig_name, alias_data in aliases.items():
            if not isinstance(alias_data, dict):
                alias_data = {"title": str(alias_data)}
            cfg = alias_data.get("alias", {}) if "alias" in alias_data else alias_data
            target_model = cfg.get("model_name") or orig_name

            # Health check: Verify binding active status, online reachability, and model presence
            if not binding.is_active or not is_online:
                is_available = False
            elif raw_models and target_model not in raw_models and binding.name != 'smart_router':
                is_available = False
            else:
                is_available = True

            prof_id = f"{binding.alias}/{orig_name}"
            profiles[prof_id] = {
                "id": prof_id,
                "binding_id": binding.id,
                "binding_alias": binding.alias,
                "binding_name": binding.name,
                "original_model_name": orig_name,
                "model_name": target_model,
                # Display labels: prefer the explicit human title, then the
                # profile key. NEVER fall back to the engine model file because
                # clients read these as the advertised model name.
                "title": cfg.get("title") or cfg.get("name") or orig_name,
                "name": cfg.get("title") or cfg.get("name") or orig_name,
                "description": cfg.get("description", ""),
                "icon": cfg.get("icon"),
                "vision_enabled": bool(cfg.get("vision_enabled", cfg.get("has_vision", False))),
                "has_vision": bool(cfg.get("vision_enabled", cfg.get("has_vision", False))),
                "forced_context_size": cfg.get("forced_context_size", cfg.get("ctx_size")),
                "ctx_size": cfg.get("forced_context_size", cfg.get("ctx_size")),
                "temperature": cfg.get("temperature"),
                "top_k": cfg.get("top_k"),
                "top_p": cfg.get("top_p"),
                "repeat_penalty": cfg.get("repeat_penalty"),
                "repeat_last_n": cfg.get("repeat_last_n"),
                "reasoning_activation": cfg.get("reasoning_activation", False),
                "reasoning_effort": cfg.get("reasoning_effort"),
                "reasoning_summary": cfg.get("reasoning_summary", False),
                "allow_parameters_override": cfg.get("allow_parameters_override", True),
                "routing_config": cfg.get("routing_config", {
                    "description": cfg.get("description") or cfg.get("title") or orig_name,
                    "complexity_tier": 2,
                    "cost_per_1k_tokens": 0.0,
                    "avg_latency_ms": 200,
                    "priority": 1
                }),
                "vlm_model_profile": cfg.get("vlm_model_profile"),
                "selected_model_profiles": cfg.get("selected_model_profiles", []),
                "routing_strategy": cfg.get("routing_strategy", "balanced"),
                "is_binding_default": (orig_name == binding.default_model_name),
                "is_online": is_online,
                "is_available": is_available
            }

        # Include default model as fallback profile ONLY if this binding has NO explicit profiles defined
        has_binding_profiles = any(p["binding_alias"] == binding.alias for p in profiles.values())
        if not has_binding_profiles and binding.default_model_name and f"{binding.alias}/{binding.default_model_name}" not in profiles:
            def_id = f"{binding.alias}/{binding.default_model_name}"
            def_available = is_online and (not raw_models or binding.default_model_name in raw_models)
            if def_available:
                profiles[def_id] = {
                    "id": def_id,
                    "binding_id": binding.id,
                    "binding_alias": binding.alias,
                    "binding_name": binding.name,
                    "original_model_name": binding.default_model_name,
                    "model_name": binding.default_model_name,
                    "title": binding.default_model_name,
                    "name": binding.default_model_name,
                    "description": f"Default model for {binding.alias}",
                    "icon": None,
                    "vision_enabled": False,
                    "has_vision": False,
                    "forced_context_size": None,
                    "ctx_size": None,
                    "routing_config": {
                        "description": f"Default engine model {binding.default_model_name}",
                        "complexity_tier": 2,
                        "cost_per_1k_tokens": 0.0,
                        "avg_latency_ms": 200,
                        "priority": 1
                    },
                    "is_binding_default": True,
                    "is_online": is_online,
                    "is_available": def_available
                }

    return {"profiles": profiles, "count": len(profiles)}

@bindings_management_router.post("/bindings/{binding_id}/auto-create-profiles", response_model=Dict[str, Any])
async def auto_create_profiles_for_binding(
    binding_id: int,
    modality: str = Query("llm", description="Modality type: 'llm', 'tti', 'tts', 'stt', 'ttv', 'ttm', 'rag'"),
    db: Session = Depends(get_db),
    current_admin: UserAuthDetails = Depends(get_current_admin_user)
):
    """
    Scans all models detected on the specified physical binding connection and automatically
    generates a Universal Model Profile for each model.
    """
    mod = (modality or "llm").lower()
    binding_cls = DBLLMBinding
    if mod == "tti": binding_cls = DBTTIBinding
    elif mod == "tts": binding_cls = DBTTSBinding
    elif mod == "stt": binding_cls = DBSTTBinding
    elif mod == "ttv": binding_cls = DBTTVBinding
    elif mod == "ttm": binding_cls = DBTTMBinding
    elif mod == "rag": binding_cls = DBRAGBinding

    binding = db.query(binding_cls).filter(binding_cls.id == binding_id).first()
    if not binding:
        raise HTTPException(status_code=404, detail=f"{mod.upper()} Binding connection not found.")

    models_list = _get_modality_models_list(binding, mod)
    raw_model_names = [m.original_model_name for m in models_list]

    if not raw_model_names:
        try:
            config = _get_effective_config(binding)
            service = _get_binding_instance(modality, binding.name, config)
            if service and hasattr(service, 'list_models'):
                raw = service.list_models() or []
                for item in raw:
                    mid = item if isinstance(item, str) else (item.get("name") or item.get("id") or item.get("model_name"))
                    if mid and mid not in raw_model_names:
                        raw_model_names.append(mid)
        except Exception as e:
            trace_exception(e)

    if not raw_model_names:
        raise HTTPException(
            status_code=400, 
            detail=f"No models found on '{binding.alias}'. Ensure the connection is active and the remote server is running."
        )

    aliases = binding.model_aliases or {}
    if isinstance(aliases, str):
        try: aliases = json.loads(aliases)
        except Exception: aliases = {}
    if not isinstance(aliases, dict):
        aliases = {}

    created_count = 0
    vision_keywords = {"vision", "vl", "llava", "omni", "pixtral", "qwen-vl", "minicpm-v", "4o"}

    for m_name in raw_model_names:
        already_aliased = False
        if m_name in aliases:
            already_aliased = True
        else:
            for k, val in aliases.items():
                v_dict = val.get("alias", val) if isinstance(val, dict) else {}
                if v_dict.get("model_name") == m_name:
                    already_aliased = True
                    break

        if already_aliased:
            continue

        clean_title = m_name.replace(":", " ").replace("-", " ").replace("_", " ").title()
        has_vision = any(vk in m_name.lower() for vk in vision_keywords)

        alias_dict = {
            "binding_profile_name": binding.alias,
            "model_name": m_name,
            "title": clean_title,
            "name": clean_title,
            "description": f"Profile for {m_name} on {binding.alias}",
            "vision_enabled": has_vision,
            "has_vision": has_vision,
            "forced_context_size": None,
            "ctx_size": None,
            "temperature": 0.7,
            "allow_parameters_override": True,
            "routing_config": {
                "description": clean_title,
                "complexity_tier": 2,
                "cost_per_1k_tokens": 0.0,
                "avg_latency_ms": 200,
                "priority": 1
            }
        }
        aliases[m_name] = alias_dict
        created_count += 1

    if created_count > 0:
        binding.model_aliases = aliases
        flag_modified(binding, "model_aliases")
        db.commit()
        db.refresh(binding)
        invalidate_model_cache(db)
        manager.broadcast_sync({"type": "bindings_updated"})

    return {
        "message": f"Successfully created {created_count} universal profile(s) for '{binding.alias}'.",
        "created_count": created_count,
        "total_profiles": len(aliases)
    }

@bindings_management_router.post("/bindings/migrate-and-heal", response_model=Dict[str, Any])
async def trigger_migration_and_healing(
    db: Session = Depends(get_db),
    current_admin: UserAuthDetails = Depends(get_current_admin_user)
):
    """
    On-demand administrative trigger to upgrade all legacy aliases and heal orphaned user model selections.
    """
    from backend.db.migration import _migrate_model_aliases_to_universal_profiles
    try:
        connection = db.connection()
        _migrate_model_aliases_to_universal_profiles(connection)
        invalidate_model_cache(db)
        manager.broadcast_sync({"type": "bindings_updated"})
        return {"message": "Universal model profile migration and user healing completed successfully."}
    except Exception as e:
        trace_exception(e)
        raise HTTPException(status_code=500, detail=f"Migration failed: {e}")

@bindings_management_router.get("/bindings/available_types", response_model=List[Dict])
async def get_available_binding_types():
    try:
        names = list_bindings("llm")
        desc_list = []
        for name in names:
            try:
                raw = get_binding_desc(name, "llm")
                desc_list.append(_normalize_binding_desc(name, raw, "llm"))
            except Exception:
                desc_list.append(_normalize_binding_desc(name, None, "llm"))
        return desc_list
    except Exception as e:
        trace_exception(e)
        raise HTTPException(status_code=500, detail=f"Failed to get available binding types: {e}")

@bindings_management_router.get("/bindings", response_model=List[LLMBindingPublicAdmin])
async def get_all_bindings(db: Session = Depends(get_db)):
    return db.query(DBLLMBinding).all()

@bindings_management_router.post("/bindings", response_model=LLMBindingPublicAdmin, status_code=201)
async def create_binding(binding_data: LLMBindingCreate, db: Session = Depends(get_db)):
    if db.query(DBLLMBinding).filter(DBLLMBinding.alias == binding_data.alias).first():
        raise HTTPException(status_code=400, detail="A binding with this alias already exists.")

    if binding_data.config:
        binding_data.config = _process_binding_config(binding_data.name, binding_data.config, "llm")

    new_binding = DBLLMBinding(**binding_data.model_dump())
    try:
        db.add(new_binding)
        db.commit()
        db.refresh(new_binding)
        invalidate_model_cache(db)
        manager.broadcast_sync({"type": "bindings_updated"})
        return new_binding
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=400, detail="A binding with this alias already exists.")
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Database error: {e}")

@bindings_management_router.put("/bindings/{binding_id}", response_model=LLMBindingPublicAdmin)
async def update_binding(binding_id: int, update_data: LLMBindingUpdate, db: Session = Depends(get_db)):
    binding_to_update = db.query(DBLLMBinding).filter(DBLLMBinding.id == binding_id).first()
    if not binding_to_update:
        raise HTTPException(status_code=404, detail="Binding not found.")

    if update_data.alias and update_data.alias != binding_to_update.alias:
        if db.query(DBLLMBinding).filter(DBLLMBinding.alias == update_data.alias).first():
            raise HTTPException(status_code=400, detail="A binding with the new alias already exists.")

    update_dict = update_data.model_dump(exclude_unset=True)

    if 'config' in update_dict and update_dict['config'] is not None:
        binding_name = update_dict.get('name', binding_to_update.name)
        update_dict['config'] = _process_binding_config(binding_name, update_dict['config'], "llm")

    for key, value in update_dict.items():
        setattr(binding_to_update, key, value)

    try:
        db.commit()
        db.refresh(binding_to_update)
        invalidate_model_cache(db)
        # Config (server args, default ctx, etc.) changed on the binding record:
        # purge per-user clients so they reconnect with the new settings.
        _purge_user_client_caches(db)
        manager.broadcast_sync({"type": "bindings_updated"})
        return binding_to_update
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Database error: {e}")

@bindings_management_router.delete("/bindings/{binding_id}", response_model=Dict[str, str])
async def delete_binding(binding_id: int, db: Session = Depends(get_db)):
    binding_to_delete = db.query(DBLLMBinding).filter(DBLLMBinding.id == binding_id).first()
    if not binding_to_delete:
        raise HTTPException(status_code=404, detail="Binding not found.")

    try:
        db.delete(binding_to_delete)
        db.commit()
        invalidate_model_cache(db)
        manager.broadcast_sync({"type": "bindings_updated"})
        return {"message": "Binding deleted successfully."}
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Database error: {e}")

@bindings_management_router.post("/bindings/{binding_id}/execute_command", response_model=TaskInfo, status_code=202)
async def execute_llm_binding_command(
    binding_id: int,
    payload: BindingCommandRequest,
    current_admin: UserAuthDetails = Depends(get_current_admin_user),
    db: Session = Depends(get_db)
):
    binding = db.query(DBLLMBinding).filter(DBLLMBinding.id == binding_id).first()
    if not binding:
        raise HTTPException(status_code=404, detail="Binding not found.")

    binding_data = {
        "id": binding.id,
        "name": binding.name,
        "alias": binding.alias,
        "config": binding.config,
        "default_model_name": binding.default_model_name,
        "model_aliases": binding.model_aliases
    }
    task = task_manager.submit_task(
        name=f"Execute {payload.command_name} on {binding.alias}",
        target=_execute_binding_command_task,
        args=("llm", binding_data, payload.command_name, payload.parameters, current_admin.username, payload.profile_alias, payload.profile),
        description=f"Executing {payload.command_name} on LLM binding {binding.alias}",
        owner_username=current_admin.username
    )
    return task

@bindings_management_router.post("/bindings/{binding_id}/resolve_command_param", response_model=Dict[str, Any])
async def resolve_llm_command_param(
    binding_id: int,
    payload: Dict[str, Any],
    current_admin: UserAuthDetails = Depends(get_current_admin_user),
    db: Session = Depends(get_db)
):
    """Resolve a command parameter's dynamic ``options_from`` / ``default_from``.

    Profile-aware hooks (e.g. a TTS profile's voice catalogue) receive the full
    profile dict assembled from ``profile_alias`` (or the binding default).
    Body: ``{command_name, parameter, profile_alias?}``. Returns
    ``{options: [...], default: <value>}``.
    """
    binding = db.query(DBLLMBinding).filter(DBLLMBinding.id == binding_id).first()
    if not binding:
        raise HTTPException(status_code=404, detail="Binding not found.")
    binding_data = {
        "id": binding.id, "name": binding.name, "alias": binding.alias,
        "config": binding.config, "default_model_name": binding.default_model_name,
        "model_aliases": binding.model_aliases,
    }
    return _resolve_command_parameter_safe(binding_data, "llm", payload)


@bindings_management_router.get("/bindings/{binding_id}/zoo", response_model=List[Dict[str, Any]])
async def get_llm_binding_zoo(binding_id: int, db: Session = Depends(get_db)):
    binding = db.query(DBLLMBinding).filter(DBLLMBinding.id == binding_id).first()
    if not binding:
        raise HTTPException(status_code=404, detail="Binding not found.")
    return _get_binding_zoo(binding, "llm")

@bindings_management_router.post("/bindings/{binding_id}/zoo/install", response_model=TaskInfo, status_code=202)
async def install_llm_binding_zoo(
    binding_id: int,
    payload: ZooInstallRequest,
    current_admin: UserAuthDetails = Depends(get_current_admin_user),
    db: Session = Depends(get_db)
):
    binding = db.query(DBLLMBinding).filter(DBLLMBinding.id == binding_id).first()
    if not binding:
        raise HTTPException(status_code=404, detail="Binding not found.")

    binding_data = {
        "id": binding.id,
        "name": binding.name,
        "alias": binding.alias,
        "config": binding.config,
        "default_model_name": binding.default_model_name,
        "model_aliases": binding.model_aliases
    }
    task = task_manager.submit_task(
        name=f"Install model from zoo on {binding.alias}",
        target=_install_from_zoo_task,
        args=("llm", binding_data, payload.index),
        description=f"Installing zoo model index {payload.index} for LLM binding {binding.alias}",
        owner_username=current_admin.username
    )
    return task

@bindings_management_router.get("/available-models", response_model=List[ModelInfo])
async def get_available_models(
    force_refresh: bool = Query(False, description="Force refresh of the model cache"),
    current_admin: UserAuthDetails = Depends(get_current_admin_user),
    db: Session = Depends(get_db)
):
    if not force_refresh:
        cached_models = get_system_cache(db, "cache_available_models")
        if cached_models:
            return cached_models

    all_models = []
    active_bindings = db.query(DBLLMBinding).filter(DBLLMBinding.is_active == True).all()

    for binding in active_bindings:
        try:
            raw_models = []
            if binding.name != 'smart_router' and binding.alias != 'smart_router':
                config = _get_effective_config(binding)
                service = _get_binding_instance("llm", binding.name, config)
                raw_models = service.list_models() if (service and hasattr(service, 'list_models')) else []

            aliases = binding.model_aliases or {}
            if isinstance(aliases, str):
                try: aliases = json.loads(aliases)
                except Exception: aliases = {}
            if not isinstance(aliases, dict):
                aliases = {}

            if (binding.name == 'smart_router' or binding.alias == 'smart_router') and not aliases:
                aliases = {"auto": {"title": "Auto Smart Router", "description": "Dynamic multi-model smart router", "routing_strategy": "balanced"}}

            if isinstance(raw_models, list):
                for item in raw_models:
                    model_id = item if isinstance(item, str) else (item.get("name") or item.get("id") or item.get("model_name"))
                    if model_id:
                        alias_data = aliases.get(model_id, {})
                        alias_dict = alias_data.get('alias', alias_data) if isinstance(alias_data, dict) else {"title": str(alias_data)}
                        display_name = alias_dict.get('title') or alias_dict.get('name') or model_id
                        all_models.append({"id": f"{binding.alias}/{model_id}", "name": f"{binding.alias}/{display_name}", "alias": alias_dict if alias_dict else None})

            for orig_name, alias_data in aliases.items():
                alias_dict = alias_data.get('alias', alias_data) if isinstance(alias_data, dict) else {"title": str(alias_data)}
                full_id = f"{binding.alias}/{orig_name}"
                if not any(m["id"] == full_id for m in all_models):
                    display_name = alias_dict.get('title') or alias_dict.get('name') or orig_name
                    all_models.append({"id": full_id, "name": f"{binding.alias}/{display_name}", "alias": alias_dict})
        except Exception:
            continue

    unique_models = {m["id"]: m for m in all_models}
    sorted_models = sorted(list(unique_models.values()), key=lambda x: x['name'])
    set_system_cache(db, "cache_available_models", sorted_models)
    return sorted_models

@bindings_management_router.get("/bindings/{binding_id}/models", response_model=List[BindingModel])
async def get_binding_models(binding_id: int, current_admin: UserAuthDetails = Depends(get_current_admin_user), db: Session = Depends(get_db)):
    binding = db.query(DBLLMBinding).filter(DBLLMBinding.id == binding_id).first()
    if not binding:
        raise HTTPException(status_code=404, detail="Binding not found.")

    return _get_modality_models_list(binding, "llm")


# Model-selection-only fields that must never appear in the per-model
# configuration form. ``model_name`` is rendered by the dedicated Model picker;
# surfacing it (or its companions) here leaks selection-tier fields into the
# per-model config UI.
_PROFILE_SCHEMA_EXCLUDED_FIELDS = frozenset({"model_name"})


def _normalize_model_profile_fields(desc: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Normalizes a binding's ``description.yaml`` parameter groups into a stable
    UI contract for the dynamic per-model configuration form.

    ``model_profiles_input_parameters`` was deprecated in ``lollms_client``; the
    per-model launch knobs now live in ``model_input_parameters`` (the same tier
    that also carries the ``model_name`` selection field). We therefore emit
    ``model_input_parameters`` and filter out selection-only fields
    (``model_name``) so they do not leak into the per-model config UI. Each field
    is presented as::

        { name, label, type, default, description, options, mandatory, group }

    ``type`` is one of: text, number, integer, float, boolean, select, list.
    """
    merged: List[Dict[str, Any]] = []
    seen: set = set()

    def _emit(group: List[Dict[str, Any]], group_name: str):
        for spec in group or []:
            if not isinstance(spec, dict):
                continue
            name = spec.get("name")
            if not name or name in seen:
                continue
            # Skip selection-only fields (e.g. ``model_name``) — they belong to the
            # Model picker, not the per-model configuration form.
            if name in _PROFILE_SCHEMA_EXCLUDED_FIELDS:
                continue
            seen.add(name)
            raw_type = (spec.get("type") or "str").lower()
            options = spec.get("options") or spec.get("values") or []
            # Map the YAML declared type onto a concrete form control.
            if options:
                ui_type = "select"
            elif raw_type in ("int", "integer"):
                ui_type = "integer"
            elif raw_type in ("float", "double"):
                ui_type = "float"
            elif raw_type in ("bool", "boolean"):
                ui_type = "boolean"
            elif raw_type in ("list", "array", "tuple", "multiselect"):
                ui_type = "list"
            elif raw_type in ("text", "textarea", "multiline"):
                ui_type = "text"
            else:
                ui_type = "text"
            merged.append({
                "name": name,
                "label": spec.get("title") or spec.get("label") or name.replace("_", " ").title(),
                "type": ui_type,
                "raw_type": raw_type,
                "default": spec.get("default"),
                "description": spec.get("description") or spec.get("help") or "",
                "options": options,
                "mandatory": bool(spec.get("mandatory", False)),
                "group": group_name,
            })

    # ``model_input_parameters`` is the canonical per-model tier, but
    # lollms_client's configuration engine still merges the deprecated
    # ``model_profiles_input_parameters`` block and deduplicates by name so
    # third-party bindings that split their knobs are honoured. Mirror that:
    # emit the canonical tier first, then any legacy-only parameters.
    _emit(desc.get("model_input_parameters"), "profile")
    _emit(desc.get("model_profiles_input_parameters"), "profile")
    return merged



@bindings_management_router.get("/bindings/{binding_id}/model-profile-schema", response_model=Dict[str, Any])
async def get_binding_model_profile_schema(
    binding_id: int,
    modality: str = Query("llm", description="Modality type"),
    current_admin: UserAuthDetails = Depends(get_current_admin_user),
    db: Session = Depends(get_db),
):
    """Returns the dynamic per-model configuration schema for a binding instance.

    Reads the binding's ``description.yaml`` (via ``get_binding_desc``) and exposes
    the per-model launch knobs from ``model_input_parameters`` (``model_profiles_input_parameters``
    is deprecated upstream) so the admin profile builder can render
    ``int/float/bool/str/select/list`` fields for ANY binding without hard-coding names.
    Selection-only fields (``model_name``) are filtered out.
    """
    mod = (modality or "llm").lower()
    binding_cls = DBLLMBinding
    if mod == "tti":
        binding_cls = DBTTIBinding
    elif mod == "tts":
        binding_cls = DBTTSBinding
    elif mod == "stt":
        binding_cls = DBSTTBinding
    elif mod == "ttv":
        binding_cls = DBTTVBinding
    elif mod == "ttm":
        binding_cls = DBTTMBinding
    elif mod == "rag":
        binding_cls = DBRAGBinding
    elif mod == "secrets":
        binding_cls = DBSecretsBinding

    binding = db.query(binding_cls).filter(binding_cls.id == binding_id).first()
    if not binding:
        raise HTTPException(status_code=404, detail="Binding not found.")

    try:
        if mod == "secrets":
            # Secret providers are discovered through the dedicated manager and
            # are not known to the generic ``get_binding_desc`` family lookup.
            raw_desc = _secrets_binding_descriptions().get(binding.name)
            desc = raw_desc or _normalize_binding_desc(binding.name, {}, mod)
        else:
            raw_desc = get_binding_desc(binding.name, mod)
            desc = _normalize_binding_desc(binding.name, raw_desc, mod)
    except Exception as e:
        trace_exception(e)
        desc = {}

    fields = _normalize_model_profile_fields(desc) if desc else []
    # Declared binding/profile commands (normalized by ``binding_command_schema``)
    # travel with the profile schema so the admin profile editor can offer the
    # binding's own actions (e.g. ``pull_model``) without hard-coding anything.
    commands = desc.get("commands", []) if isinstance(desc, dict) else []
    profile_commands = desc.get("profile_commands", []) if isinstance(desc, dict) else []
    return {
        "binding_id": binding.id,
        "binding_name": binding.name,
        "binding_alias": binding.alias,
        "modality": mod,
        "fields": fields,
        "count": len(fields),
        "commands": commands,
        "profile_commands": profile_commands,
    }

@bindings_management_router.put("/bindings/{binding_id}/alias", response_model=LLMBindingPublicAdmin)
async def update_model_alias(binding_id: int, payload: ModelAliasUpdate, db: Session = Depends(get_db)):
    """
    Create/update a model profile (alias) on a LLM binding.

    The profile can be *re-pointed* to any model of any binding: sending
    `target_binding_id` (and usually `target_model_name`) moves the profile
    out of this binding into `target_binding_id`'s `model_aliases` map while
    keeping its identity (title, description, icon, ...). This is how the
    admin UI implements "change the source model of a profile".
    """
    binding = db.query(DBLLMBinding).filter(DBLLMBinding.id == binding_id).first()
    if not binding:
        raise HTTPException(status_code=404, detail="Binding not found.")

    # --- Cross-binding re-pointing -------------------------------------------
    # A profile may be moved to another binding while keeping its identity
    # (key, title, description, icon, ...). This is the admin-visible
    # "change the source model of a profile" operation.
    target_binding = None
    if payload.target_binding_id and payload.target_binding_id != binding_id:
        target_binding = db.query(DBLLMBinding).filter(DBLLMBinding.id == payload.target_binding_id).first()
        if not target_binding:
            raise HTTPException(status_code=404, detail="Target binding not found.")

        def _aliases_of(b):
            if b.model_aliases is None:
                return {}
            if isinstance(b.model_aliases, str):
                try:
                    parsed = json.loads(b.model_aliases)
                    return parsed if isinstance(parsed, dict) else {}
                except Exception:
                    return {}
            return dict(b.model_aliases)

        source_aliases = _aliases_of(binding)
        dest_aliases = _aliases_of(target_binding)

        # Preserve the existing profile config as the base, then apply the
        # submitted changes on top so a pure re-point keeps title/description.
        existing = source_aliases.get(payload.original_model_name) or {}
        merged = dict(existing) if isinstance(existing, dict) else {}
        if payload.new_model_name:
            merged.update({k: v for k, v in payload.alias.model_dump().items() if v is not None})
        else:
            merged.update(payload.alias.model_dump())
        merged["binding_profile_name"] = target_binding.alias
        merged["binding_alias"] = target_binding.alias
        if payload.target_model_name:
            merged["model_name"] = payload.target_model_name

        profile_key = payload.new_model_name or payload.original_model_name
        if profile_key in dest_aliases:
            raise HTTPException(
                status_code=409,
                detail=f"A profile named '{profile_key}' already exists on binding '{target_binding.alias}'.",
            )
        # Keep the single-identity invariant: the profile key is also its display
        # title/name mirror.
        merged["title"] = merged.get("title") or profile_key
        merged["name"] = merged.get("name") or profile_key
        dest_aliases[profile_key] = merged
        # Remove the old key from the source binding. If the model name is
        # unchanged the key is identical on the target only, so the source copy
        # always has to go (it would otherwise keep advertising the old model).
        source_aliases.pop(payload.original_model_name, None)

        binding.model_aliases = source_aliases
        target_binding.model_aliases = dest_aliases
        flag_modified(binding, "model_aliases")
        flag_modified(target_binding, "model_aliases")

        db.commit()
        db.refresh(binding)
        db.refresh(target_binding)
        invalidate_model_cache(db)
        _purge_user_client_caches(db)
        manager.broadcast_sync({"type": "bindings_updated"})
        return target_binding

    if binding.model_aliases is None:
        binding.model_aliases = {}
    elif isinstance(binding.model_aliases, str):
        try:
            binding.model_aliases = json.loads(binding.model_aliases)
        except Exception:
            binding.model_aliases = {}

    alias_dict = payload.alias.model_dump()
    alias_dict["binding_profile_name"] = binding.alias

    # ``target_key`` is the profile's IDENTITY (the dict key / display name),
    # which the admin may rename independently of the engine model. The embedded
    # ``model_name`` is the actual engine model to load and is preserved from the
    # submitted alias. Only fall back to the key when the alias carries no model,
    # so downstream consumers never see an empty target.
    target_key = payload.new_model_name or payload.original_model_name
    if not alias_dict.get("model_name"):
        alias_dict["model_name"] = alias_dict.get("original_model_name") or target_key
    # One profile identity: the dict key (target_key). The title is a display
    # mirror of that name, so default it when an API caller leaves it blank —
    # the UI never shows a second competing name.
    if not alias_dict.get("title"):
        alias_dict["title"] = target_key
    if not alias_dict.get("name"):
        alias_dict["name"] = target_key

    # Write the new entry FIRST, then prune the old key only on a genuine rename
    # to a *different* identity. Writing before deleting guarantees the new
    # entry always exists even when keys collide or the old key is absent.
    binding.model_aliases[target_key] = alias_dict
    if (
        payload.new_model_name
        and payload.new_model_name != payload.original_model_name
        and payload.original_model_name != target_key
        and payload.original_model_name in binding.model_aliases
    ):
        del binding.model_aliases[payload.original_model_name]
    flag_modified(binding, "model_aliases")

    db.commit()
    db.refresh(binding)
    invalidate_model_cache(db)
    # Context size (and other launch-time knobs) live on the alias. A cached
    # per-user client would keep talking to a server started with the OLD
    # context window, so purge the per-user client caches to force a rebuild.
    _purge_user_client_caches(db)
    manager.broadcast_sync({"type": "bindings_updated"})
    return binding

@bindings_management_router.delete("/bindings/{binding_id}/alias", response_model=LLMBindingPublicAdmin)
async def delete_model_alias(binding_id: int, payload: ModelAliasDelete, db: Session = Depends(get_db)):
    binding = db.query(DBLLMBinding).filter(DBLLMBinding.id == binding_id).first()
    if not binding:
        raise HTTPException(status_code=404, detail="Binding not found.")

    if binding.model_aliases and payload.original_model_name in binding.model_aliases:
        del binding.model_aliases[payload.original_model_name]
        flag_modified(binding, "model_aliases")

    db.commit()
    db.refresh(binding)
    invalidate_model_cache(db)
    _purge_user_client_caches(db)
    manager.broadcast_sync({"type": "bindings_updated"})
    return binding

@bindings_management_router.post("/bindings/{binding_id}/context-size", response_model=Dict[str, Optional[int]])
async def get_model_context_size(binding_id: int, payload: ModelNamePayload, current_admin: UserAuthDetails = Depends(get_current_admin_user), db: Session = Depends(get_db)):
    binding = db.query(DBLLMBinding).filter(DBLLMBinding.id == binding_id).first()
    if not binding:
        raise HTTPException(status_code=404, detail="Binding not found.")

    try:
        config = _get_effective_config(binding)
        safe_config = config.copy() if config else {}
        safe_config['model_name'] = payload.model_name
        service = _get_binding_instance("llm", binding.name, safe_config)
        ctx_size = None
        if service:
            if hasattr(service, 'get_ctx_size') and callable(service.get_ctx_size):
                ctx_size = service.get_ctx_size()
            elif hasattr(service, 'ctx_size'):
                ctx_size = service.ctx_size
            elif hasattr(service, 'config') and isinstance(service.config, dict):
                ctx_size = service.config.get('ctx_size')
        return {"ctx_size": ctx_size}
    except Exception as e:
        trace_exception(e)
        raise HTTPException(status_code=500, detail=f"Could not probe context size: {e}")

@bindings_management_router.post("/force-profiles", response_model=Dict[str, str])
async def force_model_profiles_action(
    payload: ForceProfilesPayload,
    db: Session = Depends(get_db),
    current_admin: UserAuthDetails = Depends(get_current_admin_user)
):
    target_model = payload.lollms_model_name
    msg_parts = []

    try:
        if target_model:
            if payload.mode == "force_always":
                await admin_update_setting(db, "force_model_mode", "force_always", "string")
                await admin_update_setting(db, "force_model_name", target_model, "string")
                if payload.context_size:
                    await admin_update_setting(db, "force_context_size", payload.context_size, "integer")
                msg_parts.append(f"God Mode LLM: '{target_model}'")

            elif payload.mode == "force_once":
                users = db.query(DBUser).all()
                for u in users:
                    u.lollms_model_name = target_model
                    if payload.context_size:
                        u.llm_ctx_size = payload.context_size
                db.commit()
                msg_parts.append(f"Batch updated {len(users)} users to '{target_model}'")

            elif payload.mode == "set_default":
                await admin_update_setting(db, "default_lollms_model_name", target_model, "string")
                if payload.context_size:
                    await admin_update_setting(db, "default_llm_ctx_size", payload.context_size, "integer")
                msg_parts.append(f"Default LLM: '{target_model}'")

            elif payload.mode == "set_beginner":
                await admin_update_setting(db, "default_lollms_model_name_beginner", target_model, "string")
                beginners = db.query(DBUser).filter(DBUser.user_ui_level == 0).all()
                for u in beginners:
                    u.lollms_model_name = target_model
                db.commit()
                msg_parts.append(f"Beginner default LLM: '{target_model}'")

        if payload.rag_vectorizer_name:
            if payload.mode == "force_always":
                await admin_update_setting(db, "force_rag_settings_mode", "force_always", "string")
                await admin_update_setting(db, "force_rag_vectorizer", payload.rag_vectorizer_name, "string")
                msg_parts.append(f"God Mode RAG: '{payload.rag_vectorizer_name}'")
            elif payload.mode == "force_once":
                users = db.query(DBUser).all()
                for u in users:
                    u.safe_store_vectorizer = payload.rag_vectorizer_name
                db.commit()
                msg_parts.append(f"Batch updated {len(users)} users vectorizer to '{payload.rag_vectorizer_name}'")
            else:
                await admin_update_setting(db, "default_safe_store_vectorizer", payload.rag_vectorizer_name, "string")
                msg_parts.append(f"Default RAG vectorizer: '{payload.rag_vectorizer_name}'")

        if payload.tti_binding_model_name:
            await admin_update_setting(db, "default_tti_binding_model", payload.tti_binding_model_name, "string")
            msg_parts.append(f"Default TTI: '{payload.tti_binding_model_name}'")
        if payload.tts_binding_model_name:
            await admin_update_setting(db, "default_tts_binding_model", payload.tts_binding_model_name, "string")
            msg_parts.append(f"Default TTS: '{payload.tts_binding_model_name}'")
        if payload.stt_binding_model_name:
            await admin_update_setting(db, "default_stt_binding_model", payload.stt_binding_model_name, "string")
            msg_parts.append(f"Default STT: '{payload.stt_binding_model_name}'")
        if payload.ttv_binding_model_name:
            await admin_update_setting(db, "default_ttv_binding_model", payload.ttv_binding_model_name, "string")
            msg_parts.append(f"Default TTV: '{payload.ttv_binding_model_name}'")
        if payload.ttm_binding_model_name:
            await admin_update_setting(db, "default_ttm_binding_model", payload.ttm_binding_model_name, "string")
            msg_parts.append(f"Default TTM: '{payload.ttm_binding_model_name}'")

        user_sessions.clear()
        from backend.settings import settings
        settings.refresh(db)
        manager.broadcast_sync({"type": "settings_updated"})
        return {"message": "Policy Applied: " + (", ".join(msg_parts) if msg_parts else "Settings updated.")}

    except HTTPException:
        raise
    except Exception as e:
        db.rollback()
        trace_exception(e)
        raise HTTPException(status_code=500, detail=f"Failed to apply profile setting: {e}")

async def admin_update_setting(db: Session, key: str, value: Any, val_type: str):
    rec = db.query(GlobalConfig).filter(GlobalConfig.key == key).first()
    json_val = json.dumps({"value": value, "type": val_type})
    if rec:
        rec.value = json_val
    else:
        rec = GlobalConfig(key=key, value=json_val, category="Models", description="Model configuration")
        db.add(rec)
    db.commit()

@bindings_management_router.post("/force-settings-once", response_model=Dict[str, str])
async def force_settings_once(payload: ForceSettingsPayload, db: Session = Depends(get_db)):
    return await force_model_profiles_action(
        ForceProfilesPayload(mode="force_once", lollms_model_name=payload.model_name, context_size=payload.context_size),
        db=db,
        current_admin=None
    )

@bindings_management_router.post("/force-settings-beginners", response_model=Dict[str, str])
async def force_settings_beginners(payload: ForceSettingsPayload, db: Session = Depends(get_db)):
    return await force_model_profiles_action(
        ForceProfilesPayload(mode="set_beginner", lollms_model_name=payload.model_name, context_size=payload.context_size),
        db=db,
        current_admin=None
    )

@bindings_management_router.post("/bindings/generate_icon", response_model=TaskInfo, status_code=202)
async def generate_model_icon(
    payload: GenerateIconRequest,
    current_user: UserAuthDetails = Depends(get_current_admin_user),
):
    task = task_manager.submit_task(
        name="Generate Model Icon",
        target=_generate_model_icon_task,
        args=(current_user.username, payload.prompt),
        description="Generating icon from prompt for model alias.",
        owner_username=current_user.username
    )
    return task

# --- Modality Specific Model Listing & Alias Management ---

def _get_modality_models(
    db: Session,
    binding_model_cls: Any,
    modality_type: str,
    username: str,
    display_mode_setting: str
) -> List[ModelInfo]:
    mode_setting = settings.get(display_mode_setting, "mixed")
    active_bindings = db.query(binding_model_cls).filter(binding_model_cls.is_active == True).all()
    models_list = []

    for binding in active_bindings:
        try:
            config = _get_effective_config(binding)
            service = _get_binding_instance(modality_type, binding.name, config)
            raw_models = service.list_models() if (service and hasattr(service, 'list_models')) else []

            aliases = binding.model_aliases or {}
            if isinstance(aliases, str):
                try: aliases = json.loads(aliases)
                except Exception: aliases = {}
            if not isinstance(aliases, dict):
                aliases = {}

            # Populate models list according to display mode
            for raw_model in (raw_models or []):
                model_name = raw_model if isinstance(raw_model, str) else (raw_model.get("name") or raw_model.get("id") or raw_model.get("model_name"))
                if not model_name: continue

                alias_dict = _format_model_alias_dict(aliases.get(model_name))
                model_id = f"{binding.alias}/{model_name}"

                if mode_setting == 'aliased':
                    if alias_dict and (alias_dict.get('title') or alias_dict.get('name')):
                        models_list.append(ModelInfo(id=model_id, name=alias_dict.get('title') or alias_dict.get('name'), alias=alias_dict))
                elif mode_setting == 'original':
                    models_list.append(ModelInfo(id=model_id, name=model_name, alias=None))
                else: # mixed
                    display_name = alias_dict.get('title') or alias_dict.get('name') or model_name
                    models_list.append(ModelInfo(id=model_id, name=display_name, alias=alias_dict if alias_dict else None))

            # Ensure aliased entries are always present even if raw engine list fails
            for orig_name, alias_data in aliases.items():
                alias_dict = _format_model_alias_dict(alias_data)
                model_id = f"{binding.alias}/{orig_name}"
                if not any(m.id == model_id for m in models_list):
                    display_name = alias_dict.get('title') or alias_dict.get('name') or orig_name
                    models_list.append(ModelInfo(id=model_id, name=display_name, alias=alias_dict))

        except Exception as e:
            trace_exception(e)
            continue

    seen_ids = set()
    deduped_models = []
    for m in models_list:
        if m.id not in seen_ids:
            seen_ids.add(m.id)
            deduped_models.append(m)

    return sorted(deduped_models, key=lambda x: x.name)

def _get_modality_models_list(binding_record, binding_type: str) -> List[BindingModel]:
    try:
        raw_models_extracted = []
        if binding_record.name != 'smart_router' and binding_record.alias != 'smart_router':
            config = _get_effective_config(binding_record)
            service = _get_binding_instance(binding_type, binding_record.name, config)
            raw_models = service.list_models() if hasattr(service, 'list_models') else []
            if isinstance(raw_models, list):
                for item in raw_models:
                    m_id = item if isinstance(item, str) else (item.get("name") or item.get("id") or item.get("model_name"))
                    if m_id:
                        raw_models_extracted.append(str(m_id))

        filtered_models = _filter_models_by_modality(raw_models_extracted, binding_type)

        model_aliases = binding_record.model_aliases or {}
        if isinstance(model_aliases, str):
            try:
                model_aliases = json.loads(model_aliases)
            except Exception:
                model_aliases = {}
        if not isinstance(model_aliases, dict):
            model_aliases = {}

        if (binding_record.name == 'smart_router' or binding_record.alias == 'smart_router') and not model_aliases:
            model_aliases = {"auto": {"title": "Auto Smart Router", "description": "Dynamic multi-model smart router", "routing_strategy": "balanced"}}

        if binding_record.name == 'smart_router' or binding_record.alias == 'smart_router':
            models_list = list(model_aliases.keys())
        elif filtered_models:
            # Physical models must come strictly from the engine, not from old phantom aliases
            models_list = list(filtered_models)
        else:
            # Fallback if engine could not be probed
            models_list = []

        result = []
        for model_name in sorted(models_list):
            alias_data = model_aliases.get(model_name)
            if not alias_data:
                # Check if any profile uses this model as target
                for k, v in model_aliases.items():
                    v_dict = v.get("alias", v) if isinstance(v, dict) else {}
                    if v_dict.get("model_name") == model_name:
                        alias_data = v
                        break
            result.append(BindingModel(original_model_name=model_name, alias=alias_data))

        return result
    except Exception as e:
        trace_exception(e)
        return []

# TTI
@bindings_management_router.get("/tti-bindings/available_types", response_model=List[Dict])
async def get_available_tti_binding_types():
    try:
        names = list_bindings("tti")
        desc_list = []
        for name in names:
            try:
                raw = get_binding_desc(name, "tti")
                desc_list.append(_normalize_binding_desc(name, raw, "tti"))
            except Exception:
                desc_list.append(_normalize_binding_desc(name, None, "tti"))
        return desc_list
    except Exception as e:
        trace_exception(e)
        raise HTTPException(status_code=500, detail=f"Failed to get available TTI binding types: {e}")

@bindings_management_router.get("/tti-bindings", response_model=List[TTIBindingPublicAdmin])
async def get_all_tti_bindings(db: Session = Depends(get_db)):
    return db.query(DBTTIBinding).all()

@bindings_management_router.post("/tti-bindings", response_model=TTIBindingPublicAdmin, status_code=201)
async def create_tti_binding(
    binding_data: TTIBindingCreate,
    current_admin: UserAuthDetails = Depends(get_current_admin_user),
    db: Session = Depends(get_db)
):
    if db.query(DBTTIBinding).filter(DBTTIBinding.alias == binding_data.alias).first():
        raise HTTPException(status_code=400, detail="A TTI binding with this alias already exists.")

    if binding_data.config:
        binding_data.config = _process_binding_config(binding_data.name, binding_data.config, "tti")

    new_binding = DBTTIBinding(**binding_data.model_dump())
    try:
        db.add(new_binding)
        db.commit()
        db.refresh(new_binding)
        invalidate_model_cache(db)
        manager.broadcast_sync({"type": "bindings_updated"})
        return new_binding
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=400, detail="A TTI binding with this alias already exists.")
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Database error: {e}")

@bindings_management_router.put("/tti-bindings/{binding_id}", response_model=TTIBindingPublicAdmin)
async def update_tti_binding(
    binding_id: int,
    update_data: TTIBindingUpdate,
    current_admin: UserAuthDetails = Depends(get_current_admin_user),
    db: Session = Depends(get_db)
):
    binding_to_update = db.query(DBTTIBinding).filter(DBTTIBinding.id == binding_id).first()
    if not binding_to_update:
        raise HTTPException(status_code=404, detail="TTI Binding not found.")

    if update_data.alias and update_data.alias != binding_to_update.alias:
        if db.query(DBTTIBinding).filter(DBTTIBinding.alias == update_data.alias).first():
            raise HTTPException(status_code=400, detail="A TTI binding with the new alias already exists.")

    update_dict = update_data.model_dump(exclude_unset=True)

    if 'config' in update_dict and update_dict['config'] is not None:
        binding_name = update_dict.get('name', binding_to_update.name)
        update_dict['config'] = _process_binding_config(binding_name, update_dict['config'], "tti")

    for key, value in update_dict.items():
        setattr(binding_to_update, key, value)

    try:
        db.commit()
        db.refresh(binding_to_update)
        invalidate_model_cache(db)
        manager.broadcast_sync({"type": "bindings_updated"})
        return binding_to_update
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Database error: {e}")

@bindings_management_router.delete("/tti-bindings/{binding_id}", response_model=Dict[str, str])
async def delete_tti_binding(
    binding_id: int,
    current_admin: UserAuthDetails = Depends(get_current_admin_user),
    db: Session = Depends(get_db)
):
    binding_to_delete = db.query(DBTTIBinding).filter(DBTTIBinding.id == binding_id).first()
    if not binding_to_delete:
        raise HTTPException(status_code=404, detail="TTI Binding not found.")

    try:
        db.delete(binding_to_delete)
        db.commit()
        invalidate_model_cache(db)
        manager.broadcast_sync({"type": "bindings_updated"})
        return {"message": "TTI Binding deleted successfully."}
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Database error: {e}")

@bindings_management_router.get("/tti-bindings/{binding_id}/models", response_model=List[BindingModel])
async def get_tti_binding_models(binding_id: int, db: Session = Depends(get_db)):
    binding = db.query(DBTTIBinding).filter(DBTTIBinding.id == binding_id).first()
    if not binding: raise HTTPException(status_code=404, detail="TTI Binding not found.")
    return _get_modality_models_list(binding, "tti")

@bindings_management_router.put("/tti-bindings/{binding_id}/alias", response_model=TTIBindingPublicAdmin)
async def update_tti_model_alias(
    binding_id: int,
    payload: TtiModelAliasUpdate,
    current_admin: UserAuthDetails = Depends(get_current_admin_user),
    db: Session = Depends(get_db)
):
    binding = db.query(DBTTIBinding).filter(DBTTIBinding.id == binding_id).first()
    if not binding: raise HTTPException(status_code=404, detail="TTI Binding not found.")
    if binding.model_aliases is None:
        binding.model_aliases = {}
    elif isinstance(binding.model_aliases, str):
        try:
            binding.model_aliases = json.loads(binding.model_aliases)
        except Exception:
            binding.model_aliases = {}

    alias_dict = payload.alias.model_dump()
    alias_dict["binding_profile_name"] = binding.alias
    target_key = payload.new_model_name or payload.original_model_name
    if not alias_dict.get("model_name"):
        alias_dict["model_name"] = alias_dict.get("original_model_name") or target_key

    if payload.new_model_name and payload.new_model_name != payload.original_model_name:
        if payload.original_model_name in binding.model_aliases:
            del binding.model_aliases[payload.original_model_name]

    binding.model_aliases[target_key] = alias_dict
    flag_modified(binding, "model_aliases")
    db.commit()
    db.refresh(binding)
    invalidate_model_cache(db)
    _purge_user_client_caches(db)
    manager.broadcast_sync({"type": "bindings_updated"})
    return binding

@bindings_management_router.delete("/tti-bindings/{binding_id}/alias", response_model=TTIBindingPublicAdmin)
async def delete_tti_model_alias(
    binding_id: int,
    payload: ModelAliasDelete,
    current_admin: UserAuthDetails = Depends(get_current_admin_user),
    db: Session = Depends(get_db)
):
    binding = db.query(DBTTIBinding).filter(DBTTIBinding.id == binding_id).first()
    if not binding: raise HTTPException(status_code=404, detail="TTI Binding not found.")
    if binding.model_aliases is None:
        binding.model_aliases = {}
    elif isinstance(binding.model_aliases, str):
        try:
            binding.model_aliases = json.loads(binding.model_aliases)
        except Exception:
            binding.model_aliases = {}

    if binding.model_aliases and payload.original_model_name in binding.model_aliases:
        del binding.model_aliases[payload.original_model_name]
        flag_modified(binding, "model_aliases")
    db.commit()
    db.refresh(binding)
    invalidate_model_cache(db)
    _purge_user_client_caches(db)
    manager.broadcast_sync({"type": "bindings_updated"})
    return binding

@bindings_management_router.post("/tti-bindings/{binding_id}/execute_command", response_model=TaskInfo, status_code=202)
async def execute_tti_binding_command(
    binding_id: int,
    payload: BindingCommandRequest,
    current_admin: UserAuthDetails = Depends(get_current_admin_user),
    db: Session = Depends(get_db)
):
    binding = db.query(DBTTIBinding).filter(DBTTIBinding.id == binding_id).first()
    if not binding:
        raise HTTPException(status_code=404, detail="TTI Binding not found.")

    binding_data = {
        "id": binding.id,
        "name": binding.name,
        "alias": binding.alias,
        "config": binding.config,
        "default_model_name": binding.default_model_name,
        "model_aliases": binding.model_aliases
    }
    task = task_manager.submit_task(
        name=f"Execute {payload.command_name} on {binding.alias}",
        target=_execute_binding_command_task,
        args=("tti", binding_data, payload.command_name, payload.parameters, current_admin.username, payload.profile_alias, payload.profile),
        description=f"Executing {payload.command_name} on TTI binding {binding.alias}",
        owner_username=current_admin.username
    )
    return task


@bindings_management_router.post("/tti-bindings/{binding_id}/resolve_command_param", response_model=Dict[str, Any])
async def resolve_tti_command_param(
    binding_id: int,
    payload: Dict[str, Any],
    current_admin: UserAuthDetails = Depends(get_current_admin_user),
    db: Session = Depends(get_db)
):
    """Resolve dynamic ``options_from``/``default_from`` for a TTI command parameter."""
    binding = db.query(DBTTIBinding).filter(DBTTIBinding.id == binding_id).first()
    if not binding:
        raise HTTPException(status_code=404, detail="TTI Binding not found.")
    binding_data = {
        "id": binding.id, "name": binding.name, "alias": binding.alias,
        "config": binding.config, "default_model_name": binding.default_model_name,
        "model_aliases": binding.model_aliases,
    }
    return _resolve_command_parameter_safe(binding_data, "tti", payload)

@bindings_management_router.get("/tti-bindings/{binding_id}/zoo", response_model=List[Dict[str, Any]])
async def get_tti_binding_zoo(binding_id: int, db: Session = Depends(get_db)):
    binding = db.query(DBTTIBinding).filter(DBTTIBinding.id == binding_id).first()
    if not binding:
        raise HTTPException(status_code=404, detail="TTI Binding not found.")
    return _get_binding_zoo(binding, "tti")

@bindings_management_router.post("/tti-bindings/{binding_id}/zoo/install", response_model=TaskInfo, status_code=202)
async def install_tti_binding_zoo(
    binding_id: int,
    payload: ZooInstallRequest,
    current_admin: UserAuthDetails = Depends(get_current_admin_user),
    db: Session = Depends(get_db)
):
    binding = db.query(DBTTIBinding).filter(DBTTIBinding.id == binding_id).first()
    if not binding:
        raise HTTPException(status_code=404, detail="TTI Binding not found.")

    binding_data = {
        "id": binding.id,
        "name": binding.name,
        "alias": binding.alias,
        "config": binding.config,
        "default_model_name": binding.default_model_name,
        "model_aliases": binding.model_aliases
    }
    task = task_manager.submit_task(
        name=f"Install model from zoo on {binding.alias}",
        target=_install_from_zoo_task,
        args=("tti", binding_data, payload.index),
        description=f"Installing zoo model index {payload.index} for TTI binding {binding.alias}",
        owner_username=current_admin.username
    )
    return task

# TTS
@bindings_management_router.get("/tts-bindings/available_types", response_model=List[Dict])
async def get_available_tts_binding_types():
    try:
        names = list_bindings("tts")
        desc_list = []
        for name in names:
            try:
                raw = get_binding_desc(name, "tts")
                desc_list.append(_normalize_binding_desc(name, raw, "tts"))
            except Exception:
                desc_list.append(_normalize_binding_desc(name, None, "tts"))
        return desc_list
    except Exception as e:
        trace_exception(e)
        raise HTTPException(status_code=500, detail=f"Failed to get available TTS binding types: {e}")

@bindings_management_router.get("/tts-bindings", response_model=List[TTSBindingPublicAdmin])
async def get_all_tts_bindings(db: Session = Depends(get_db)):
    return db.query(DBTTSBinding).all()

@bindings_management_router.post("/tts-bindings", response_model=TTSBindingPublicAdmin, status_code=201)
async def create_tts_binding(
    binding_data: TTSBindingCreate,
    current_admin: UserAuthDetails = Depends(get_current_admin_user),
    db: Session = Depends(get_db)
):
    if db.query(DBTTSBinding).filter(DBTTSBinding.alias == binding_data.alias).first():
        raise HTTPException(status_code=400, detail="A TTS binding with this alias already exists.")

    if binding_data.config:
        binding_data.config = _process_binding_config(binding_data.name, binding_data.config, "tts")

    new_binding = DBTTSBinding(**binding_data.model_dump())
    try:
        db.add(new_binding)
        db.commit()
        db.refresh(new_binding)
        invalidate_model_cache(db)
        manager.broadcast_sync({"type": "bindings_updated"})
        return new_binding
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=400, detail="A TTS binding with this alias already exists.")
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Database error: {e}")

@bindings_management_router.put("/tts-bindings/{binding_id}", response_model=TTSBindingPublicAdmin)
async def update_tts_binding(
    binding_id: int,
    update_data: TTSBindingUpdate,
    current_admin: UserAuthDetails = Depends(get_current_admin_user),
    db: Session = Depends(get_db)
):
    binding_to_update = db.query(DBTTSBinding).filter(DBTTSBinding.id == binding_id).first()
    if not binding_to_update:
        raise HTTPException(status_code=404, detail="TTS Binding not found.")

    if update_data.alias and update_data.alias != binding_to_update.alias:
        if db.query(DBTTSBinding).filter(DBTTSBinding.alias == update_data.alias).first():
            raise HTTPException(status_code=400, detail="A TTS binding with the new alias already exists.")

    update_dict = update_data.model_dump(exclude_unset=True)

    if 'config' in update_dict and update_dict['config'] is not None:
        binding_name = update_dict.get('name', binding_to_update.name)
        update_dict['config'] = _process_binding_config(binding_name, update_dict['config'], "tts")

    for key, value in update_dict.items():
        setattr(binding_to_update, key, value)

    try:
        db.commit()
        db.refresh(binding_to_update)
        invalidate_model_cache(db)
        manager.broadcast_sync({"type": "bindings_updated"})
        return binding_to_update
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Database error: {e}")

@bindings_management_router.delete("/tts-bindings/{binding_id}", response_model=Dict[str, str])
async def delete_tts_binding(
    binding_id: int,
    current_admin: UserAuthDetails = Depends(get_current_admin_user),
    db: Session = Depends(get_db)
):
    binding_to_delete = db.query(DBTTSBinding).filter(DBTTSBinding.id == binding_id).first()
    if not binding_to_delete:
        raise HTTPException(status_code=404, detail="TTS Binding not found.")

    try:
        db.delete(binding_to_delete)
        db.commit()
        invalidate_model_cache(db)
        manager.broadcast_sync({"type": "bindings_updated"})
        return {"message": "TTS Binding deleted successfully."}
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Database error: {e}")

@bindings_management_router.get("/tts-bindings/{binding_id}/models", response_model=List[BindingModel])
async def get_tts_binding_models(binding_id: int, db: Session = Depends(get_db)):
    binding = db.query(DBTTSBinding).filter(DBTTSBinding.id == binding_id).first()
    if not binding: raise HTTPException(status_code=404, detail="TTS Binding not found.")
    return _get_modality_models_list(binding, "tts")

@bindings_management_router.put("/tts-bindings/{binding_id}/alias", response_model=TTSBindingPublicAdmin)
async def update_tts_model_alias(
    binding_id: int,
    payload: TtsModelAliasUpdate,
    current_admin: UserAuthDetails = Depends(get_current_admin_user),
    db: Session = Depends(get_db)
):
    binding = db.query(DBTTSBinding).filter(DBTTSBinding.id == binding_id).first()
    if not binding: raise HTTPException(status_code=404, detail="TTS Binding not found.")
    if binding.model_aliases is None:
        binding.model_aliases = {}
    elif isinstance(binding.model_aliases, str):
        try:
            binding.model_aliases = json.loads(binding.model_aliases)
        except Exception:
            binding.model_aliases = {}

    alias_dict = payload.alias.model_dump()
    alias_dict["binding_profile_name"] = binding.alias
    target_key = payload.new_model_name or payload.original_model_name
    if not alias_dict.get("model_name"):
        alias_dict["model_name"] = alias_dict.get("original_model_name") or target_key

    if payload.new_model_name and payload.new_model_name != payload.original_model_name:
        if payload.original_model_name in binding.model_aliases:
            del binding.model_aliases[payload.original_model_name]

    binding.model_aliases[target_key] = alias_dict
    flag_modified(binding, "model_aliases")
    db.commit()
    db.refresh(binding)
    invalidate_model_cache(db)
    _purge_user_client_caches(db)
    manager.broadcast_sync({"type": "bindings_updated"})
    return binding

@bindings_management_router.delete("/tts-bindings/{binding_id}/alias", response_model=TTSBindingPublicAdmin)
async def delete_tts_model_alias(
    binding_id: int,
    payload: ModelAliasDelete,
    current_admin: UserAuthDetails = Depends(get_current_admin_user),
    db: Session = Depends(get_db)
):
    binding = db.query(DBTTSBinding).filter(DBTTSBinding.id == binding_id).first()
    if not binding: raise HTTPException(status_code=404, detail="TTS Binding not found.")
    if binding.model_aliases is None:
        binding.model_aliases = {}
    elif isinstance(binding.model_aliases, str):
        try:
            binding.model_aliases = json.loads(binding.model_aliases)
        except Exception:
            binding.model_aliases = {}

    if binding.model_aliases and payload.original_model_name in binding.model_aliases:
        del binding.model_aliases[payload.original_model_name]
        flag_modified(binding, "model_aliases")
    db.commit()
    db.refresh(binding)
    invalidate_model_cache(db)
    _purge_user_client_caches(db)
    manager.broadcast_sync({"type": "bindings_updated"})
    return binding

@bindings_management_router.post("/tts-bindings/{binding_id}/execute_command", response_model=TaskInfo, status_code=202)
async def execute_tts_binding_command(
    binding_id: int,
    payload: BindingCommandRequest,
    current_admin: UserAuthDetails = Depends(get_current_admin_user),
    db: Session = Depends(get_db)
):
    binding = db.query(DBTTSBinding).filter(DBTTSBinding.id == binding_id).first()
    if not binding:
        raise HTTPException(status_code=404, detail="TTS Binding not found.")

    binding_data = {
        "id": binding.id,
        "name": binding.name,
        "alias": binding.alias,
        "config": binding.config,
        "default_model_name": binding.default_model_name,
        "model_aliases": binding.model_aliases
    }
    task = task_manager.submit_task(
        name=f"Execute {payload.command_name} on {binding.alias}",
        target=_execute_binding_command_task,
        args=("tts", binding_data, payload.command_name, payload.parameters, current_admin.username, payload.profile_alias, payload.profile),
        description=f"Executing {payload.command_name} on TTS binding {binding.alias}",
        owner_username=current_admin.username
    )
    return task


@bindings_management_router.post("/tts-bindings/{binding_id}/resolve_command_param", response_model=Dict[str, Any])
async def resolve_tts_command_param(
    binding_id: int,
    payload: Dict[str, Any],
    current_admin: UserAuthDetails = Depends(get_current_admin_user),
    db: Session = Depends(get_db)
):
    """Resolve dynamic ``options_from``/``default_from`` for a TTS command parameter."""
    binding = db.query(DBTTSBinding).filter(DBTTSBinding.id == binding_id).first()
    if not binding:
        raise HTTPException(status_code=404, detail="TTS Binding not found.")
    binding_data = {
        "id": binding.id, "name": binding.name, "alias": binding.alias,
        "config": binding.config, "default_model_name": binding.default_model_name,
        "model_aliases": binding.model_aliases,
    }
    return _resolve_command_parameter_safe(binding_data, "tts", payload)

@bindings_management_router.get("/tts-bindings/{binding_id}/zoo", response_model=List[Dict[str, Any]])
async def get_tts_binding_zoo(binding_id: int, db: Session = Depends(get_db)):
    binding = db.query(DBTTSBinding).filter(DBTTSBinding.id == binding_id).first()
    if not binding:
        raise HTTPException(status_code=404, detail="TTS Binding not found.")
    return _get_binding_zoo(binding, "tts")

@bindings_management_router.post("/tts-bindings/{binding_id}/zoo/install", response_model=TaskInfo, status_code=202)
async def install_tts_binding_zoo(
    binding_id: int,
    payload: ZooInstallRequest,
    current_admin: UserAuthDetails = Depends(get_current_admin_user),
    db: Session = Depends(get_db)
):
    binding = db.query(DBTTSBinding).filter(DBTTSBinding.id == binding_id).first()
    if not binding:
        raise HTTPException(status_code=404, detail="TTS Binding not found.")

    binding_data = {
        "id": binding.id,
        "name": binding.name,
        "alias": binding.alias,
        "config": binding.config,
        "default_model_name": binding.default_model_name,
        "model_aliases": binding.model_aliases
    }
    task = task_manager.submit_task(
        name=f"Install model from zoo on {binding.alias}",
        target=_install_from_zoo_task,
        args=("tts", binding_data, payload.index),
        description=f"Installing zoo model index {payload.index} for TTS binding {binding.alias}",
        owner_username=current_admin.username
    )
    return task

# STT
@bindings_management_router.get("/stt-bindings/available_types", response_model=List[Dict])
async def get_available_stt_binding_types():
    try:
        try:
            names = list_bindings("stt")
        except Exception:
            names = []
        if not names:
            names = ["whisper_local", "whisper_cpp", "openai_whisper"]
        desc_list = []
        for name in names:
            try:
                raw = get_binding_desc(name, "stt")
                desc_list.append(_normalize_binding_desc(name, raw, "stt"))
            except Exception:
                desc_list.append(_normalize_binding_desc(name, None, "stt"))
        return desc_list
    except Exception as e:
        trace_exception(e)
        raise HTTPException(status_code=500, detail=f"Failed to get available STT binding types: {e}")

def _fetch_available_types_for_modality(modality: str, default_fallback: List[str] = None) -> List[Dict]:
    names = []
    candidates = [modality]
    if modality == "ttm":
        candidates.extend(["music", "ttm_bindings", "audio"])
    elif modality == "ttv":
        candidates.extend(["video", "ttv_bindings"])
    elif modality == "stt":
        candidates.extend(["speech_to_text", "transcription", "whisper"])

    if default_fallback:
        for fb in default_fallback:
            if fb not in names:
                names.append(fb)

    for mod_tag in candidates:
        try:
            raw_names = list_bindings(mod_tag)
            if raw_names and isinstance(raw_names, list) and len(raw_names) > 0:
                for n in raw_names:
                    if n not in names:
                        names.append(n)
        except Exception:
            pass

    desc_list = []
    # Known fast-path descriptors that shouldn't block on virtualenv installations
    known_instant_descriptors = {
        "minimax": {
            "title": "MiniMax Music 3",
            "description": "MiniMax Music 3 API for vocal tracks, lyrics orchestration, and instrumental songs.",
            "input_parameters": [
                {"name": "api_key", "type": "str", "mandatory": True, "description": "MiniMax API Key (JWT or group token)"},
                {"name": "group_id", "type": "str", "mandatory": False, "description": "MiniMax Group ID"},
                {"name": "host_address", "type": "str", "mandatory": False, "description": "API Base URL (default: https://api.minimax.chat/v1)"},
                {"name": "model_name", "type": "str", "mandatory": False, "description": "Default model (music-01, music-02)"}
            ]
        },
        "diffusers": {
            "title": "HuggingFace Diffusers (Local)",
            "description": "Local open-weights music diffusion pipeline using HuggingFace Diffusers.",
            "input_parameters": [
                {"name": "model_name", "type": "str", "mandatory": False, "description": "Hugging Face model repository ID or local path"},
                {"name": "device", "type": "str", "mandatory": False, "options": ["cuda", "cpu", "mps"], "description": "Inference compute device"},
                {"name": "server_url", "type": "str", "mandatory": False, "description": "Shared TTM daemon address (default: http://127.0.0.1:9637)"}
            ]
        },
        "musicgen": {
            "title": "Meta MusicGen (AudioCraft)",
            "description": "Meta AudioCraft MusicGen autoregressive transformer model for music generation.",
            "input_parameters": [
                {"name": "model_size", "type": "str", "mandatory": False, "options": ["small", "medium", "melody", "large"], "description": "MusicGen model size"},
                {"name": "device", "type": "str", "mandatory": False, "options": ["cuda", "cpu"], "description": "Inference compute device"}
            ]
        }
    }

    for name in names:
        if name in known_instant_descriptors and modality == "ttm":
            fast_info = known_instant_descriptors[name].copy()
            fast_info["name"] = name
            fast_info["binding_name"] = name
            fast_info["is_degraded"] = False
            desc_list.append(fast_info)
            continue

        raw = None
        for mod_tag in candidates:
            try:
                cand_desc = get_binding_desc(name, mod_tag)
                if cand_desc and isinstance(cand_desc, dict) and not cand_desc.get("error"):
                    raw = cand_desc
                    break
            except Exception:
                pass
        desc_list.append(_normalize_binding_desc(name, raw, modality))
    return desc_list

# STT
@bindings_management_router.get("/stt-bindings/available_types", response_model=List[Dict])
async def get_available_stt_binding_types():
    try:
        return _fetch_available_types_for_modality("stt", ["whisper_local", "whisper_cpp", "openai_whisper"])
    except Exception as e:
        trace_exception(e)
        raise HTTPException(status_code=500, detail=f"Failed to get available STT binding types: {e}")

@bindings_management_router.get("/stt-bindings", response_model=List[STTBindingPublicAdmin])
async def get_all_stt_bindings(db: Session = Depends(get_db)):
    return db.query(DBSTTBinding).all()

@bindings_management_router.post("/stt-bindings", response_model=STTBindingPublicAdmin, status_code=201)
async def create_stt_binding(
    binding_data: STTBindingCreate,
    current_admin: UserAuthDetails = Depends(get_current_admin_user),
    db: Session = Depends(get_db)
):
    if db.query(DBSTTBinding).filter(DBSTTBinding.alias == binding_data.alias).first():
        raise HTTPException(status_code=400, detail="An STT binding with this alias already exists.")

    if binding_data.config:
        binding_data.config = _process_binding_config(binding_data.name, binding_data.config, "stt")

    new_binding = DBSTTBinding(**binding_data.model_dump())
    try:
        db.add(new_binding)
        db.commit()
        db.refresh(new_binding)
        invalidate_model_cache(db)
        manager.broadcast_sync({"type": "bindings_updated"})
        return new_binding
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=400, detail="An STT binding with this alias already exists.")
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Database error: {e}")

@bindings_management_router.put("/stt-bindings/{binding_id}", response_model=STTBindingPublicAdmin)
async def update_stt_binding(
    binding_id: int,
    update_data: STTBindingUpdate,
    current_admin: UserAuthDetails = Depends(get_current_admin_user),
    db: Session = Depends(get_db)
):
    binding_to_update = db.query(DBSTTBinding).filter(DBSTTBinding.id == binding_id).first()
    if not binding_to_update:
        raise HTTPException(status_code=404, detail="STT Binding not found.")

    if update_data.alias and update_data.alias != binding_to_update.alias:
        if db.query(DBSTTBinding).filter(DBSTTBinding.alias == update_data.alias).first():
            raise HTTPException(status_code=400, detail="An STT binding with the new alias already exists.")

    update_dict = update_data.model_dump(exclude_unset=True)

    if 'config' in update_dict and update_dict['config'] is not None:
        binding_name = update_dict.get('name', binding_to_update.name)
        update_dict['config'] = _process_binding_config(binding_name, update_dict['config'], "stt")

    for key, value in update_dict.items():
        setattr(binding_to_update, key, value)

    try:
        db.commit()
        db.refresh(binding_to_update)
        invalidate_model_cache(db)
        manager.broadcast_sync({"type": "bindings_updated"})
        return binding_to_update
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Database error: {e}")

@bindings_management_router.delete("/stt-bindings/{binding_id}", response_model=Dict[str, str])
async def delete_stt_binding(
    binding_id: int,
    current_admin: UserAuthDetails = Depends(get_current_admin_user),
    db: Session = Depends(get_db)
):
    binding_to_delete = db.query(DBSTTBinding).filter(DBSTTBinding.id == binding_id).first()
    if not binding_to_delete:
        raise HTTPException(status_code=404, detail="STT Binding not found.")

    try:
        db.delete(binding_to_delete)
        db.commit()
        invalidate_model_cache(db)
        manager.broadcast_sync({"type": "bindings_updated"})
        return {"message": "STT Binding deleted successfully."}
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Database error: {e}")

@bindings_management_router.get("/stt-bindings/{binding_id}/models", response_model=List[BindingModel])
async def get_stt_binding_models(binding_id: int, db: Session = Depends(get_db)):
    binding = db.query(DBSTTBinding).filter(DBSTTBinding.id == binding_id).first()
    if not binding: raise HTTPException(status_code=404, detail="STT Binding not found.")
    return _get_modality_models_list(binding, "stt")

@bindings_management_router.put("/stt-bindings/{binding_id}/alias", response_model=STTBindingPublicAdmin)
async def update_stt_model_alias(binding_id: int, payload: SttModelAliasUpdate, db: Session = Depends(get_db)):
    binding = db.query(DBSTTBinding).filter(DBSTTBinding.id == binding_id).first()
    if not binding: raise HTTPException(status_code=404, detail="STT Binding not found.")
    if binding.model_aliases is None: binding.model_aliases = {}
    binding.model_aliases[payload.original_model_name] = payload.alias.model_dump()
    flag_modified(binding, "model_aliases")
    db.commit(); db.refresh(binding)
    invalidate_model_cache(db)
    _purge_user_client_caches(db)
    manager.broadcast_sync({"type": "bindings_updated"})
    return binding

@bindings_management_router.delete("/stt-bindings/{binding_id}/alias", response_model=STTBindingPublicAdmin)
async def delete_stt_model_alias(binding_id: int, payload: ModelAliasDelete, db: Session = Depends(get_db)):
    binding = db.query(DBSTTBinding).filter(DBSTTBinding.id == binding_id).first()
    if not binding: raise HTTPException(status_code=404, detail="STT Binding not found.")
    if binding.model_aliases and payload.original_model_name in binding.model_aliases:
        del binding.model_aliases[payload.original_model_name]
        flag_modified(binding, "model_aliases")
    db.commit(); db.refresh(binding)
    invalidate_model_cache(db)
    _purge_user_client_caches(db)
    manager.broadcast_sync({"type": "bindings_updated"})
    return binding

@bindings_management_router.post("/stt-bindings/{binding_id}/execute_command", response_model=TaskInfo, status_code=202)
async def execute_stt_binding_command(
    binding_id: int,
    payload: BindingCommandRequest,
    current_admin: UserAuthDetails = Depends(get_current_admin_user),
    db: Session = Depends(get_db)
):
    binding = db.query(DBSTTBinding).filter(DBSTTBinding.id == binding_id).first()
    if not binding:
        raise HTTPException(status_code=404, detail="STT Binding not found.")

    binding_data = {
        "id": binding.id,
        "name": binding.name,
        "alias": binding.alias,
        "config": binding.config,
        "default_model_name": binding.default_model_name,
        "model_aliases": binding.model_aliases
    }
    task = task_manager.submit_task(
        name=f"Execute {payload.command_name} on {binding.alias}",
        target=_execute_binding_command_task,
        args=("stt", binding_data, payload.command_name, payload.parameters, current_admin.username, payload.profile_alias, payload.profile),
        description=f"Executing {payload.command_name} on STT binding {binding.alias}",
        owner_username=current_admin.username
    )
    return task


@bindings_management_router.post("/stt-bindings/{binding_id}/resolve_command_param", response_model=Dict[str, Any])
async def resolve_stt_command_param(
    binding_id: int,
    payload: Dict[str, Any],
    current_admin: UserAuthDetails = Depends(get_current_admin_user),
    db: Session = Depends(get_db)
):
    """Resolve dynamic ``options_from``/``default_from`` for an STT command parameter."""
    binding = db.query(DBSTTBinding).filter(DBSTTBinding.id == binding_id).first()
    if not binding:
        raise HTTPException(status_code=404, detail="STT Binding not found.")
    binding_data = {
        "id": binding.id, "name": binding.name, "alias": binding.alias,
        "config": binding.config, "default_model_name": binding.default_model_name,
        "model_aliases": binding.model_aliases,
    }
    return _resolve_command_parameter_safe(binding_data, "stt", payload)

@bindings_management_router.get("/stt-bindings/{binding_id}/zoo", response_model=List[Dict[str, Any]])
async def get_stt_binding_zoo(binding_id: int, db: Session = Depends(get_db)):
    binding = db.query(DBSTTBinding).filter(DBSTTBinding.id == binding_id).first()
    if not binding:
        raise HTTPException(status_code=404, detail="STT Binding not found.")
    return _get_binding_zoo(binding, "stt")

@bindings_management_router.post("/stt-bindings/{binding_id}/zoo/install", response_model=TaskInfo, status_code=202)
async def install_stt_binding_zoo(
    binding_id: int,
    payload: ZooInstallRequest,
    current_admin: UserAuthDetails = Depends(get_current_admin_user),
    db: Session = Depends(get_db)
):
    binding = db.query(DBSTTBinding).filter(DBSTTBinding.id == binding_id).first()
    if not binding:
        raise HTTPException(status_code=404, detail="STT Binding not found.")

    binding_data = {
        "id": binding.id,
        "name": binding.name,
        "alias": binding.alias,
        "config": binding.config,
        "default_model_name": binding.default_model_name,
        "model_aliases": binding.model_aliases
    }
    task = task_manager.submit_task(
        name=f"Install model from zoo on {binding.alias}",
        target=_install_from_zoo_task,
        args=("stt", binding_data, payload.index),
        description=f"Installing zoo model index {payload.index} for STT binding {binding.alias}",
        owner_username=current_admin.username
    )
    return task

# TTV
@bindings_management_router.get("/ttv-bindings/available_types", response_model=List[Dict])
async def get_available_ttv_binding_types():
    try:
        return _fetch_available_types_for_modality("ttv", ["diffusers", "luma", "runway", "kling"])
    except Exception as e:
        trace_exception(e)
        raise HTTPException(status_code=500, detail=f"Failed to get available TTV binding types: {e}")

@bindings_management_router.get("/ttv-bindings", response_model=List[TTVBindingPublicAdmin])
async def get_all_ttv_bindings(db: Session = Depends(get_db)):
    return db.query(DBTTVBinding).all()

@bindings_management_router.post("/ttv-bindings", response_model=TTVBindingPublicAdmin, status_code=201)
async def create_ttv_binding(
    binding_data: TTVBindingCreate,
    current_admin: UserAuthDetails = Depends(get_current_admin_user),
    db: Session = Depends(get_db)
):
    if db.query(DBTTVBinding).filter(DBTTVBinding.alias == binding_data.alias).first():
        raise HTTPException(status_code=400, detail="A TTV binding with this alias already exists.")

    if binding_data.config:
        binding_data.config = _process_binding_config(binding_data.name, binding_data.config, "ttv")

    new_binding = DBTTVBinding(**binding_data.model_dump())
    try:
        db.add(new_binding)
        db.commit()
        db.refresh(new_binding)
        invalidate_model_cache(db)
        manager.broadcast_sync({"type": "bindings_updated"})
        return new_binding
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=400, detail="A TTV binding with this alias already exists.")
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Database error: {e}")

@bindings_management_router.put("/ttv-bindings/{binding_id}", response_model=TTVBindingPublicAdmin)
async def update_ttv_binding(
    binding_id: int,
    update_data: TTVBindingUpdate,
    current_admin: UserAuthDetails = Depends(get_current_admin_user),
    db: Session = Depends(get_db)
):
    binding_to_update = db.query(DBTTVBinding).filter(DBTTVBinding.id == binding_id).first()
    if not binding_to_update:
        raise HTTPException(status_code=404, detail="TTV Binding not found.")

    if update_data.alias and update_data.alias != binding_to_update.alias:
        if db.query(DBTTVBinding).filter(DBTTVBinding.alias == update_data.alias).first():
            raise HTTPException(status_code=400, detail="A TTV binding with the new alias already exists.")

    update_dict = update_data.model_dump(exclude_unset=True)

    if 'config' in update_dict and update_dict['config'] is not None:
        binding_name = update_dict.get('name', binding_to_update.name)
        update_dict['config'] = _process_binding_config(binding_name, update_dict['config'], "ttv")

    for key, value in update_dict.items():
        setattr(binding_to_update, key, value)

    try:
        db.commit()
        db.refresh(binding_to_update)
        invalidate_model_cache(db)
        manager.broadcast_sync({"type": "bindings_updated"})
        return binding_to_update
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Database error: {e}")

@bindings_management_router.delete("/ttv-bindings/{binding_id}", response_model=Dict[str, str])
async def delete_ttv_binding(
    binding_id: int,
    current_admin: UserAuthDetails = Depends(get_current_admin_user),
    db: Session = Depends(get_db)
):
    binding_to_delete = db.query(DBTTVBinding).filter(DBTTVBinding.id == binding_id).first()
    if not binding_to_delete:
        raise HTTPException(status_code=404, detail="TTV Binding not found.")

    try:
        db.delete(binding_to_delete)
        db.commit()
        invalidate_model_cache(db)
        manager.broadcast_sync({"type": "bindings_updated"})
        return {"message": "TTV Binding deleted successfully."}
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Database error: {e}")

@bindings_management_router.get("/ttv-bindings/{binding_id}/models", response_model=List[BindingModel])
async def get_ttv_binding_models(binding_id: int, db: Session = Depends(get_db)):
    binding = db.query(DBTTVBinding).filter(DBTTVBinding.id == binding_id).first()
    if not binding: raise HTTPException(status_code=404, detail="TTV Binding not found.")
    return _get_modality_models_list(binding, "ttv")

@bindings_management_router.put("/ttv-bindings/{binding_id}/alias", response_model=TTVBindingPublicAdmin)
async def update_ttv_model_alias(binding_id: int, payload: TtvModelAliasUpdate, db: Session = Depends(get_db)):
    binding = db.query(DBTTVBinding).filter(DBTTVBinding.id == binding_id).first()
    if not binding: raise HTTPException(status_code=404, detail="TTV Binding not found.")
    if binding.model_aliases is None: binding.model_aliases = {}
    binding.model_aliases[payload.original_model_name] = payload.alias.model_dump()
    flag_modified(binding, "model_aliases")
    db.commit(); db.refresh(binding)
    invalidate_model_cache(db)
    _purge_user_client_caches(db)
    manager.broadcast_sync({"type": "bindings_updated"})
    return binding

@bindings_management_router.delete("/ttv-bindings/{binding_id}/alias", response_model=TTVBindingPublicAdmin)
async def delete_ttv_model_alias(binding_id: int, payload: ModelAliasDelete, db: Session = Depends(get_db)):
    binding = db.query(DBTTVBinding).filter(DBTTVBinding.id == binding_id).first()
    if not binding: raise HTTPException(status_code=404, detail="TTV Binding not found.")
    if binding.model_aliases and payload.original_model_name in binding.model_aliases:
        del binding.model_aliases[payload.original_model_name]
        flag_modified(binding, "model_aliases")
    db.commit(); db.refresh(binding)
    invalidate_model_cache(db)
    _purge_user_client_caches(db)
    manager.broadcast_sync({"type": "bindings_updated"})
    return binding

@bindings_management_router.post("/ttv-bindings/{binding_id}/execute_command", response_model=TaskInfo, status_code=202)
async def execute_ttv_binding_command(
    binding_id: int,
    payload: BindingCommandRequest,
    current_admin: UserAuthDetails = Depends(get_current_admin_user),
    db: Session = Depends(get_db)
):
    binding = db.query(DBTTVBinding).filter(DBTTVBinding.id == binding_id).first()
    if not binding:
        raise HTTPException(status_code=404, detail="TTV Binding not found.")

    binding_data = {
        "id": binding.id,
        "name": binding.name,
        "alias": binding.alias,
        "config": binding.config,
        "default_model_name": binding.default_model_name,
        "model_aliases": binding.model_aliases
    }
    task = task_manager.submit_task(
        name=f"Execute {payload.command_name} on {binding.alias}",
        target=_execute_binding_command_task,
        args=("ttv", binding_data, payload.command_name, payload.parameters, current_admin.username, payload.profile_alias, payload.profile),
        description=f"Executing {payload.command_name} on TTV binding {binding.alias}",
        owner_username=current_admin.username
    )
    return task


@bindings_management_router.post("/ttv-bindings/{binding_id}/resolve_command_param", response_model=Dict[str, Any])
async def resolve_ttv_command_param(
    binding_id: int,
    payload: Dict[str, Any],
    current_admin: UserAuthDetails = Depends(get_current_admin_user),
    db: Session = Depends(get_db)
):
    """Resolve dynamic ``options_from``/``default_from`` for a TTV command parameter."""
    binding = db.query(DBTTVBinding).filter(DBTTVBinding.id == binding_id).first()
    if not binding:
        raise HTTPException(status_code=404, detail="TTV Binding not found.")
    binding_data = {
        "id": binding.id, "name": binding.name, "alias": binding.alias,
        "config": binding.config, "default_model_name": binding.default_model_name,
        "model_aliases": binding.model_aliases,
    }
    return _resolve_command_parameter_safe(binding_data, "ttv", payload)

@bindings_management_router.get("/ttv-bindings/{binding_id}/zoo", response_model=List[Dict[str, Any]])
async def get_ttv_binding_zoo(binding_id: int, db: Session = Depends(get_db)):
    binding = db.query(DBTTVBinding).filter(DBTTVBinding.id == binding_id).first()
    if not binding:
        raise HTTPException(status_code=404, detail="TTV Binding not found.")
    return _get_binding_zoo(binding, "ttv")

@bindings_management_router.post("/ttv-bindings/{binding_id}/zoo/install", response_model=TaskInfo, status_code=202)
async def install_ttv_binding_zoo(
    binding_id: int,
    payload: ZooInstallRequest,
    current_admin: UserAuthDetails = Depends(get_current_admin_user),
    db: Session = Depends(get_db)
):
    binding = db.query(DBTTVBinding).filter(DBTTVBinding.id == binding_id).first()
    if not binding:
        raise HTTPException(status_code=404, detail="TTV Binding not found.")

    binding_data = {
        "id": binding.id,
        "name": binding.name,
        "alias": binding.alias,
        "config": binding.config,
        "default_model_name": binding.default_model_name,
        "model_aliases": binding.model_aliases
    }
    task = task_manager.submit_task(
        name=f"Install model from zoo on {binding.alias}",
        target=_install_from_zoo_task,
        args=("ttv", binding_data, payload.index),
        description=f"Installing zoo model index {payload.index} for TTV binding {binding.alias}",
        owner_username=current_admin.username
    )
    return task

# TTM
@bindings_management_router.get("/ttm-bindings/available_types", response_model=List[Dict])
async def get_available_ttm_binding_types():
    try:
        return _fetch_available_types_for_modality("ttm", ["minimax", "diffusers", "musicgen"])
    except Exception as e:
        trace_exception(e)
        raise HTTPException(status_code=500, detail=f"Failed to get available TTM binding types: {e}")

@bindings_management_router.get("/ttm-bindings", response_model=List[TTMBindingPublicAdmin])
async def get_all_ttm_bindings(db: Session = Depends(get_db)):
    return db.query(DBTTMBinding).all()

@bindings_management_router.post("/ttm-bindings", response_model=TTMBindingPublicAdmin, status_code=201)
async def create_ttm_binding(
    binding_data: TTMBindingCreate,
    current_admin: UserAuthDetails = Depends(get_current_admin_user),
    db: Session = Depends(get_db)
):
    if db.query(DBTTMBinding).filter(DBTTMBinding.alias == binding_data.alias).first():
        raise HTTPException(status_code=400, detail="A TTM binding with this alias already exists.")

    if binding_data.config:
        binding_data.config = _process_binding_config(binding_data.name, binding_data.config, "ttm")

    new_binding = DBTTMBinding(**binding_data.model_dump())
    try:
        db.add(new_binding)
        db.commit()
        db.refresh(new_binding)
        invalidate_model_cache(db)
        manager.broadcast_sync({"type": "bindings_updated"})
        return new_binding
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=400, detail="A TTM binding with this alias already exists.")
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Database error: {e}")

@bindings_management_router.put("/ttm-bindings/{binding_id}", response_model=TTMBindingPublicAdmin)
async def update_ttm_binding(
    binding_id: int,
    update_data: TTMBindingUpdate,
    current_admin: UserAuthDetails = Depends(get_current_admin_user),
    db: Session = Depends(get_db)
):
    binding_to_update = db.query(DBTTMBinding).filter(DBTTMBinding.id == binding_id).first()
    if not binding_to_update:
        raise HTTPException(status_code=404, detail="TTM Binding not found.")

    if update_data.alias and update_data.alias != binding_to_update.alias:
        if db.query(DBTTMBinding).filter(DBTTMBinding.alias == update_data.alias).first():
            raise HTTPException(status_code=400, detail="A TTM binding with the new alias already exists.")

    update_dict = update_data.model_dump(exclude_unset=True)

    if 'config' in update_dict and update_dict['config'] is not None:
        binding_name = update_dict.get('name', binding_to_update.name)
        update_dict['config'] = _process_binding_config(binding_name, update_dict['config'], "ttm")

    for key, value in update_dict.items():
        setattr(binding_to_update, key, value)

    try:
        db.commit()
        db.refresh(binding_to_update)
        invalidate_model_cache(db)
        manager.broadcast_sync({"type": "bindings_updated"})
        return binding_to_update
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Database error: {e}")

@bindings_management_router.delete("/ttm-bindings/{binding_id}", response_model=Dict[str, str])
async def delete_ttm_binding(
    binding_id: int,
    current_admin: UserAuthDetails = Depends(get_current_admin_user),
    db: Session = Depends(get_db)
):
    binding_to_delete = db.query(DBTTMBinding).filter(DBTTMBinding.id == binding_id).first()
    if not binding_to_delete:
        raise HTTPException(status_code=404, detail="TTM Binding not found.")

    try:
        db.delete(binding_to_delete)
        db.commit()
        invalidate_model_cache(db)
        manager.broadcast_sync({"type": "bindings_updated"})
        return {"message": "TTM Binding deleted successfully."}
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Database error: {e}")

@bindings_management_router.get("/ttm-bindings/{binding_id}/models", response_model=List[BindingModel])
async def get_ttm_binding_models(binding_id: int, db: Session = Depends(get_db)):
    binding = db.query(DBTTMBinding).filter(DBTTMBinding.id == binding_id).first()
    if not binding: raise HTTPException(status_code=404, detail="TTM Binding not found.")
    return _get_modality_models_list(binding, "ttm")

@bindings_management_router.put("/ttm-bindings/{binding_id}/alias", response_model=TTMBindingPublicAdmin)
async def update_ttm_model_alias(binding_id: int, payload: TtmModelAliasUpdate, db: Session = Depends(get_db)):
    binding = db.query(DBTTMBinding).filter(DBTTMBinding.id == binding_id).first()
    if not binding: raise HTTPException(status_code=404, detail="TTM Binding not found.")
    if binding.model_aliases is None: binding.model_aliases = {}
    binding.model_aliases[payload.original_model_name] = payload.alias.model_dump()
    flag_modified(binding, "model_aliases")
    db.commit(); db.refresh(binding)
    invalidate_model_cache(db)
    _purge_user_client_caches(db)
    manager.broadcast_sync({"type": "bindings_updated"})
    return binding

@bindings_management_router.delete("/ttm-bindings/{binding_id}/alias", response_model=TTMBindingPublicAdmin)
async def delete_ttm_model_alias(binding_id: int, payload: ModelAliasDelete, db: Session = Depends(get_db)):
    binding = db.query(DBTTMBinding).filter(DBTTMBinding.id == binding_id).first()
    if not binding: raise HTTPException(status_code=404, detail="TTM Binding not found.")
    if binding.model_aliases and payload.original_model_name in binding.model_aliases:
        del binding.model_aliases[payload.original_model_name]
        flag_modified(binding, "model_aliases")
    db.commit(); db.refresh(binding)
    invalidate_model_cache(db)
    _purge_user_client_caches(db)
    manager.broadcast_sync({"type": "bindings_updated"})
    return binding

@bindings_management_router.post("/ttm-bindings/{binding_id}/execute_command", response_model=TaskInfo, status_code=202)
async def execute_ttm_binding_command(
    binding_id: int,
    payload: BindingCommandRequest,
    current_admin: UserAuthDetails = Depends(get_current_admin_user),
    db: Session = Depends(get_db)
):
    binding = db.query(DBTTMBinding).filter(DBTTMBinding.id == binding_id).first()
    if not binding:
        raise HTTPException(status_code=404, detail="TTM Binding not found.")

    binding_data = {
        "id": binding.id,
        "name": binding.name,
        "alias": binding.alias,
        "config": binding.config,
        "default_model_name": binding.default_model_name,
        "model_aliases": binding.model_aliases
    }
    task = task_manager.submit_task(
        name=f"Execute {payload.command_name} on {binding.alias}",
        target=_execute_binding_command_task,
        args=("ttm", binding_data, payload.command_name, payload.parameters, current_admin.username, payload.profile_alias, payload.profile),
        description=f"Executing {payload.command_name} on TTM binding {binding.alias}",
        owner_username=current_admin.username
    )
    return task


@bindings_management_router.post("/ttm-bindings/{binding_id}/resolve_command_param", response_model=Dict[str, Any])
async def resolve_ttm_command_param(
    binding_id: int,
    payload: Dict[str, Any],
    current_admin: UserAuthDetails = Depends(get_current_admin_user),
    db: Session = Depends(get_db)
):
    """Resolve dynamic ``options_from``/``default_from`` for a TTM command parameter."""
    binding = db.query(DBTTMBinding).filter(DBTTMBinding.id == binding_id).first()
    if not binding:
        raise HTTPException(status_code=404, detail="TTM Binding not found.")
    binding_data = {
        "id": binding.id, "name": binding.name, "alias": binding.alias,
        "config": binding.config, "default_model_name": binding.default_model_name,
        "model_aliases": binding.model_aliases,
    }
    return _resolve_command_parameter_safe(binding_data, "ttm", payload)

@bindings_management_router.get("/ttm-bindings/{binding_id}/zoo", response_model=List[Dict[str, Any]])
async def get_ttm_binding_zoo(binding_id: int, db: Session = Depends(get_db)):
    binding = db.query(DBTTMBinding).filter(DBTTMBinding.id == binding_id).first()
    if not binding:
        raise HTTPException(status_code=404, detail="TTM Binding not found.")
    return _get_binding_zoo(binding, "ttm")

@bindings_management_router.post("/ttm-bindings/{binding_id}/zoo/install", response_model=TaskInfo, status_code=202)
async def install_ttm_binding_zoo(
    binding_id: int,
    payload: ZooInstallRequest,
    current_admin: UserAuthDetails = Depends(get_current_admin_user),
    db: Session = Depends(get_db)
):
    binding = db.query(DBTTMBinding).filter(DBTTMBinding.id == binding_id).first()
    if not binding:
        raise HTTPException(status_code=404, detail="TTM Binding not found.")

    binding_data = {
        "id": binding.id,
        "name": binding.name,
        "alias": binding.alias,
        "config": binding.config,
        "default_model_name": binding.default_model_name,
        "model_aliases": binding.model_aliases
    }
    task = task_manager.submit_task(
        name=f"Install model from zoo on {binding.alias}",
        target=_install_from_zoo_task,
        args=("ttm", binding_data, payload.index),
        description=f"Installing zoo model index {payload.index} for TTM binding {binding.alias}",
        owner_username=current_admin.username
    )
    return task


# =========================================================================== #
# Secret-provider bindings (lollms_client secret_bindings family)
#
# The secrets modality follows the exact same two-tier profile shape as the
# other bindings (binding profile = backend + config; model profile = the
# named MCP secret matrix), but its backends are discovered through the
# dedicated `LollmsSecretBindingManager` (lollms_client's generic
# `list_bindings("secrets")` does not yet know this family).
# =========================================================================== #

def _secrets_binding_manager():
    """Lazily construct the lollms_client secret-binding manager."""
    from lollms_client.secret_bindings import LollmsSecretBindingManager
    return LollmsSecretBindingManager()


def _secrets_binding_descriptions() -> Dict[str, Dict[str, Any]]:
    """Return {backend_name: description.yaml} for every secret backend."""
    mgr = _secrets_binding_manager()
    out: Dict[str, Dict[str, Any]] = {}
    for name in mgr.get_available_bindings():
        desc = mgr.get_binding_description(name)
        out[name] = _augment_command_parameters(
            _normalize_binding_desc(name, desc or {}, "secrets"), "secrets"
        )
    return out


@bindings_management_router.get("/secrets-bindings/available_types", response_model=List[Dict])
async def get_available_secrets_binding_types():
    try:
        return list(_secrets_binding_descriptions().values())
    except Exception as e:
        trace_exception(e)
        raise HTTPException(status_code=500, detail=f"Failed to get available secret binding types: {e}")


@bindings_management_router.get("/secrets-bindings", response_model=List[SecretsBindingPublicAdmin])
async def get_all_secrets_bindings(db: Session = Depends(get_db)):
    return db.query(DBSecretsBinding).all()


@bindings_management_router.post("/secrets-bindings", response_model=SecretsBindingPublicAdmin, status_code=201)
async def create_secrets_binding(
    binding_data: SecretsBindingCreate,
    current_admin: UserAuthDetails = Depends(get_current_admin_user),
    db: Session = Depends(get_db)
):
    if db.query(DBSecretsBinding).filter(DBSecretsBinding.alias == binding_data.alias).first():
        raise HTTPException(status_code=400, detail="A secrets binding with this alias already exists.")

    if binding_data.config:
        binding_data.config = _process_binding_config(binding_data.name, binding_data.config, "secrets")

    new_binding = DBSecretsBinding(**binding_data.model_dump())
    try:
        db.add(new_binding)
        db.commit()
        db.refresh(new_binding)
        invalidate_model_cache(db)
        manager.broadcast_sync({"type": "bindings_updated"})
        return new_binding
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=400, detail="A secrets binding with this alias already exists.")
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Database error: {e}")


@bindings_management_router.put("/secrets-bindings/{binding_id}", response_model=SecretsBindingPublicAdmin)
async def update_secrets_binding(
    binding_id: int,
    binding_update: SecretsBindingUpdate,
    current_admin: UserAuthDetails = Depends(get_current_admin_user),
    db: Session = Depends(get_db)
):
    binding = db.query(DBSecretsBinding).filter(DBSecretsBinding.id == binding_id).first()
    if not binding:
        raise HTTPException(status_code=404, detail="Secrets Binding not found.")

    update_data = binding_update.model_dump(exclude_unset=True)
    if "config" in update_data and update_data["config"]:
        update_data["config"] = _process_binding_config(
            update_data.get("name", binding.name), update_data["config"], "secrets"
        )
    for key, value in update_data.items():
        setattr(binding, key, value)
    try:
        db.commit()
        db.refresh(binding)
        invalidate_model_cache(db)
        manager.broadcast_sync({"type": "bindings_updated"})
        return binding
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=400, detail="A secrets binding with this alias already exists.")
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Database error: {e}")


@bindings_management_router.delete("/secrets-bindings/{binding_id}", response_model=Dict[str, str])
async def delete_secrets_binding(
    binding_id: int,
    current_admin: UserAuthDetails = Depends(get_current_admin_user),
    db: Session = Depends(get_db)
):
    binding_to_delete = db.query(DBSecretsBinding).filter(DBSecretsBinding.id == binding_id).first()
    if not binding_to_delete:
        raise HTTPException(status_code=404, detail="Secrets Binding not found.")

    try:
        db.delete(binding_to_delete)
        db.commit()
        invalidate_model_cache(db)
        manager.broadcast_sync({"type": "bindings_updated"})
        return {"message": "Secrets Binding deleted successfully."}
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Database error: {e}")


@bindings_management_router.post("/secrets-bindings/{binding_id}/execute_command", response_model=TaskInfo, status_code=202)
async def execute_secrets_binding_command(
    binding_id: int,
    payload: BindingCommandRequest,
    current_admin: UserAuthDetails = Depends(get_current_admin_user),
    db: Session = Depends(get_db)
):
    """Run a secret-backend command (unlock / lock / list_profiles / test_profile / rotate_key)."""
    binding = db.query(DBSecretsBinding).filter(DBSecretsBinding.id == binding_id).first()
    if not binding:
        raise HTTPException(status_code=404, detail="Secrets Binding not found.")

    binding_data = {
        "id": binding.id,
        "name": binding.name,
        "alias": binding.alias,
        "config": binding.config,
        "default_model_name": binding.default_model_name,
        "model_aliases": binding.model_aliases
    }
    task = task_manager.submit_task(
        name=f"Execute {payload.command_name} on {binding.alias}",
        target=_execute_binding_command_task,
        args=("secrets", binding_data, payload.command_name, payload.parameters, current_admin.username, payload.profile_alias, payload.profile),
        description=f"Executing {payload.command_name} on secrets binding {binding.alias}",
        owner_username=current_admin.username
    )
    return task


@bindings_management_router.post("/secrets-bindings/{binding_id}/resolve_command_param", response_model=Dict[str, Any])
async def resolve_secrets_command_param(
    binding_id: int,
    payload: Dict[str, Any],
    current_admin: UserAuthDetails = Depends(get_current_admin_user),
    db: Session = Depends(get_db)
):
    """Resolve dynamic ``options_from``/``default_from`` for a secrets command parameter."""
    binding = db.query(DBSecretsBinding).filter(DBSecretsBinding.id == binding_id).first()
    if not binding:
        raise HTTPException(status_code=404, detail="Secrets Binding not found.")
    binding_data = {
        "id": binding.id, "name": binding.name, "alias": binding.alias,
        "config": binding.config, "default_model_name": binding.default_model_name,
        "model_aliases": binding.model_aliases,
    }
    return _resolve_command_parameter_safe(binding_data, "secrets", payload)


def _secrets_aliases_of(binding: DBSecretsBinding) -> Dict[str, Any]:
    """Return the binding's ``model_aliases`` map as a real dict (never None)."""
    aliases = binding.model_aliases
    if isinstance(aliases, str):
        try:
            aliases = json.loads(aliases)
        except Exception:
            aliases = {}
    return dict(aliases) if isinstance(aliases, dict) else {}


@bindings_management_router.get("/secrets-bindings/{binding_id}/models", response_model=List[BindingModel])
async def get_secrets_binding_models(
    binding_id: int,
    current_admin: UserAuthDetails = Depends(get_current_admin_user),
    db: Session = Depends(get_db)
):
    """List the secret profiles of a secrets binding.

    A secret provider exposes no engine model list: its "models" are the named
    profiles (MCP secret matrices) stored in ``model_aliases``. Returning them
    in the canonical ``BindingModel`` shape keeps the admin profile grid uniform
    across modalities.
    """
    binding = db.query(DBSecretsBinding).filter(DBSecretsBinding.id == binding_id).first()
    if not binding:
        raise HTTPException(status_code=404, detail="Secrets Binding not found.")

    models: List[BindingModel] = []
    for name, entry in _secrets_aliases_of(binding).items():
        if not name:
            continue
        models.append(
            BindingModel(
                original_model_name=name,
                alias=_format_model_alias_dict(entry) or None,
            )
        )
    return models


@bindings_management_router.put("/secrets-bindings/{binding_id}/alias", response_model=SecretsBindingPublicAdmin)
async def update_secrets_model_alias(
    binding_id: int,
    payload: SecretsProfileAliasUpdate,
    current_admin: UserAuthDetails = Depends(get_current_admin_user),
    db: Session = Depends(get_db)
):
    """Create/update a secret profile (a named MCP secret matrix) on a secrets binding.

    Unlike model profiles there is no engine model to load: the profile is an
    arbitrary dict (``backend_hint``, ``mcp_matrix``, ``extra``, ...). ``alias``
    is therefore stored verbatim, and the dict key is the profile's identity.
    """
    binding = db.query(DBSecretsBinding).filter(DBSecretsBinding.id == binding_id).first()
    if not binding:
        raise HTTPException(status_code=404, detail="Secrets Binding not found.")

    aliases = _secrets_aliases_of(binding)
    target_key = payload.new_model_name or payload.original_model_name
    if not target_key:
        raise HTTPException(status_code=400, detail="A profile name is required.")

    alias_dict = dict(payload.alias or {})
    alias_dict["binding_profile_name"] = binding.alias
    # One profile identity: the dict key is also its display title/name mirror.
    if not alias_dict.get("title"):
        alias_dict["title"] = target_key
    if not alias_dict.get("name"):
        alias_dict["name"] = target_key

    # Write the new entry FIRST, then prune the old key only on a genuine rename.
    aliases[target_key] = alias_dict
    if (
        payload.new_model_name
        and payload.new_model_name != payload.original_model_name
        and payload.original_model_name in aliases
    ):
        del aliases[payload.original_model_name]

    binding.model_aliases = aliases
    flag_modified(binding, "model_aliases")
    db.commit()
    db.refresh(binding)
    invalidate_model_cache(db)
    manager.broadcast_sync({"type": "bindings_updated"})
    return binding


@bindings_management_router.delete("/secrets-bindings/{binding_id}/alias", response_model=SecretsBindingPublicAdmin)
async def delete_secrets_model_alias(
    binding_id: int,
    payload: ModelAliasDelete,
    current_admin: UserAuthDetails = Depends(get_current_admin_user),
    db: Session = Depends(get_db)
):
    binding = db.query(DBSecretsBinding).filter(DBSecretsBinding.id == binding_id).first()
    if not binding:
        raise HTTPException(status_code=404, detail="Secrets Binding not found.")

    aliases = _secrets_aliases_of(binding)
    if payload.original_model_name in aliases:
        del aliases[payload.original_model_name]
        binding.model_aliases = aliases
        flag_modified(binding, "model_aliases")
    db.commit()
    db.refresh(binding)
    invalidate_model_cache(db)
    manager.broadcast_sync({"type": "bindings_updated"})
    return binding