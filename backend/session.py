# backend/session.py
import os
import json
import socket
import time
import hashlib
import traceback
import datetime
import threading
import asyncio
from pathlib import Path
from typing import Dict, Optional, Any, cast, Callable, Tuple
from urllib.parse import urlparse

from fastapi import HTTPException, Depends, status
from sqlalchemy.orm import Session, joinedload, object_session
from werkzeug.utils import secure_filename
from ascii_colors import trace_exception, ASCIIColors

from backend.db import get_db
from backend.db.models.user import User as DBUser
from backend.db.models.service import MCP as DBMCP, App as DBApp
from backend.db.models.datastore import DataStore as DBDataStore, SharedDataStoreLink as DBSharedDataStoreLink
from backend.db.models.personality import Personality as DBPersonality
from backend.db.models.config import (
    GlobalConfig, LLMBinding as DBLLMBinding, TTIBinding as DBTTIBinding,
    TTSBinding as DBTTSBinding, STTBinding as DBSTTBinding,
    TTVBinding as DBTTVBinding, TTMBinding as DBTTMBinding,
    SecretsBinding as DBSecretsBinding
)
from lollms_client import LollmsClient
from backend.models.user import UserAuthDetails
from backend.models.auth import TokenData
from backend.security import oauth2_scheme, decode_main_access_token
from backend.config import (
    APP_DATA_DIR,
    SAFE_STORE_DEFAULTS,
    USERS_DIR_NAME,
    TEMP_UPLOADS_DIR_NAME,
    DISCUSSION_ASSETS_DIR_NAME,
    DM_ASSETS_DIR_NAME,
    DATASTORES_DIR_NAME,
    VOICES_DIR_NAME,
    IMAGES_DIR_NAME,
    NOTEBOOK_ASSETS_DIR_NAME,
    FLOW_ARTEFACTS_DIR_NAME,
)
from backend.settings import settings
from backend.security import create_access_token
from backend.resource_coordination import (
    request_capacity as _coord_request_capacity,
    mark_used as _coord_mark_used,
)

try:
    import safe_store
except ImportError:
    safe_store = None

# Global In-Memory Session Cache
user_sessions: Dict[str, Dict[str, Any]] = {}

# Authentication Cache to prevent DB bombardment during request bursts
_token_user_cache: Dict[str, tuple] = {}
_token_cache_lock = threading.Lock()
# A boot burst fires ~20 authenticated requests within one second. With a 10 s
# TTL every one of them missed the cache at once and ran its own `db.query` +
# `db.commit()` (activity stamp) — serialising on SQLite's single writer and
# stalling the whole server for seconds. 60 s keeps the cache warm across the
# burst while the password-change check below still runs on every hit.
TOKEN_CACHE_TTL = 60  # seconds

# In-process backstop so concurrent requests for the same user never all try
# to write `last_activity_at` (which contends for the SQLite write lock).
_last_activity_write: Dict[str, float] = {}
_last_activity_lock = threading.Lock()
ACTIVITY_WRITE_INTERVAL_SECONDS = 300

# Short-TTL cache for the Universal Model Profile resolver.
#
# `get_current_active_user` runs `get_universal_model_profile(db, model)` on
# EVERY authenticated request, and that resolver queries all active bindings
# and JSON-decodes their `model_aliases`. On a single-worker server a boot
# burst of ~25 requests therefore did 25 binding queries (plus a small
# `last_activity_at` write each) before anything could render — which is what
# made every page feel slow. Profiles change only through admin actions, so a
# few seconds of cache is plenty and the resolver stays authoritative.
_profile_cache: Dict[Tuple[str, str], tuple] = {}
_profile_cache_lock = threading.Lock()
PROFILE_CACHE_TTL = 15  # seconds


# --------------------------------------------------------------------------- #
# Global Client Registry (prevents file descriptor exhaustion)
#
# Rules:
#   * _registry_lock guards the dicts ONLY. It is never held while a client is built.
#   * Slow construction is serialised per registry key by a dedicated build lock,
#     with a timeout, so one slow model load can never freeze every request.
#   * MCP bearer tokens are masked out of the key, otherwise every rebuild
#     creates a new key and a new client.
#   * Entries expire. Failed (degraded) clients expire quickly so a broken binding
#     is retried after a cooldown rather than on every request.
# --------------------------------------------------------------------------- #
BUILD_WAIT_TIMEOUT = 15      # seconds a non-builder request waits before 503 fast-fail
FAILURE_COOLDOWN = 60        # seconds a degraded client is reused before a retry
REGISTRY_MAX_AGE = 1800      # seconds; keep below the MCP access token lifetime
MCP_FAILURE_COOLDOWN = 120   # seconds to skip an MCP server whose handshake recently failed
MCP_PROBE_TIMEOUT = 2        # seconds; hard budget for the TCP liveness pre-check

_global_client_registry: Dict[str, LollmsClient] = {}
_registry_expiry: Dict[str, float] = {}
_registry_build_locks: Dict[str, threading.Lock] = {}
_registry_lock = threading.RLock()

def _registry_key(payload: Dict[str, Any]) -> str:
    """Hash a client payload into a registry cache key.

    Two kinds of value must never be hashed verbatim (nor leak through a
    printed key): MCP bearer tokens, and the *resolved* credentials inside
    ``host_tool_configs``. Credential-shaped fields (``*_key`` / ``*_secret`` /
    ``*_token`` / ``*_password`` / ``apikey``) are replaced by a short digest of
    their value, so a credential rotation still invalidates the cache entry
    without the raw value ever entering the key material.
    """
    _SECRET_SUFFIXES = ("_key", "_secret", "_token", "_password", "apikey", "api_key")

    def _is_secret_key(k: Any) -> bool:
        name = str(k).lower()
        return any(name.endswith(s) for s in _SECRET_SUFFIXES) or name == "token"

    def mask(o):
        if isinstance(o, dict):
            out = {}
            for k, v in o.items():
                if _is_secret_key(k) and isinstance(v, str):
                    out[k] = hashlib.sha1(v.encode()).hexdigest()[:12]
                else:
                    out[k] = mask(v)
            return out
        if isinstance(o, list):
            return [mask(i) for i in o]
        return o
    return hashlib.sha1(json.dumps(mask(payload), sort_keys=True, default=str).encode()).hexdigest()

def _registry_get(key: str) -> Optional[LollmsClient]:
    with _registry_lock:
        lc = _global_client_registry.get(key)
        if lc is None:
            return None
        if time.monotonic() > _registry_expiry.get(key, float("inf")):
            _global_client_registry.pop(key, None)
            _registry_expiry.pop(key, None)
            return None
        return lc

def _registry_put(key: str, lc: LollmsClient, ttl: float = REGISTRY_MAX_AGE) -> None:
    with _registry_lock:
        _global_client_registry[key] = lc
        _registry_expiry[key] = time.monotonic() + ttl

def _registry_build_lock(key: str) -> threading.Lock:
    with _registry_lock:
        return _registry_build_locks.setdefault(key, threading.Lock())

def _registry_clear() -> None:
    with _registry_lock:
        _global_client_registry.clear()
        _registry_expiry.clear()

def _apply_runtime(lc: LollmsClient, runtime: Dict[str, Any]) -> None:
    """Push per-request reasoning settings onto a (possibly cached) client and its binding."""
    llm = getattr(lc, "llm", None)
    for k, v in runtime.items():
        setattr(lc, k, v)
        if llm:
            setattr(llm, k, v)

def _apply_tenant_context(lc: LollmsClient, username: str) -> None:
    """Attach a verified tenant context to *lc* for the current request.

    Host contract (lollms_client MULTI_USER_ARCHITECTURE §5.2): the tenant id
    MUST come from an authority-validated identity — never from a request
    body. `username` here is the verified session/token principal (resolved by
    `get_current_db_user_from_token` / `get_current_active_user`), so the
    provenance tag is the session JWT.

    The tenant context lives in a single slot on the client object; because
    `build_lollms_client_from_params` tenant-scopes the registry key whenever a
    secret modality is configured, each user owns their own client instance and
    this slot is never shared across users.
    """
    setter = getattr(lc, "set_tenant_context", None)
    if not callable(setter):
        return
    try:
        setter(tenant_id=str(username), verified_by="session:jwt", ttl_seconds=300)
    except Exception as err:
        ASCIIColors.warning(f"[secrets] set_tenant_context failed for '{username}': {err}")


def _configure_client(lc: LollmsClient, ctx: int, runtime: Dict[str, Any]) -> None:
    llm = getattr(lc, "llm", None)
    # Normalise the context window to a positive int so a null/zero/string
    # value can never silently disable the forced window (the engine would
    # then fall back to its own default, e.g. llama-server's 4096).
    try:
        safe_ctx = int(ctx)
    except (ValueError, TypeError):
        safe_ctx = 0
    if llm and safe_ctx > 1:
        setter = getattr(llm, "set_forced_ctx_size", None)
        if callable(setter):
            try:
                setter(safe_ctx)
            except Exception as ctx_err:
                # Do NOT swallow: a failed ctx push (e.g. the llama-server
                # restart could not complete) leaves the engine on its old
                # window and is the exact cause of "exceeds context size"
                # 400s. Surface it so it is diagnosable.
                ASCIIColors.warning(
                    f"[ctx] set_forced_ctx_size({safe_ctx}) failed on "
                    f"{type(llm).__name__}: {ctx_err} — the running engine may "
                    f"still use a smaller context window."
                )
        for attr in ("forced_context_size", "ctx_size", "n_ctx"):
            if hasattr(llm, attr):
                try:
                    setattr(llm, attr, safe_ctx)
                except Exception:
                    pass
    _apply_runtime(lc, runtime)

def reset_client_state(lc: Optional[LollmsClient]) -> None:
    """
    Arms a clean, uncancelled generation state on a LollmsClient and its underlying binding.
    Must be called before any generation and after successful completion.
    """
    if lc is None:
        return
    try:
        lc.cancel_generation = False
        if hasattr(lc, 'llm') and lc.llm is not None:
            llm = lc.llm
            if hasattr(llm, 'reset_cancel') and callable(llm.reset_cancel):
                try:
                    llm.reset_cancel()
                except Exception:
                    pass
            if hasattr(llm, '_cancel_event') and llm._cancel_event is not None:
                try:
                    llm._cancel_event.clear()
                except Exception:
                    pass
            if hasattr(llm, 'cancelled'):
                try:
                    llm.cancelled = False
                except Exception:
                    pass
    except Exception as e:
        ASCIIColors.warning(f"Error resetting client generation state: {e}")

def cancel_client_generation(lc: Optional[LollmsClient]) -> None:
    """
    Signals cooperative and socket-level cancellation to LollmsClient and its underlying binding.
    Closes active response streams to immediately free inference slots on the generation server.
    """
    if lc is None:
        return
    try:
        lc.cancel_generation = True
        if hasattr(lc, 'llm') and lc.llm is not None:
            llm = lc.llm
            if hasattr(llm, 'cancel') and callable(llm.cancel):
                try:
                    llm.cancel()
                except Exception as e:
                    ASCIIColors.warning(f"Error calling llm.cancel(): {e}")
            if hasattr(llm, '_cancel_event') and llm._cancel_event is not None:
                try:
                    llm._cancel_event.set()
                except Exception:
                    pass
            if hasattr(llm, 'cancelled'):
                try:
                    llm.cancelled = True
                except Exception:
                    pass
            if hasattr(llm, 'current_response') and llm.current_response is not None:
                try:
                    llm.current_response.close()
                except Exception:
                    pass
    except Exception as e:
        ASCIIColors.warning(f"Error cancelling client generation: {e}")

def evict_client_from_registry(client: Optional[LollmsClient] = None, username: Optional[str] = None) -> None:
    """
    Evicts a poisoned or disconnected LollmsClient instance from the global cache,
    forcing the next request to construct a fresh connection pool to the generation server.
    """
    with _registry_lock:
        if client is not None:
            keys_to_remove = [k for k, v in _global_client_registry.items() if v is client]
            for k in keys_to_remove:
                _global_client_registry.pop(k, None)
                _registry_expiry.pop(k, None)
        else:
            _registry_clear()

    if username and username in user_sessions:
        user_sessions[username].pop("lollms_clients_cache", None)

# Locks to prevent race conditions during concurrent requests
_session_init_lock = threading.Lock()
_client_build_locks: Dict[str, threading.Lock] = {}
_client_build_locks_lock = threading.Lock()

def ensure_bool(value, default=False):
    if isinstance(value, bool):
        return value
    elif isinstance(value, str):
        try:
            return value.lower() in ("true", "yes", "1")
        except Exception:
            return default
    else:
        return default

def is_sentence_transformer_vectorizer(name: Optional[str], config: Optional[Dict[str, Any]] = None) -> bool:
    """Checks if a vectorizer name or config represents a Sentence-Transformers model."""
    if name:
        n = str(name).lower().strip()
        if n in ["st", "sentence_transformer", "sentence_transformers", "sentense_transformer", "sentense_transformers"]:
            return True
        if n.startswith("st:") or n.startswith("st_"):
            return True
        if "sentence_transformer" in n or "sentense_transformer" in n:
            return True
    if config and isinstance(config, dict):
        vec = config.get("vectorizer_name") or config.get("vectorizer")
        if vec and is_sentence_transformer_vectorizer(vec):
            return True
    return False

def get_user_by_username(db: Session, username: str) -> Optional[DBUser]:
    return db.query(DBUser).filter(DBUser.username == username).first()

def get_current_db_user_from_token(
    token: str = Depends(oauth2_scheme), 
    db: Session = Depends(get_db)
) -> DBUser:
    now = datetime.datetime.now(datetime.timezone.utc)

    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )

    payload = decode_main_access_token(token)
    if payload is None:
        raise credentials_exception

    # An app-scoped capability token (minted for an Apps Studio document) is
    # NOT a session credential: it may only be used against the app-facing
    # asset/data/powers routes, never to drive a normal authenticated API call.
    from backend.security import is_app_scoped_payload
    if is_app_scoped_payload(payload):
        raise credentials_exception

    username: str = payload.get("sub")
    if username is None:
        raise credentials_exception

    with _token_cache_lock:
        if token in _token_user_cache:
            cached_user, expiry = _token_user_cache[token]
            if now < expiry:
                merged_user = db.merge(cached_user, load=False)
                token_iat = payload.get("iat")
                pwd_changed = merged_user.password_changed_at
                if pwd_changed and token_iat is not None:
                    pwd_changed_ts = pwd_changed.replace(tzinfo=datetime.timezone.utc).timestamp() if pwd_changed.tzinfo is None else pwd_changed.timestamp()
                    if (token_iat + 1) < pwd_changed_ts:
                        del _token_user_cache[token]
                        raise credentials_exception
                return merged_user
            else:
                del _token_user_cache[token]

    try:
        user = db.query(DBUser).filter(DBUser.username == username).first()
        if user is None:
            raise credentials_exception

        # Service principals (mesh / agent) are API-only. A JWT is never a
        # valid credential for them — they must authenticate through the
        # OpenAI-compatible surface with an API key. This blocks any attempt
        # to use a service account as an interactive WebUI session.
        from backend.account_types import is_interactive

        if not is_interactive(getattr(user, "account_type", "human")):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Service accounts cannot authenticate interactively. Use an API key.",
            )

        token_iat = payload.get("iat")
        if user.password_changed_at is not None and token_iat is not None:
            pwd_changed = user.password_changed_at
            pwd_changed_ts = pwd_changed.replace(tzinfo=datetime.timezone.utc).timestamp() if pwd_changed.tzinfo is None else pwd_changed.timestamp()
            if (token_iat + 1) < pwd_changed_ts:
                raise credentials_exception

        # `last_activity_at` is analytics, not security: write it at most once per
        # ACTIVITY_WRITE_INTERVAL_SECONDS per user, and never hold the SQLite write
        # lock for a burst of concurrent requests from the same session.
        try:
            last_act = user.last_activity_at
            last_activity_aware = None
            if isinstance(last_act, datetime.datetime):
                last_activity_aware = (
                    last_act.replace(tzinfo=datetime.timezone.utc)
                    if last_act.tzinfo is None else last_act
                )
            now_ts = now.timestamp()
            should_write = False
            # Claim the write slot atomically: a boot burst sends ~16 requests
            # within one second and every one of them misses the token cache, so
            # without this lock all 16 would try to commit (and serialise on the
            # SQLite single writer). Only the first winner writes.
            with _last_activity_lock:
                last_written = _last_activity_write.get(username)
                recently_written = (
                    last_written is not None
                    and (now_ts - last_written) < ACTIVITY_WRITE_INTERVAL_SECONDS
                )
                if not recently_written and (
                    last_activity_aware is None
                    or (now - last_activity_aware) > datetime.timedelta(
                        seconds=ACTIVITY_WRITE_INTERVAL_SECONDS
                    )
                ):
                    _last_activity_write[username] = now_ts
                    should_write = True
            if should_write:
                user.last_activity_at = now
                db.commit()
        except Exception:
            db.rollback()

        with _token_cache_lock:
            _token_user_cache[token] = (user, now + datetime.timedelta(seconds=TOKEN_CACHE_TTL))
            if len(_token_user_cache) > 1000:
                _token_user_cache.clear()

        return user

    except HTTPException:
        raise
    except Exception as e:
        trace_exception(e)
        raise credentials_exception

def get_current_active_user(db_user: DBUser = Depends(get_current_db_user_from_token)) -> UserAuthDetails:
    if not db_user.is_active:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="User account is inactive.")

    is_maintenance = settings.get("maintenance_mode", False)
    if is_maintenance and not db_user.is_admin:
        msg = settings.get("maintenance_message", "System under maintenance.")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=msg
        )

    username = db_user.username
    db = object_session(db_user)
    db_was_created = False
    if not db:
        db = next(get_db())
        db_user = db.merge(db_user)
        db_was_created = True

    try:
        if username not in user_sessions:
            with _session_init_lock:
                if username not in user_sessions:
                    session_llm_params = {
                        "temperature": db_user.llm_temperature,
                        "top_k": db_user.llm_top_k, "top_p": db_user.llm_top_p,
                        "repeat_penalty": db_user.llm_repeat_penalty, "repeat_last_n": db_user.llm_repeat_last_n,
                        "put_thoughts_in_context": db_user.put_thoughts_in_context
                    }
                    user_sessions[username] = {
                        "safe_store_instances": {}, "discussions": {},
                        "active_vectorizer": db_user.safe_store_vectorizer or SAFE_STORE_DEFAULTS.get("global_default_vectorizer"),
                        "lollms_model_name": db_user.lollms_model_name,
                        "llm_params": {k: v for k, v in session_llm_params.items() if v is not None},
                        # `active_personality_id` is legacy (DBPersonality is deprecated).
                        # Handbag-based active state lives in UserPersonalityPreference
                        # and is exposed via GET /api/personalities/preference.
                        "active_personality_id": None,
                    }

        user_model_full = db_user.lollms_model_name

        force_model_mode = settings.get("force_model_mode", "disabled")
        forced_model = settings.get("force_model_name")
        if force_model_mode == "force_always" and forced_model:
            user_model_full = forced_model

        session = user_sessions.setdefault(username, {
            "safe_store_instances": {}, "discussions": {},
            "active_vectorizer": db_user.safe_store_vectorizer or SAFE_STORE_DEFAULTS.get("global_default_vectorizer"),
            "lollms_model_name": db_user.lollms_model_name,
            "llm_params": {},
            # Legacy field: real handbag preference is served by /api/personalities/preference.
            "active_personality_id": None,
        })
        if session.get("lollms_model_name") != user_model_full:
            session["lollms_model_name"] = user_model_full

        llm_settings_overridden = False
        effective_llm_params = {
            "llm_temperature": db_user.llm_temperature,
            "llm_top_k": db_user.llm_top_k,
            "llm_top_p": db_user.llm_top_p,
            "llm_repeat_penalty": db_user.llm_repeat_penalty,
            "llm_repeat_last_n": db_user.llm_repeat_last_n,
            "put_thoughts_in_context": db_user.put_thoughts_in_context,
            "reasoning_activation": db_user.reasoning_activation,
            "reasoning_effort": db_user.reasoning_effort,
            "reasoning_summary": db_user.reasoning_summary
        }

        _, _, prof_info = get_universal_model_profile(db, user_model_full, modality="llm")
        if prof_info and not prof_info.get('allow_parameters_override', True):
            llm_settings_overridden = True
            param_map = {
                "temperature": "llm_temperature",
                "top_k": "llm_top_k",
                "top_p": "llm_top_p",
                "repeat_penalty": "llm_repeat_penalty",
                "repeat_last_n": "llm_repeat_last_n",
                "reasoning_activation": "reasoning_activation",
                "reasoning_effort": "reasoning_effort",
                "reasoning_summary": "reasoning_summary"
            }
            for alias_key, user_key in param_map.items():
                if alias_key in prof_info and prof_info[alias_key] is not None:
                    effective_llm_params[user_key] = prof_info[alias_key]

        # Never build or load a client on the authentication path: it is slow, takes locks,
        # and runs on every request. The name is cached in the session when a client is built.
        ai_name_for_user = user_sessions.get(username, {}).get("ai_name", "assistant")
        
        is_api_service_enabled = ensure_bool(settings.get("openai_api_service_enabled", False), False)
        is_api_require_key = ensure_bool(settings.get("openai_api_require_key", True), True)
        is_ollama_service_enabled = ensure_bool(settings.get("ollama_service_enabled", False), False)
        is_ollama_require_key = ensure_bool(settings.get("ollama_require_key", True), True)
        latex_builder_enabled = ensure_bool(settings.get("latex_builder_enabled", False), False)
        allow_user_chunking_config = ensure_bool(settings.get("allow_user_chunking_config", True), True)
        default_chunk_size = settings.get("default_chunk_size", 2048)
        default_chunk_overlap = settings.get("default_chunk_overlap", 256)

        force_rag_mode = settings.get("force_rag_settings_mode", "disabled")
        rag_settings_forced = False

        effective_rag_top_k = db_user.rag_top_k
        effective_max_rag_len = db_user.max_rag_len
        effective_rag_n_hops = db_user.rag_n_hops
        effective_rag_min_sim_percent = db_user.rag_min_sim_percent
        effective_rag_use_graph = db_user.rag_use_graph
        effective_rag_graph_response_type = db_user.rag_graph_response_type
        effective_rag_retrieval_mode = db_user.rag_retrieval_mode or "hybrid"
        effective_rag_dense_weight = db_user.rag_dense_weight if db_user.rag_dense_weight is not None else 0.5
        effective_rag_bm25_weight = db_user.rag_bm25_weight if db_user.rag_bm25_weight is not None else 0.5
        effective_rag_graph_weight = db_user.rag_graph_weight if db_user.rag_graph_weight is not None else 0.3
        effective_rag_rrf_k = db_user.rag_rrf_k or 60
        effective_default_rag_chunk_size = db_user.default_rag_chunk_size
        effective_default_rag_chunk_overlap = db_user.default_rag_chunk_overlap
        user_sess = user_sessions.setdefault(username, {
            "safe_store_instances": {}, "discussions": {},
            "active_vectorizer": db_user.safe_store_vectorizer or SAFE_STORE_DEFAULTS.get("global_default_vectorizer"),
            "lollms_model_name": db_user.lollms_model_name,
            "llm_params": {},
            # Legacy field: real handbag preference is served by /api/personalities/preference.
            "active_personality_id": None,
        })
        effective_safe_store_vectorizer = user_sess.get("active_vectorizer")

        if force_rag_mode == "force_always":
            rag_settings_forced = True
            allow_user_chunking_config = False

            forced_vec = settings.get("force_rag_vectorizer")
            if forced_vec:
                effective_safe_store_vectorizer = forced_vec

            effective_default_rag_chunk_size = settings.get("force_rag_chunk_size", 2048)
            effective_default_rag_chunk_overlap = settings.get("force_rag_chunk_overlap", 256)
            default_chunk_size = effective_default_rag_chunk_size
            default_chunk_overlap = effective_default_rag_chunk_overlap

            effective_rag_top_k = settings.get("force_rag_top_k", 10)
            effective_max_rag_len = settings.get("force_rag_max_rag_len", 80000)
            effective_rag_n_hops = settings.get("force_rag_n_hops", 0)
            effective_rag_min_sim_percent = float(settings.get("force_rag_min_sim_percent", 50.0))
            effective_rag_retrieval_mode = settings.get("force_rag_retrieval_mode", "hybrid")
            effective_rag_dense_weight = float(settings.get("force_rag_dense_weight", 0.5))
            effective_rag_bm25_weight = float(settings.get("force_rag_bm25_weight", 0.5))
            effective_rag_rrf_k = int(settings.get("force_rag_rrf_k", 60))
            effective_rag_use_graph = ensure_bool(settings.get("force_rag_use_graph", False), False)
            effective_rag_graph_response_type = settings.get("force_rag_graph_response_type", "chunks_summary")

        return UserAuthDetails(
            id=db_user.id, username=username, is_admin=db_user.is_admin, is_moderator=(db_user.is_admin or db_user.is_moderator), is_active=db_user.is_active,
            icon=db_user.icon, first_name=db_user.first_name, family_name=db_user.family_name, email=db_user.email,
            birth_date=db_user.birth_date, receive_notification_emails=db_user.receive_notification_emails,
            is_searchable=db_user.is_searchable, first_login_done=db_user.first_login_done,
            data_zone=db_user.data_zone,
            lollms_model_name=db_user.lollms_model_name,
            tti_binding_model_name=db_user.tti_binding_model_name,
            iti_binding_model_name=db_user.iti_binding_model_name,
            tti_models_config=db_user.tti_models_config,
            tts_binding_model_name=db_user.tts_binding_model_name,
            tts_models_config=db_user.tts_models_config,
            stt_binding_model_name=db_user.stt_binding_model_name,
            stt_models_config=db_user.stt_models_config,
            ttv_binding_model_name=db_user.ttv_binding_model_name,
            ttv_models_config=db_user.ttv_models_config,
            safe_store_vectorizer=effective_safe_store_vectorizer,
            active_personality_id=user_sessions.get(username, {}).get("active_personality_id"),
            active_voice_id=db_user.active_voice_id,
            last_discussion_id=db_user.last_discussion_id,
            lollms_client_ai_name=ai_name_for_user,
            **effective_llm_params,
            rag_top_k=effective_rag_top_k, 
            max_rag_len=effective_max_rag_len, 
            rag_n_hops=effective_rag_n_hops,
            rag_min_sim_percent=effective_rag_min_sim_percent, 
            rag_use_graph=effective_rag_use_graph,
            rag_graph_response_type=effective_rag_graph_response_type, 
            rag_retrieval_mode=effective_rag_retrieval_mode,
            rag_dense_weight=effective_rag_dense_weight,
            rag_bm25_weight=effective_rag_bm25_weight,
            rag_graph_weight=effective_rag_graph_weight,
            rag_rrf_k=effective_rag_rrf_k,
            default_rag_chunk_size=effective_default_rag_chunk_size,
            default_rag_chunk_overlap=effective_default_rag_chunk_overlap,
            default_rag_metadata_mode=db_user.default_rag_metadata_mode,
            rag_settings_forced=rag_settings_forced,
            auto_title=db_user.auto_title,
            chat_active=db_user.chat_active, first_page=db_user.first_page,
            ai_response_language=db_user.ai_response_language,
            force_ai_response_language=db_user.force_ai_response_language,
            fun_mode=db_user.fun_mode,
            show_token_counter=db_user.show_token_counter, 
            openai_api_service_enabled=is_api_service_enabled,
            openai_api_require_key=is_api_require_key,
            ollama_service_enabled=is_ollama_service_enabled,
            ollama_require_key=is_ollama_require_key,
            include_memory_date_in_context=db_user.include_memory_date_in_context,
            llm_settings_overridden=llm_settings_overridden,
            tti_model_forced=False,
            iti_model_forced=False,
            latex_builder_enabled=latex_builder_enabled,
            coding_style_constraints=db_user.coding_style_constraints,
            programming_language_preferences=db_user.programming_language_preferences,
            tell_llm_os=db_user.tell_llm_os,
            share_dynamic_info_with_llm=db_user.share_dynamic_info_with_llm,
            message_font_size=db_user.message_font_size,
            allow_user_chunking_config=allow_user_chunking_config,
            default_chunk_size=default_chunk_size,
            default_chunk_overlap=default_chunk_overlap,
            image_studio_prompt=db_user.image_studio_prompt,
            image_studio_negative_prompt=db_user.image_studio_negative_prompt,
            image_studio_image_size=db_user.image_studio_image_size,
            image_studio_n_images=db_user.image_studio_n_images,
            image_studio_seed=db_user.image_studio_seed or -1,
            image_studio_generation_params=db_user.image_studio_generation_params,
            image_generation_enabled=db_user.image_generation_enabled,
            image_generation_system_prompt=db_user.image_generation_system_prompt,
            image_annotation_enabled=db_user.image_annotation_enabled,
            image_editing_enabled=db_user.image_editing_enabled,
            inline_widgets_enabled=db_user.inline_widgets_enabled,
            office_tools_enabled=db_user.office_tools_enabled,
            powerpoint_enabled=db_user.powerpoint_enabled,
            word_enabled=db_user.word_enabled,
            excel_enabled=db_user.excel_enabled,
            activate_generated_images=db_user.activate_generated_images,
            note_generation_enabled=db_user.note_generation_enabled,
            memory_enabled=db_user.memory_enabled,
            auto_memory_enabled=db_user.auto_memory_enabled,
            skills_library_enabled=db_user.skills_library_enabled,
            skills_building_enabled=db_user.skills_building_enabled,
            form_building_enabled=db_user.form_building_enabled,
            preferred_name=db_user.preferred_name,
            user_personal_info=db_user.user_personal_info,
            share_personal_info_with_llm=db_user.share_personal_info_with_llm,
            max_image_width=db_user.max_image_width,
            max_image_height=db_user.max_image_height,
            compress_images=db_user.compress_images,
            image_compression_quality=db_user.image_compression_quality,

            herd_mode_enabled=db_user.herd_mode_enabled,
            herd_participants=db_user.herd_participants or [],
            herd_precode_participants=db_user.herd_precode_participants or [],
            herd_postcode_participants=db_user.herd_postcode_participants or [],
            herd_rounds=db_user.herd_rounds,
            herd_dynamic_mode=db_user.herd_dynamic_mode,
            herd_model_pool=db_user.herd_model_pool or [],
            
            google_api_key=db_user.google_api_key,
            google_cse_id=db_user.google_cse_id,
            web_search_enabled=db_user.web_search_enabled,
            web_search_providers=db_user.web_search_providers or [],
            web_search_deep_analysis=db_user.web_search_deep_analysis,
            street_view_enabled=db_user.street_view_enabled,
            scheduler_enabled=db_user.scheduler_enabled,
            google_drive_enabled=db_user.google_drive_enabled,
            google_calendar_enabled=db_user.google_calendar_enabled,
            google_gmail_enabled=db_user.google_gmail_enabled
        )
    finally:
        if db_was_created:
            db.close()
         
def get_current_admin_user(current_user: UserAuthDetails = Depends(get_current_active_user)) -> UserAuthDetails:
    if not current_user.is_admin:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Administrator privileges required.")
    return current_user

def load_mcps(username: str, active_mcp_names: Optional[list[str]] = None):
    session = user_sessions.get(username)
    is_temp_session = not session
    
    servers_infos = {}
    db_for_mcp = next(get_db())
    try:
        app_mcps = []
        try:
            all_apps = db_for_mcp.query(DBApp).all()
            for app in all_apps:
                if app.app_metadata and isinstance(app.app_metadata, dict) and app.app_metadata.get('item_type') == 'mcp':
                    app_mcps.append(app)
        except Exception:
            pass

        system_mcps = db_for_mcp.query(DBMCP).filter(
            (DBMCP.type == 'system') | (DBMCP.owner_user_id.is_(None)),
            DBMCP.active == True
        ).all()
        
        user_db = db_for_mcp.query(DBUser).filter(DBUser.username == username).first()
        personal_mcps = []
        access_token = None
        
        if user_db:
            if session and not is_temp_session:
                session["access_token"] = create_access_token(data={"sub": user_db.username})
                access_token = session.get("access_token")
            else:
                access_token = create_access_token(data={"sub": user_db.username})
            
            personal_mcps = db_for_mcp.query(DBMCP).filter(
                DBMCP.owner_user_id == user_db.id,
                DBMCP.active == True
            ).all()

        all_active_mcps = app_mcps + system_mcps + personal_mcps

        for mcp in all_active_mcps:
            try:
                if not mcp.url: continue
                if active_mcp_names is not None:
                    mcp_name_clean = mcp.name.strip()
                    mcp_id_clean = str(mcp.id).strip()
                    matched = any(
                        req_name.strip().lower() in [mcp_name_clean.lower(), mcp_id_clean.lower()]
                        for req_name in active_mcp_names
                    )
                    if not matched:
                        continue
                
                mcp_base_url = mcp.url.rstrip('/')
                parsed = urlparse(mcp_base_url)
                
                if mcp_base_url.endswith('/mcp'):
                     mcp_full_url = mcp_base_url
                elif parsed.path and parsed.path != '/':
                     mcp_full_url = mcp_base_url
                else:
                     mcp_full_url = f"{mcp_base_url}/mcp"
                
                server_info = {"server_url": mcp_full_url}
                
                auth_type = getattr(mcp, 'authentication_type', None)
                # ── Reference-based auth (secrets subsystem) ──────────────
                # A row that carries a `secret_ref` / `secret_profile` is
                # resolved at transport time from the active secret-binding
                # profile — the credential never leaves the backend and is
                # never stored on the row. This takes precedence over the
                # legacy literal `authentication_key`.
                secret_ref = getattr(mcp, "secret_ref", None)
                secret_profile = getattr(mcp, "secret_profile", None)
                secret_header = getattr(mcp, "secret_header_name", None)
                if secret_ref or secret_profile:
                    auth_cfg: Dict[str, Any] = {}
                    if auth_type == "bearer":
                        auth_cfg["type"] = "bearer"
                    elif auth_type == "api_key":
                        auth_cfg["type"] = "api_key"
                    elif auth_type:
                        auth_cfg["type"] = auth_type
                    if secret_ref:
                        auth_cfg["secret_ref"] = secret_ref
                    if secret_profile:
                        auth_cfg["profile"] = secret_profile
                    if auth_type == "api_key":
                        auth_cfg["header_name"] = secret_header or "X-API-Key"
                    server_info["auth_config"] = auth_cfg
                elif auth_type == "lollms_chat_auth" and access_token:
                    server_info["auth_config"] = { "type": "bearer", "token": access_token }
                    # Host-minted session JWT (a generated ephemeral token,
                    # not a stored credential) — opt into the inline path.server_info["allow_inline_secret"] = True
                elif auth_type in ("bearer", "api_key") and mcp.authentication_key:


                    # LEGACY ROW: a literal credential was stored on the row by
                    # an older build. The mesh contract requires reference-only
                    # auth (LOLLMS_MESH_ARCHITECTURE §3.2/§7), so migrate the
                    # value into the tenant-scoped secret store now and fall
                    # back to a `secret_ref` — never re-inject it inline.
                    key = mcp.authentication_key
                    header = secret_header or "X-API-Key"
                    if auth_type == "api_key" and key and key.strip().startswith('{'):
                        try:
                            data = json.loads(key)
                            if isinstance(data, dict):
                                parsed_key = data.get("key", "")
                                header = data.get("header_name", header)
                                key = parsed_key or key
                        except Exception as e:
                            print(f"Warning: Failed to parse API key JSON for {mcp.name}: {e}")

                    migrated_ref = None
                    if key and username:
                        try:
                            from backend.secrets_store import store_mcp_credential
                            migrated_ref = store_mcp_credential(
                                db_for_mcp, username, mcp.name, key
                            )
                            # Clear the literal from the row (best-effort).
                            mcp.authentication_key = None
                            if not getattr(mcp, "secret_ref", None):
                                mcp.secret_ref = migrated_ref
                            db_for_mcp.add(mcp)
                            db_for_mcp.commit()
                        except Exception as migrate_err:
                            ASCIIColors.warning(
                                f"[load_mcps] could not migrate legacy credential for "
                                f"'{mcp.name}' into the secret store: {migrate_err}"
                            )
                            migrated_ref = None

                    if migrated_ref:
                        auth_cfg: Dict[str, Any] = {"secret_ref": migrated_ref}
                        if auth_type == "api_key":
                            auth_cfg["header_name"] = header
                        server_info["auth_config"] = auth_cfg
                    else:
                        # Fail closed: no inline credential fallback.
                        ASCIIColors.warning(
                            f"[load_mcps] MCP '{mcp.name}' declares a legacy literal "
                            f"credential that could not be moved into the secret "
                            f"subsystem; skipping it (reference-only auth required)."
                        )
                        continue



                servers_infos[mcp.name] = server_info
                ASCIIColors.info(f"[load_mcps] Active MCP Server connected: {mcp.name} -> {mcp_full_url}")
            except Exception as e:
                trace_exception(e)
    finally:
        db_for_mcp.close()
    return servers_infos

def invalidate_user_mcp_cache(username: str):
    if username in user_sessions:
        session = user_sessions[username]
        if 'tools_cache' in session:
            del session['tools_cache']
        if 'servers_infos' in session:
            del session['servers_infos']
        session.pop("lollms_clients_cache", None)
        # Clear the MCP failure registry so a fixed server is retried immediately
        # after the user edits its settings.
        session.pop("mcp_failures", None)
        print(f"INFO: Fully invalidated MCP caches for user: {username}")

def invalidate_all_user_mcp_caches():
    """Drop the tools cache of every live user session.

    Used when a *server-wide* toolset default changes: each cached LollmsClient
    embeds the resolved tool config, so every session must rebuild.
    """
    for uname in list(user_sessions.keys()):
        invalidate_user_mcp_cache(uname)


def reload_lollms_client_mcp(username: str):
    invalidate_user_mcp_cache(username)

def get_user_lollms_client(
    username: str,
    binding_alias_override: Optional[str] = None,
    model_name_override: Optional[str] = None,
    load_mcp: bool = True,
    servers_infos: Optional[Dict[str, Any]] = None,
    llm_params: Optional[Dict[str, Any]] = None
) -> LollmsClient:
    client = build_lollms_client_from_params(
        username=username,
        binding_alias=binding_alias_override,
        model_name=model_name_override,
        llm_params=llm_params,
        load_mcp=load_mcp,
        servers_infos=servers_infos
    )

    if username in user_sessions:
        sess = user_sessions[username]
        # Cached here so the auth path never has to build a client just to read the AI name.
        sess["ai_name"] = getattr(client, "ai_name", "assistant")

        clients_cache = sess.setdefault("lollms_clients_cache", {})
        params_suffix = f"_{hash(json.dumps(llm_params, sort_keys=True, default=str))}" if llm_params else ""
        cache_key = f"{binding_alias_override or 'default'}_{model_name_override or 'default'}{params_suffix}"
        if not load_mcp:
            cache_key += "_no_mcp"
        if servers_infos:
            cache_key += f"_mcp_{hash(json.dumps(list(servers_infos.keys()), sort_keys=True))}"
        clients_cache[cache_key] = client

    return client

async def async_get_user_lollms_client(
    username: str,
    binding_alias_override: Optional[str] = None,
    model_name_override: Optional[str] = None,
    load_mcp: bool = True,
    servers_infos: Optional[Dict[str, Any]] = None,
    llm_params: Optional[Dict[str, Any]] = None,
) -> LollmsClient:
    """Non-blocking variant of ``get_user_lollms_client``.

    Offloads the entire client-build chain (DB reads, ``LollmsClient(...)``
    construction, MCP probing, build-lock acquisition) to a worker thread
    so the event loop stays free to serve unrelated UI requests.
    """
    return await asyncio.to_thread(
        get_user_lollms_client,
        username=username,
        binding_alias_override=binding_alias_override,
        model_name_override=model_name_override,
        load_mcp=load_mcp,
        servers_infos=servers_infos,
        llm_params=llm_params,
    )

async def async_build_lollms_client_from_params(*args: Any, **kwargs: Any) -> LollmsClient:
    """Non-blocking variant of ``build_lollms_client_from_params``."""
    return await asyncio.to_thread(build_lollms_client_from_params, *args, **kwargs)

# Keys on a stored model profile that describe the PROFILE itself (identity,
# routing, child references) rather than a per-model engine launch knob. When we
# forward the model profile's knobs into the binding constructor's config we must
# NOT leak these structural keys into ``binding_config``.
_PROFILE_STRUCTURAL_KEYS = frozenset({
    "name", "binding_profile_name", "binding_alias", "model_name", "title",
    "description", "icon", "is_default", "is_binding_default", "is_available",
    "is_online", "routing_config", "routing_profile", "vlm_model_profile",
    "selected_model_profiles", "routing_strategy", "allow_parameters_override",
    "original_model_name", "binding_id", "binding_name", "id",
    # The model-name/id aliases used by older module versions.
    "model", "model_id",
    # ── LollmsModelProfile execution-layer capability flags ───────────────
    # These are fields of the model profile dataclass (see lollms_client
    # UNIVERSAL_MODEL_PROFILES §2.2/§2.3/§8.1.3). LollmsClient pushes them
    # onto the live binding at instantiation time; they must NOT be merged
    # into the binding constructor config by `_collect_model_engine_knobs`.
    "vision_enabled", "has_vision", "video_enabled",
    "thinking_enabled", "supported_reasoning_efforts",
    "default_reasoning_effort", "image_token_cost",
    "native_tools_enabled", "glm_image_embedding",
})

# Per-request / runtime user preference keys that are applied dynamically to the
# client (via _apply_runtime / _configure_client) and therefore must not be
# baked into the binding constructor config (they would defeat the registry-key
# de-duplication that lets a user change temperature without rebuilding).
_RUNTIME_OVERRIDE_KEYS = frozenset({
    "temperature", "top_k", "top_p", "repeat_penalty", "repeat_last_n",
    "reasoning_activation", "reasoning_effort", "reasoning_summary",
    "put_thoughts_in_context", "ctx_size", "forced_context_size",
    "max_output_tokens", "think", "thinking", "thinking_effort",
})


def _collect_model_engine_knobs(profile: Dict[str, Any]) -> Dict[str, Any]:
    """Return the per-model engine launch knobs carried by a model profile.

    Everything on the profile that is neither a structural/metadata key nor a
    runtime (per-request) override is treated as a per-model binding knob (the
    binding's ``model_input_parameters`` such as ``n_gpu_layers``, ``flash_attn``,
    ``n_threads``, ``main_gpu``, ``multimodal``, ``reasoning``, ...). These are
    the values LollmsClient cannot receive via ``LollmsModelProfile`` (whose
    dataclass has a fixed field set) and must therefore travel on the binding
    constructor config.
    """
    if not isinstance(profile, dict):
        return {}
    knobs: Dict[str, Any] = {}
    for key, value in profile.items():
        if value is None or key in _PROFILE_STRUCTURAL_KEYS or key in _RUNTIME_OVERRIDE_KEYS:
            continue
        knobs[key] = value
    return knobs


def _stabilize_whisper_stt_config(b_config: Dict[str, Any], binding_name: str) -> None:
    """Keep the whisper STT client and its daemon on the SAME auth token.

    The lollms_client whisper binding reads ``<cache_dir>/whisper_server.token``
    only ONCE at construction and sends it as the bearer token; the daemon, if
    spawned without a token, generates and writes a fresh one. When the token
    file is missing/stale at construction time the client caches an empty key
    while the daemon writes a new one -> permanent 401. Pinning ``cache_dir``
    (app-owned, stable) and ``service_key`` (persisted token) guarantees both
    sides agree regardless of ``lollms_data_folder`` resolution or spawn order.
    """
    if str(binding_name or "").lower() != "whisper":
        return
    cache_dir = APP_DATA_DIR / "stt" / "whisper"
    try:
        cache_dir.mkdir(parents=True, exist_ok=True)
    except Exception:
        return
    b_config["cache_dir"] = str(cache_dir)
    if not str(b_config.get("models_dir") or "").strip():
        # Keep models next to the app-owned cache so a fresh cache_dir does not
        # trigger a redundant re-download of the weights.
        b_config["models_dir"] = str(cache_dir / "models")
    token_file = cache_dir / "whisper_server.token"
    existing_key = str(b_config.get("service_key") or "").strip()
    if existing_key:
        # Honour an explicit key but make sure the daemon can be launched with it.
        if not token_file.exists():
            try:
                token_file.write_text(existing_key, encoding="utf-8")
            except Exception:
                pass
        return
    token = ""
    if token_file.exists():
        try:
            token = token_file.read_text(encoding="utf-8").strip()
        except Exception:
            token = ""
    if not token:
        import secrets
        token = secrets.token_hex(16)
        try:
            token_file.write_text(token, encoding="utf-8")
        except Exception:
            pass
    b_config["service_key"] = token


def _build_universal_profiles_for_modality(
    db: Session,
    binding_model_cls: Any,
    active_binding_alias: Optional[str],
    active_model_name: Optional[str],
    user_overrides: Dict[str, Any],
    forced_ctx_size: Optional[int] = None
) -> Tuple[Dict[str, Any], Dict[str, Any], Optional[str]]:
    """Build two-tier profile dicts for a modality.

    Tier 1 (`binding_profiles`): {alias -> {binding_name, binding_config, is_default}}
    Tier 2 (`model_profiles`):   {name  -> {binding_profile_name, model_name, ..., is_default}}

    Doctrine (UNIVERSAL_MODEL_PROFILES.md §3, §7, §12):
      * exactly one default model profile per modality,
      * every model profile references an existing binding profile,
      * `model_name` lives ONLY on the model profile, never inside binding_config.
    """
    all_bindings = db.query(binding_model_cls).filter(binding_model_cls.is_active == True).all()
    binding_profiles = {}
    model_profiles = {}
    default_model_profile_name = None

    def _matches_active(b_alias: str, p_key: str, p_cfg: dict) -> bool:
        if not active_model_name:
            return False
        m_raw = active_model_name.strip()
        m_low = m_raw.lower()
        if active_binding_alias and active_binding_alias != b_alias:
            if not m_low.startswith(f"{b_alias.lower()}/"):
                return False

        p_title = (p_cfg.get('title') or '').strip().lower()
        p_name = (p_cfg.get('name') or '').strip().lower()
        p_target = (p_cfg.get('model_name') or '').strip().lower()
        p_key_low = p_key.strip().lower()
        namespaced_key = f"{b_alias}/{p_key}".lower()
        namespaced_target = f"{b_alias}/{p_target}".lower() if p_target else ""

        return (
            m_low == p_key_low or
            m_low == namespaced_key or
            m_low == p_title or
            m_low == p_name or
            m_low == p_target or
            m_low == namespaced_target
        )

    # First pass: Build concrete binding profiles & universal model profiles
    for binding in all_bindings:
        b_config = binding.config.copy() if binding.config else {}
        _stabilize_whisper_stt_config(b_config, binding.name)
        is_binding_default = (binding.alias == active_binding_alias)

        binding_profiles[binding.alias] = {
            "binding_name": binding.name,
            "binding_config": b_config,
            "is_default": is_binding_default
        }

        aliases = binding.model_aliases or {}
        if isinstance(aliases, str):
            try: aliases = json.loads(aliases)
            except Exception: aliases = {}
        if not isinstance(aliases, dict):
            aliases = {}

        for orig_name, alias_data in aliases.items():
            if not isinstance(alias_data, dict):
                alias_data = {"title": str(alias_data)}

            cfg = alias_data.get('alias', {}) if 'alias' in alias_data else alias_data
            prof_name = f"{binding.alias}/{orig_name}"
            is_model_default = _matches_active(binding.alias, orig_name, cfg)

            if is_model_default:
                default_model_profile_name = prof_name

            raw_ctx = forced_ctx_size or cfg.get('forced_context_size') or cfg.get('ctx_size') or b_config.get('ctx_size')
            effective_ctx = None
            if raw_ctx is not None:
                try:
                    parsed_ctx = int(raw_ctx)
                    if parsed_ctx > 1:
                        effective_ctx = parsed_ctx
                except (ValueError, TypeError):
                    effective_ctx = None

            target_model = cfg.get('model_name') or orig_name

            # Per-model engine knobs declared by the binding's description.yaml
            # (model_input_parameters — n_gpu_layers, flash_attn, n_threads,
            # batch_size, main_gpu, cache_type_k/v, rope_*, multimodal, ...)
            # live in ``cfg`` just like the structural profile fields. They MUST
            # survive into the model profile so they can be forwarded to the
            # binding constructor (the only channel LollmsClient offers — see the
            # per-model binding-profile synthesis in build_lollms_client_from_params).
            # Without this copy every non-allow-listed knob was silently dropped.
            profile_entry: Dict[str, Any] = {
                k: v for k, v in cfg.items()
                if k not in _PROFILE_STRUCTURAL_KEYS and v is not None
            }
            profile_entry.update({
                "name": orig_name,
                "binding_profile_name": binding.alias,
                "model_name": target_model,
                "title": cfg.get('title') or orig_name,
                "description": cfg.get('description', ''),
                "vision_enabled": cfg.get('vision_enabled', cfg.get('has_vision', False)),
                "has_vision": cfg.get('has_vision', cfg.get('vision_enabled', False)),
                # LollmsModelProfile capability flags (UNIVERSAL_MODEL_PROFILES
                # §2.2-§2.4, §8.1.3). `native_tools_enabled` is advisory — the
                # binding resolves the final value; `thinking_enabled` gates
                # reasoning-effort forwarding; the rest are passed through
                # verbatim (a comma-string for supported_reasoning_efforts is
                # accepted by LollmsClient).
                "video_enabled": cfg.get('video_enabled', False),
                "thinking_enabled": cfg.get('thinking_enabled', False),
                "supported_reasoning_efforts": cfg.get('supported_reasoning_efforts',
                                                       cfg.get('reasoning_efforts')),
                "default_reasoning_effort": cfg.get('default_reasoning_effort'),
                "image_token_cost": cfg.get('image_token_cost', 256),
                "native_tools_enabled": cfg.get('native_tools_enabled',
                                                 cfg.get('native_tools', False)),
                "glm_image_embedding": cfg.get('glm_image_embedding', False),
                "forced_context_size": effective_ctx,
                "ctx_size": effective_ctx,
                "temperature": cfg.get('temperature'),
                "top_k": cfg.get('top_k'),
                "top_p": cfg.get('top_p'),
                "repeat_penalty": cfg.get('repeat_penalty'),
                "repeat_last_n": cfg.get('repeat_last_n'),
                "reasoning_activation": cfg.get('reasoning_activation', False),
                "reasoning_effort": cfg.get('reasoning_effort'),
                "reasoning_summary": cfg.get('reasoning_summary', False),
                "allow_parameters_override": cfg.get('allow_parameters_override', True),
                "icon": cfg.get('icon'),
                # `routing_config` and its legacy alias `routing_profile` (§3.3).
                "routing_config": cfg.get('routing_config',
                                          cfg.get('routing_profile', {
                                              "description": cfg.get('description') or cfg.get('title') or orig_name,
                                              "complexity_tier": 2,
                                              "cost_per_1k_tokens": 0.0,
                                              "avg_latency_ms": 200,
                                              "priority": 1
                                          })),
                "vlm_model_profile": cfg.get('vlm_model_profile'),
                "selected_model_profiles": cfg.get('selected_model_profiles', []),
                "routing_strategy": cfg.get('routing_strategy', 'balanced'),
                "is_default": is_model_default
            })

            if profile_entry["allow_parameters_override"] and user_overrides:
                for k, v in user_overrides.items():
                    profile_entry[k] = v

            # Index under both full ID and short key for seamless lollms_client
            # lookup. The bare-key entry is a shallow copy whose `is_default`
            # is forced False — a single logical default must never be counted
            # twice just because its profile is reachable under two aliases
            # (doctrine §7, single-default invariant).
            model_profiles[prof_name] = profile_entry
            if orig_name not in model_profiles:
                shadow = dict(profile_entry)
                shadow["is_default"] = False
                model_profiles[orig_name] = shadow

    # Second pass: Dynamically assemble Smart Router groups using member profiles
    for binding in all_bindings:
        if (binding.name == 'smart_router' or binding.alias == 'smart_router'):
            aliases = binding.model_aliases or {}
            if isinstance(aliases, str):
                try: aliases = json.loads(aliases)
                except Exception: aliases = {}

            if not aliases:
                aliases = {"auto": {"title": "Auto Smart Router", "routing_strategy": "balanced"}}

            for group_key, group_data in aliases.items():
                if not isinstance(group_data, dict):
                    group_data = {"title": str(group_data)}

                cfg = group_data.get('alias', {}) if 'alias' in group_data else group_data
                selected_profs = cfg.get('selected_model_profiles', [])
                group_strategy = cfg.get('routing_strategy', 'balanced')

                assembled_pool = {}
                for p_id, p_info in model_profiles.items():
                    if p_info.get("binding_profile_name") == binding.alias:
                        continue
                    if not selected_profs or p_id in selected_profs:
                        parent_b = binding_profiles.get(p_info["binding_profile_name"], {})
                        assembled_pool[p_id] = {
                            "binding_name": parent_b.get("binding_name", "openai"),
                            "binding_config": {
                                **(parent_b.get("binding_config", {})),
                                "model_name": p_info["model_name"]
                            },
                            "vision_enabled": p_info.get("vision_enabled", False),
                            "routing_profile": p_info.get("routing_config", {
                                "description": p_info.get("description") or p_info.get("title"),
                                "complexity_tier": 2,
                                "cost_per_1k_tokens": 0.0,
                                "avg_latency_ms": 200,
                                "priority": 1
                            })
                        }

                smart_b_profile_name = f"{binding.alias}_group_{group_key}"
                binding_profiles[smart_b_profile_name] = {
                    "binding_name": "smart_router",
                    "binding_config": {
                        "routing_strategy": group_strategy,
                        "model_profiles": assembled_pool
                    },
                    # A binding profile slot is owned by the primary binding;
                    # router group pseudo-bindings never claim it (§7).
                    "is_default": False,
                }

                prof_full_name = f"{binding.alias}/{group_key}"
                # Strict default: only when the group name is explicitly the
                # active model. Falling back to `active_model_name is None`
                # would collide with the primary non-router default (§7).
                is_group_default = (
                    binding.alias == active_binding_alias
                    and active_model_name is not None
                    and group_key == active_model_name
                )
                if is_group_default:
                    default_model_profile_name = prof_full_name

                router_profile = {
                    "binding_profile_name": smart_b_profile_name,
                    "model_name": group_key,
                    "title": cfg.get('title') or f"Smart Router ({group_key})",
                    "description": cfg.get('description', f"Auto-routing group with {len(assembled_pool)} models"),
                    "vision_enabled": True,
                    "has_vision": True,
                    "forced_context_size": forced_ctx_size or cfg.get('forced_context_size'),
                    "ctx_size": forced_ctx_size or cfg.get('forced_context_size'),
                    "selected_model_profiles": selected_profs,
                    "routing_strategy": group_strategy,
                    "is_default": is_group_default,
                }
                # User overrides must never flip `is_default` on a router group
                # — the primary binding profile owns that slot (§7).
                for ok, ov in user_overrides.items():
                    if ok == "is_default":
                        continue
                    router_profile[ok] = ov
                model_profiles[prof_full_name] = router_profile

    return binding_profiles, model_profiles, default_model_profile_name


def _enforce_single_default_invariant(
    modality: str,
    binding_profiles: Dict[str, Any],
    model_profiles: Dict[str, Any],
) -> None:
    """Repair violations of the single-default invariant (§7) in place.

    IMPORTANT: `_build_universal_profiles_for_modality` intentionally registers
    each model profile under TWO aliases — the namespaced id
    (`"<binding_alias>/<profile_key>"`) and the bare key (`"<profile_key>"`) —
    both pointing at the *same* dict object. Counting dict entries with
    `is_default=True` therefore double-counts a single logical default.
    We de-duplicate by object identity, not by key.

    Any remaining violation (multiple *distinct* default profiles, or a model
    profile referencing an unknown binding profile) is repaired here with a
    warning instead of raising — the doctrine says the host app must keep the
    invariant, not that it must crash on legacy config.
    """
    def _resolve_primary() -> Optional[str]:
        # Prefer a namespaced key ("binding_alias/profile") when available —
        # lollms_client accepts either form on switch.
        for k in model_profiles:
            if "/" in k and model_profiles[k].get("is_default"):
                return k
        for k, v in model_profiles.items():
            if v.get("is_default"):
                return k
        return None

    unique_default_objs: list[Dict[str, Any]] = []
    seen_ids: set[int] = set()
    for cfg in model_profiles.values():
        if not cfg.get("is_default"):
            continue
        if id(cfg) in seen_ids:
            continue
        seen_ids.add(id(cfg))
        unique_default_objs.append(cfg)

    if len(unique_default_objs) > 1:
        keeper = None
        # Prefer the profile whose alias matches the target (i.e. the first
        # namespaced default encountered). Fall back to the first default.
        for k, v in model_profiles.items():
            if v.get("is_default") and "/" in k:
                keeper = v
                break
        if keeper is None:
            keeper = unique_default_objs[0]
        demoted_keys = []
        for k, v in model_profiles.items():
            if v.get("is_default") and v is not keeper:
                v["is_default"] = False
                demoted_keys.append(k)
        ASCIIColors.warning(
            f"[{modality}] doctrine repair — multiple model defaults "
            f"collapsed to one; demoted: {demoted_keys}"
        )

    unique_binding_defaults: list[Dict[str, Any]] = []
    seen_b_ids: set[int] = set()
    for cfg in binding_profiles.values():
        if not cfg.get("is_default"):
            continue
        if id(cfg) in seen_b_ids:
            continue
        seen_b_ids.add(id(cfg))
        unique_binding_defaults.append(cfg)

    if len(unique_binding_defaults) > 1:
        keeper_b = unique_binding_defaults[0]
        demoted_b = []
        for k, v in binding_profiles.items():
            if v.get("is_default") and v is not keeper_b:
                v["is_default"] = False
                demoted_b.append(k)
        ASCIIColors.warning(
            f"[{modality}] doctrine repair — multiple binding defaults "
            f"collapsed to one; demoted: {demoted_b}"
        )

    for model_alias, model_cfg in model_profiles.items():
        binding_ref = model_cfg.get("binding_profile_name")
        if binding_ref and binding_ref not in binding_profiles:
            ASCIIColors.warning(
                f"[{modality}] doctrine repair — model profile '{model_alias}' "
                f"references unknown binding profile '{binding_ref}'"
            )


def _validate_model_profile_graph(
    modality: str,
    binding_profiles: Dict[str, Any],
    model_profiles: Dict[str, Any],
) -> None:
    """Host-contract assertion (UNIVERSAL_MODEL_PROFILES §7), run AFTER repair.

    The specification requires the host to fail fast with ``ValueError`` when,
    for a wired modality, the profile graph is structurally broken:
      * a model profile's ``binding_profile_name`` does not resolve to a
        registered binding profile (dangling foreign key);
      * more than one *distinct* default model profile or binding profile
        remains after the single-default repair has run.

    ``_enforce_single_default_invariant`` already *repairs* the multi-default
    cases (so legacy configs never crash); this pass is the hard gate that
    catches what repair cannot fix — a dangling reference — and any residual
    multi-default (which would indicate the alias-shadowing invariant broke).
    Empty registries are trivially valid (a modality may be unwired).
    """
    if not model_profiles and not binding_profiles:
        return

    def _distinct_defaults(profiles: Dict[str, Any]) -> list:
        seen: set[int] = set()
        defaults = []
        for cfg in profiles.values():
            if not isinstance(cfg, dict) or not cfg.get("is_default"):
                continue
            if id(cfg) in seen:
                continue  # same object registered under two keys — one logical default
            seen.add(id(cfg))
            defaults.append(cfg)
        return defaults

    if len(_distinct_defaults(model_profiles)) > 1:
        raise ValueError(
            f"[{modality}] single-default invariant violated: more than one "
            f"default model profile after repair."
        )
    if len(_distinct_defaults(binding_profiles)) > 1:
        raise ValueError(
            f"[{modality}] single-default invariant violated: more than one "
            f"default binding profile after repair."
        )

    for model_alias, model_cfg in model_profiles.items():
        if not isinstance(model_cfg, dict):
            continue
        binding_ref = model_cfg.get("binding_profile_name")
        if binding_ref and binding_ref not in binding_profiles:
            raise ValueError(
                f"[{modality}] model profile '{model_alias}' references "
                f"unknown binding profile '{binding_ref}'."
            )


def build_lollms_client_from_params(
    username: str, 
    binding_alias: Optional[str] = None, 
    model_name: Optional[str] = None,
    llm_params: Optional[Dict[str, Any]] = None,
    tti_binding_alias: Optional[str] = None,
    tti_model_name: Optional[str] = None,
    tti_params: Optional[Dict[str, Any]] = None,
    tts_binding_alias: Optional[str] = None,
    tts_model_name: Optional[str] = None,
    tts_params: Optional[Dict[str, Any]] = None,
    stt_binding_alias: Optional[str] = None,
    stt_model_name: Optional[str] = None,
    stt_params: Optional[Dict[str, Any]] = None,
    ttv_binding_alias: Optional[str] = None,
    ttv_model_name: Optional[str] = None,
    ttv_params: Optional[Dict[str, Any]] = None,
    ttm_binding_alias: Optional[str] = None,
    ttm_model_name: Optional[str] = None,
    ttm_params: Optional[Dict[str, Any]] = None,
    load_llm: bool = True,
    load_tti: bool = False,
    load_tts: bool = False,
    load_stt: bool = False,
    load_ttv: bool = False,
    load_ttm: bool = False,
    load_mcp: bool = True,
    servers_infos: Optional[Dict[str, Any]] = None,
    callback: Optional[Callable] = None
) -> LollmsClient:
    session = user_sessions.get(username)
    
    if not session:
        session = {
            "safe_store_instances": {},
            "discussions": {},
            "llm_params": {},
        }

    db = next(get_db())
    try:
        user_db = db.query(DBUser).filter(DBUser.username == username).first()
        if not user_db:
             raise HTTPException(status_code=404, detail=f"User '{username}' not found.")
        
        user_saved_params = {
            "temperature": user_db.llm_temperature,
            "top_k": user_db.llm_top_k, "top_p": user_db.llm_top_p,
            "repeat_penalty": user_db.llm_repeat_penalty, "repeat_last_n": user_db.llm_repeat_last_n,
            "put_thoughts_in_context": user_db.put_thoughts_in_context,
            "reasoning_activation": user_db.reasoning_activation,
            "reasoning_effort": user_db.reasoning_effort,
            "reasoning_summary": user_db.reasoning_summary
        }
        user_session_params = session.get("llm_params", {})
        final_user_params = {**{k: v for k, v in user_saved_params.items() if v is not None}, **user_session_params}
        if llm_params:
            final_user_params.update(llm_params)

        force_model_mode = settings.get("force_model_mode", "disabled")
        forced_ctx = None
        if force_model_mode == "force_always":
            forced_ctx = settings.get("force_context_size")
            forced_model = settings.get("force_model_name")
            if forced_model:
                if '/' in forced_model:
                    binding_alias, model_name = forced_model.split('/', 1)
                else:
                    binding_alias, model_name = None, forced_model

        user_model_full = user_db.lollms_model_name or session.get("lollms_model_name") or settings.get("default_lollms_model_name")
        target_binding_alias = binding_alias
        target_model_name = model_name

        if not target_binding_alias and user_model_full:
            if '/' in user_model_full:
                target_binding_alias, target_model_name = user_model_full.split('/', 1)
            else:
                try:
                    resolved_alias, resolved_model = resolve_model_name(db, user_model_full, fallback_to_default=True)
                    target_binding_alias = resolved_alias
                    if not target_model_name:
                        target_model_name = resolved_model
                except Exception:
                    pass

        if not target_binding_alias:
            default_binding = db.query(DBLLMBinding).filter(DBLLMBinding.is_active == True).order_by(DBLLMBinding.id).first()
            if default_binding:
                target_binding_alias = default_binding.alias
                if not target_model_name:
                    target_model_name = default_binding.default_model_name

        llm_binding_profiles, llm_model_profiles, default_llm_prof = _build_universal_profiles_for_modality(
            db=db,
            binding_model_cls=DBLLMBinding,
            active_binding_alias=target_binding_alias,
            active_model_name=target_model_name,
            user_overrides=final_user_params,
            forced_ctx_size=forced_ctx
        )

        tti_binding_profiles, tti_model_profiles, _ = _build_universal_profiles_for_modality(
            db=db,
            binding_model_cls=DBTTIBinding,
            active_binding_alias=tti_binding_alias or (user_db.tti_binding_model_name.split('/')[0] if user_db.tti_binding_model_name and '/' in user_db.tti_binding_model_name else None),
            active_model_name=tti_model_name or (user_db.tti_binding_model_name.split('/', 1)[1] if user_db.tti_binding_model_name and '/' in user_db.tti_binding_model_name else None),
            user_overrides=tti_params or {}
        )

        tts_binding_profiles, tts_model_profiles, _ = _build_universal_profiles_for_modality(
            db=db,
            binding_model_cls=DBTTSBinding,
            active_binding_alias=tts_binding_alias or (user_db.tts_binding_model_name.split('/')[0] if user_db.tts_binding_model_name and '/' in user_db.tts_binding_model_name else None),
            active_model_name=tts_model_name or (user_db.tts_binding_model_name.split('/', 1)[1] if user_db.tts_binding_model_name and '/' in user_db.tts_binding_model_name else None),
            user_overrides=tts_params or {}
        )

        stt_binding_profiles, stt_model_profiles, _ = _build_universal_profiles_for_modality(
            db=db,
            binding_model_cls=DBSTTBinding,
            active_binding_alias=stt_binding_alias or (user_db.stt_binding_model_name.split('/')[0] if user_db.stt_binding_model_name and '/' in user_db.stt_binding_model_name else None),
            active_model_name=stt_model_name or (user_db.stt_binding_model_name.split('/', 1)[1] if user_db.stt_binding_model_name and '/' in user_db.stt_binding_model_name else None),
            user_overrides=stt_params or {}
        )

        ttv_binding_profiles, ttv_model_profiles, _ = _build_universal_profiles_for_modality(
            db=db,
            binding_model_cls=DBTTVBinding,
            active_binding_alias=ttv_binding_alias,
            active_model_name=ttv_model_name,
            user_overrides=ttv_params or {}
        )

        ttm_binding_profiles, ttm_model_profiles, _ = _build_universal_profiles_for_modality(
            db=db,
            binding_model_cls=DBTTMBinding,
            active_binding_alias=ttm_binding_alias,
            active_model_name=ttm_model_name,
            user_overrides=ttm_params or {}
        )

        # 7. Secret-provider modality (lollms_client secret_bindings family).
        # Same two-tier shape as every other modality: the binding profile
        # carries the backend name + config (vault path, keyring service…),
        # the model profile is the named MCP matrix ("prod-mcp", …).
        secret_binding_profiles, secret_model_profiles, _ = _build_universal_profiles_for_modality(
            db=db,
            binding_model_cls=DBSecretsBinding,
            active_binding_alias=None,
            active_model_name=None,
            user_overrides={}
        )

        # 1. Resolve Primary LLM Universal Profile
        # NOTE: `primary_binding` is only used to locate the active profile.
        # Its raw `config` is NEVER merged into a `llm_binding_config` kwarg —
        # the binding profile (`llm_binding_profiles[target_binding_alias]`)
        # already carries those settings (§3, §12).
        primary_binding = db.query(DBLLMBinding).filter(DBLLMBinding.alias == target_binding_alias, DBLLMBinding.is_active == True).first()

        active_prof = None
        if default_llm_prof and default_llm_prof in llm_model_profiles:
            active_prof = llm_model_profiles[default_llm_prof]
        else:
            for p in llm_model_profiles.values():
                if p.get("is_default"):
                    active_prof = p
                    break

        actual_model = (active_prof.get("model_name") if active_prof else None) or target_model_name or (primary_binding.default_model_name if primary_binding else "")

        def _positive_int(value: Any) -> Optional[int]:
            """Parse a positive integer context size or return None."""
            if value is None or value == "":
                return None
            try:
                parsed = int(value)
            except (ValueError, TypeError):
                return None
            return parsed if parsed > 1 else None

        # ── Resolve the effective context window ────────────────────────────
        # PRECEDENCE (highest first):
        #   1. Global god-mode force (`forced_ctx`) — wins over everything.
        #   2. Caller-supplied per-request override (`llm_params`, e.g. the
        #      profile editor / get_active_client). This is the value the admin
        #      just set on the profile; it MUST reach set_forced_ctx_size so the
        #      engine spawns with a matching window.
        #   3. The stored model profile's ctx_size / forced_context_size.
        #   4. The primary binding's raw connection config ctx_size.
        #   5. Hard default.
        #
        # The override (step 2) is resolved HERE, before it is merged into
        # `active_prof` below, so the value passed to _configure_client is the
        # same one the caller asked for — not the stale DB value.
        active_ctx = _positive_int(forced_ctx)

        override_ctx = None
        if not active_ctx and isinstance(llm_params, dict):
            override_ctx = (
                _positive_int(llm_params.get("ctx_size"))
                or _positive_int(llm_params.get("forced_context_size"))
            )
        if not active_ctx and override_ctx:
            active_ctx = override_ctx

        if not active_ctx and active_prof:
            active_ctx = (
                _positive_int(active_prof.get("forced_context_size"))
                or _positive_int(active_prof.get("ctx_size"))
            )
        # Last-resort fallback: read ctx_size from the primary binding's raw
        # connection config. The profile chain is authoritative (§3, §12);
        # this branch only fires when neither a forced value nor a profile
        # carried a ctx_size. `primary_binding` may legitimately be None when
        # the target alias doesn't resolve to an active LLMBinding row.
        if not active_ctx and primary_binding is not None:
            primary_config = primary_binding.config or {}
            if isinstance(primary_config, dict):
                active_ctx = _positive_int(primary_config.get("ctx_size"))
        if not active_ctx:
            active_ctx = 32000

        # The connection tier carries ONLY connection settings. `model_name`,
        # `ctx_size` and `forced_context_size` belong to the model profile
        # (§2.2) — never flattened into binding_config (§9).
        #
        # The active model profile is the single source of execution config.
        # Per-user params that are NOT overridden by a locked model profile
        # are stored on the model profile entry; the binding config keeps the
        # raw DB connection settings untouched.
        # Some bindings (e.g. llama_cpp_server) launch their engine process from
        # the ``ctx_size`` CONSTRUCTOR kwarg and expose NO runtime setter for the
        # context window. For those engines, resolving ``active_ctx`` after the
        # binding was built is too late: the server is already running with its
        # own default (llama-server's 4096), which is the exact cause of the
        # "exceeds the available context size (4096 tokens)" 400.
        #
        # The ONLY channel that reaches the constructor is the binding profile's
        # ``binding_config``. We therefore inject the resolved per-model window
        # there IN-MEMORY (this dict is rebuilt every request and never persisted,
        # so DB connection config stays clean per doctrine §9). Because
        # ``llm_binding_profiles`` is part of the registry key, a ctx change also
        # yields a fresh registry key → a freshly-built engine with the new window.
        # ── Forward per-model engine knobs to the binding constructor ────────
        # LollmsClient builds a binding from ``binding_profile.binding_config``
        # only; the ``LollmsModelProfile`` dataclass has a fixed field set, so
        # the binding's model_input_parameters (n_gpu_layers, flash_attn,
        # n_threads, main_gpu, ...) that live on the model profile would be
        # silently dropped. We therefore synthesize a DISTINCT binding profile
        # per model that carries the connection config PLUS that model's knobs,
        # and point the model profile at it. A distinct key is required because
        # the connection-tier profile is per-alias and shared across every model
        # of the binding — sharing it would make switch_model() load model B
        # with model A's launch knobs.
        if active_prof is not None and target_binding_alias:
            _base_bp = llm_binding_profiles.get(target_binding_alias)
            if isinstance(_base_bp, dict):
                _synth_cfg = dict(_base_bp.get("binding_config") or {})
                # Apply this model's engine knobs (ctx_size / n_ctx are handled
                # separately below so the resolved precedence still wins).
                for _k, _v in _collect_model_engine_knobs(active_prof).items():
                    _synth_cfg[_k] = _v
                _synth_key = f"{target_binding_alias}::model::{active_prof.get('name')}"
                llm_binding_profiles[_synth_key] = {
                    "binding_name": _base_bp.get("binding_name"),
                    "binding_config": _synth_cfg,
                    "is_default": False,
                }
                active_prof["binding_profile_name"] = _synth_key

        if target_binding_alias and active_ctx:
            _bp_ref = active_prof.get("binding_profile_name") if active_prof else target_binding_alias
            _bp = llm_binding_profiles.get(_bp_ref) or llm_binding_profiles.get(target_binding_alias)
            if isinstance(_bp, dict):
                _bp_cfg = _bp.get("binding_config")
                if not isinstance(_bp_cfg, dict):
                    _bp_cfg = {}
                    _bp["binding_config"] = _bp_cfg
                _bp_cfg["ctx_size"] = active_ctx
                _bp_cfg["n_ctx"] = active_ctx

        if active_prof is not None:
            active_prof["model_name"] = actual_model
            active_prof["forced_context_size"] = active_ctx
            active_prof["ctx_size"] = active_ctx
            if not active_prof.get("allow_parameters_override", True):
                # Locked profile: user params are ignored downstream, but the
                # resolved ctx still stands (it came from the profile itself).
                pass
            else:
                for param_k, param_v in final_user_params.items():
                    # ctx_size/forced_context_size were already folded into
                    # `active_ctx` above; skip them so a lower-precedence value
                    # can't silently overwrite the fresh one we resolved.
                    if param_k in ("ctx_size", "forced_context_size"):
                        continue
                    if param_v is not None:
                        active_prof[param_k] = param_v
                if llm_params:
                    for param_k, param_v in llm_params.items():
                        if param_k in ("ctx_size", "forced_context_size"):
                            continue
                        if param_v is not None:
                            active_prof[param_k] = param_v

        # 2. Resolve Primary TTS Binding — only used to identify the profile.
        # No raw config merge: the profile registry carries everything.
        target_tts_alias = tts_binding_alias or (user_db.tts_binding_model_name.split('/')[0] if user_db.tts_binding_model_name and '/' in user_db.tts_binding_model_name else None)
        if not target_tts_alias:
            def_tts_name = settings.get("default_tts_binding_model")
            if def_tts_name and '/' in def_tts_name:
                target_tts_alias = def_tts_name.split('/')[0]
        if not target_tts_alias:
            def_tts_b = db.query(DBTTSBinding).filter(DBTTSBinding.is_active == True).order_by(DBTTSBinding.id).first()
            if def_tts_b:
                target_tts_alias = def_tts_b.alias

        # 3. Resolve Primary TTI Binding (profile only, no config flattening)
        target_tti_alias = tti_binding_alias or (user_db.tti_binding_model_name.split('/')[0] if user_db.tti_binding_model_name and '/' in user_db.tti_binding_model_name else None)
        if not target_tti_alias:
            def_tti_name = settings.get("default_tti_binding_model")
            if def_tti_name and '/' in def_tti_name:
                target_tti_alias = def_tti_name.split('/')[0]
        if not target_tti_alias:
            def_tti_b = db.query(DBTTIBinding).filter(DBTTIBinding.is_active == True).order_by(DBTTIBinding.id).first()
            if def_tti_b:
                target_tti_alias = def_tti_b.alias

        # 4. Resolve Primary STT Binding (profile only)
        target_stt_alias = stt_binding_alias or (user_db.stt_binding_model_name.split('/')[0] if user_db.stt_binding_model_name and '/' in user_db.stt_binding_model_name else None)
        if not target_stt_alias:
            def_stt_name = settings.get("default_stt_binding_model")
            if def_stt_name and '/' in def_stt_name:
                target_stt_alias = def_stt_name.split('/')[0]
        if not target_stt_alias:
            def_stt_b = db.query(DBSTTBinding).filter(DBSTTBinding.is_active == True).order_by(DBSTTBinding.id).first()
            if def_stt_b:
                target_stt_alias = def_stt_b.alias

        # 5. Resolve Primary TTV Binding
        target_ttv_alias = ttv_binding_alias or settings.get("default_ttv_binding_model")
        if target_ttv_alias and '/' in target_ttv_alias:
            target_ttv_alias = target_ttv_alias.split('/')[0]
        if not target_ttv_alias:
            def_ttv_b = db.query(DBTTVBinding).filter(DBTTVBinding.is_active == True).order_by(DBTTVBinding.id).first()
            if def_ttv_b:
                target_ttv_alias = def_ttv_b.alias

        # TTV: profile-only, no config flattening.

        # 6. Resolve Primary TTM Binding
        target_ttm_alias = ttm_binding_alias or settings.get("default_ttm_binding_model")
        if target_ttm_alias and '/' in target_ttm_alias:
            target_ttm_alias = target_ttm_alias.split('/')[0]
        if not target_ttm_alias:
            def_ttm_b = db.query(DBTTMBinding).filter(DBTTMBinding.is_active == True).order_by(DBTTMBinding.id).first()
            if def_ttm_b:
                target_ttm_alias = def_ttm_b.alias

        # TTM: profile-only, no config flattening.

        # ------------------------------------------------------------------ #
        # Universal Two-Tier Profiles (UNIVERSAL_MODEL_PROFILES.md §3, §7, §12)
        #
        # ONLY the profile-registry kwargs are passed to LollmsClient.
        # Legacy per-modality `*_binding_name` / `*_binding_config` kwargs are
        # DELIBERATELY OMITTED — passing them would auto-register a redundant
        # "master" profile, eagerly instantiate the primary binding, and
        # collapse the two tiers into a single flattened config, violating
        # §9 (persistence), §12 (migration) and §1 (laziness).
        #
        # The execution tier (model profiles) carries `model_name`, `ctx_size`,
        # `forced_context_size` and per-model params; the connection tier
        # (binding profiles) carries only connection settings.
        # ------------------------------------------------------------------ #
        client_init_params = {
            "load_llm": load_llm,
            "load_tti": load_tti,
            "load_tts": load_tts,
            "load_stt": load_stt,
            "load_ttv": load_ttv,
            "load_ttm": load_ttm,
            "llm_binding_profiles": llm_binding_profiles,
            "llm_model_profiles": llm_model_profiles,
            "tti_binding_profiles": tti_binding_profiles,
            "tti_model_profiles": tti_model_profiles,
            "tts_binding_profiles": tts_binding_profiles,
            "tts_model_profiles": tts_model_profiles,
            "stt_binding_profiles": stt_binding_profiles,
            "stt_model_profiles": stt_model_profiles,
            "ttv_binding_profiles": ttv_binding_profiles,
            "ttv_model_profiles": ttv_model_profiles,
            "ttm_binding_profiles": ttm_binding_profiles,
            "ttm_model_profiles": ttm_model_profiles,
            "secret_binding_profiles": secret_binding_profiles,
            "secret_model_profiles": secret_model_profiles,
        }

        # ── Multi-user isolation for the secret resolver ──────────────────
        # `LollmsClient._tenant_context` is a single slot on the client
        # object, and the global client registry below is keyed on the model
        # payload (NOT the username) so two users on the same model share
        # one client. With a secret modality active that sharing would let
        # one user's `set_tenant_context()` leak into a concurrent request
        # from another user. Including the verified username in the registry
        # key whenever the secrets modality is configured gives each user
        # their own client object → each tenant context is hermetic.
        # `registry_payload` is derived from `client_init_params`, so we add
        # the discriminator there (it is rebuilt per request and never
        # persisted).
        if secret_binding_profiles or secret_model_profiles:
            client_init_params["_tenant_scope"] = username

        # ── Local-model loading gate (single-owner) ────────────────────────
        # ``uvicorn --workers N`` spawns N interpreters that all import
        # ``main:app``; a per-process ``LollmsClient`` with ``load_stt=True``
        # would spin up N whisper servers and pin ~550MB CUDA per worker.
        # Only ONE process (the owner, elected via a lock file in
        # ``backend.process_role``) is allowed to load *local* bindings;
        # every other worker must reuse the shared server it launched.
        try:
            from backend.process_role import (
                apply_load_gate,
                is_local_server_owner,
            )
        except Exception:  # pragma: no cover - defensive import
            apply_load_gate = None  # type: ignore[assignment]
            is_local_server_owner = None  # type: ignore[assignment]

        if apply_load_gate is not None:
            client_init_params = apply_load_gate(client_init_params)

        # Enforce the single-default invariant per modality (§7) and the
        # binding-reference invariant (§6) at session-init time — fail fast.
        _enforce_single_default_invariant("llm", llm_binding_profiles, llm_model_profiles)
        _enforce_single_default_invariant("tti", tti_binding_profiles, tti_model_profiles)
        _enforce_single_default_invariant("tts", tts_binding_profiles, tts_model_profiles)
        _enforce_single_default_invariant("stt", stt_binding_profiles, stt_model_profiles)
        _enforce_single_default_invariant("ttv", ttv_binding_profiles, ttv_model_profiles)
        _enforce_single_default_invariant("ttm", ttm_binding_profiles, ttm_model_profiles)
        if secret_binding_profiles or secret_model_profiles:
            _enforce_single_default_invariant("secrets", secret_binding_profiles, secret_model_profiles)
        # Hard host-contract gate (§7) AFTER repair: a dangling binding
        # reference or residual multi-default fails fast with ValueError.
        _validate_model_profile_graph("llm", llm_binding_profiles, llm_model_profiles)
        _validate_model_profile_graph("tti", tti_binding_profiles, tti_model_profiles)
        _validate_model_profile_graph("tts", tts_binding_profiles, tts_model_profiles)
        _validate_model_profile_graph("stt", stt_binding_profiles, stt_model_profiles)
        _validate_model_profile_graph("ttv", ttv_binding_profiles, ttv_model_profiles)
        _validate_model_profile_graph("ttm", ttm_binding_profiles, ttm_model_profiles)
        if secret_binding_profiles or secret_model_profiles:
            _validate_model_profile_graph("secrets", secret_binding_profiles, secret_model_profiles)

        attempted_mcp_servers: list[str] = []

        if load_llm and load_mcp:
            if servers_infos is None:
                servers_infos = session.get('servers_infos')
                if servers_infos is None:
                    servers_infos = load_mcps(username)
                    session['servers_infos'] = servers_infos
            if servers_infos:
                # --- MCP resilience guards -------------------------------------
                mcp_failures: Dict[str, float] = session.setdefault("mcp_failures", {})
                now_mono = time.monotonic()

                # Drop expired failure entries so recovered servers are retried.
                for failed_name in [n for n, ts in mcp_failures.items() if now_mono - ts >= MCP_FAILURE_COOLDOWN]:
                    mcp_failures.pop(failed_name, None)

                def _probe_mcp_server(server_name: str, server_url: Optional[str]) -> bool:
                    """Best-effort TCP liveness probe with a hard time budget.

                    Returns True if the server is reachable (or the URL is not
                    probeable), False otherwise. Never raises.
                    """
                    if not server_url:
                        return False
                    try:
                        parsed = urlparse(str(server_url))
                        host = parsed.hostname
                        if not host:
                            return True  # Non-TCP scheme/target: let the client try.
                        port = parsed.port or (443 if parsed.scheme == "https" else 80)
                        with socket.create_connection((host, port), timeout=MCP_PROBE_TIMEOUT):
                            return True
                    except Exception:
                        return False

                servers_list = []
                for name, s_info in servers_infos.items():
                    s_url = s_info.get("server_url") or s_info.get("url")

                    # Skip servers whose handshake recently failed (cooldown).
                    if name in mcp_failures:
                        ASCIIColors.info(f"[MCP] Skipping '{name}': handshake failed recently (cooldown active).")
                        continue

                    # Fast liveness pre-check: converts a long handshake timeout
                    # into a bounded, cheap failure.
                    if not _probe_mcp_server(name, s_url):
                        mcp_failures[name] = time.monotonic()
                        ASCIIColors.warning(f"[MCP] Skipping '{name}': server unreachable at {s_url} (probe failed).")
                        continue

                    s_entry = {
                        "alias": name,
                        "type": "http",
                        "url": s_url,
                        "server_url": s_url
                    }
                    if "auth_config" in s_info:
                        s_entry["auth_config"] = s_info["auth_config"]
                    if s_info.get("allow_inline_secret"):
                        s_entry["allow_inline_secret"] = True
                    servers_list.append(s_entry)
                    attempted_mcp_servers.append(name)

                if servers_list:
                    # Tools modality via the two-tier registry (§3.1, §8.9).
                    # `binding_name="mcp"` stays; the toolset is the model name.
                    client_init_params["tools_binding_profiles"] = {
                        "mcp_main": {
                            "binding_name": "mcp",
                            "binding_config": {
                                "servers": servers_list,
                                "servers_infos": servers_infos,
                            },
                            "is_default": True,
                        }
                    }
                    client_init_params["tools_model_profiles"] = {
                        "mcp_default_toolset": {
                            "binding_profile_name": "mcp_main",
                            "model_name": "default",
                            "is_default": True,
                        }
                    }
                    _enforce_single_default_invariant(
                        "tools",
                        client_init_params["tools_binding_profiles"],
                        client_init_params["tools_model_profiles"],
                    )

        # ── LCP toolsets: host-provided, validated, secret-aware config ──────
        # The LCP binding is added as a *second* tools binding profile when the
        # user has configured at least one toolset. Configuration is per-user:
        # plain values + secret references live in `users.toolset_configs`,
        # credentials are resolved here from the tenant vault.
        try:
            from backend.toolset_config import (
                build_host_tool_configs,
                resolve_effective_store,
            )
            _user_row = db.query(DBUser).filter(DBUser.username == username).first()
            # Effective config = admin server defaults merged with the user's
            # own overrides (user wins field-by-field).
            _stored_toolsets = (
                resolve_effective_store(db, _user_row) if _user_row is not None else {}
            )
            if _stored_toolsets:
                _host_tool_configs, _toolset_warnings = build_host_tool_configs(
                    db, username, _stored_toolsets
                )
                for _w in _toolset_warnings:
                    ASCIIColors.warning(f"[toolsets] {_w}")
                if _host_tool_configs:
                    _tools_bp = client_init_params.setdefault("tools_binding_profiles", {})
                    _tools_mp = client_init_params.setdefault("tools_model_profiles", {})
                    _mcp_exists = "mcp_main" in _tools_bp
                    _tools_bp["lcp_main"] = {
                        "binding_name": "lcp",
                        "binding_config": {
                            # The LCP binding defaults to its own bundled
                            # tools folder when `tools_folders` is omitted.
                            "host_tool_configs": _host_tool_configs,
                        },
                        # Only one default profile is allowed per modality: the
                        # MCP profile keeps priority when it is present.
                        "is_default": not _mcp_exists,
                    }
                    if not _mcp_exists:
                        _tools_mp["lcp_default_toolset"] = {
                            "binding_profile_name": "lcp_main",
                            "model_name": "default",
                            "is_default": True,
                        }
                    _enforce_single_default_invariant(
                        "tools",
                        client_init_params["tools_binding_profiles"],
                        client_init_params["tools_model_profiles"],
                    )
        except Exception as _toolset_err:  # never break engine build on config issues
            ASCIIColors.warning(f"[toolsets] host tool config skipped: {_toolset_err}")

        # ── Resource-coordination pre-capture ───────────────────────────────
        # Record the ENGINE ``binding_name`` of every modality this build is
        # about to lazily load (``load_llm`` / ``load_tti`` / …). Bindings
        # register themselves under that exact name in the lollms_client
        # process-wide ResourceManager, so the *alias* is not the right key.
        # Captured BEFORE ``db.close()`` because we need one lookup per
        # modality; used afterwards for proactive ``ensure_capacity`` calls.
        _pending_load_engines: list[str] = []
        if load_llm and primary_binding is not None and getattr(primary_binding, "name", None):
            _pending_load_engines.append(primary_binding.name)
        if load_tti and target_tti_alias:
            _b = db.query(DBTTIBinding).filter(DBTTIBinding.alias == target_tti_alias).first()
            if _b is not None and getattr(_b, "name", None):
                _pending_load_engines.append(_b.name)
        if load_tts and target_tts_alias:
            _b = db.query(DBTTSBinding).filter(DBTTSBinding.alias == target_tts_alias).first()
            if _b is not None and getattr(_b, "name", None):
                _pending_load_engines.append(_b.name)
        if load_stt and target_stt_alias:
            _b = db.query(DBSTTBinding).filter(DBSTTBinding.alias == target_stt_alias).first()
            if _b is not None and getattr(_b, "name", None):
                _pending_load_engines.append(_b.name)
        if load_ttv and target_ttv_alias:
            _b = db.query(DBTTVBinding).filter(DBTTVBinding.alias == target_ttv_alias).first()
            if _b is not None and getattr(_b, "name", None):
                _pending_load_engines.append(_b.name)
        if load_ttm and target_ttm_alias:
            _b = db.query(DBTTMBinding).filter(DBTTMBinding.alias == target_ttm_alias).first()
            if _b is not None and getattr(_b, "name", None):
                _pending_load_engines.append(_b.name)

        # Everything that needs the database is done. Release the connection NOW so a slow
        # model load can't hold a pool slot (the outer finally closing again is harmless).
        db.close()

        try:
            registry_payload = {k: v for k, v in client_init_params.items() if v is not None}

            # Strip volatile runtime-only params from the registry payload so that
            # temperature/top_p/reasoning changes do NOT trigger a full client rebuild.
            # These are applied per-request via _apply_runtime after cache retrieval.
            # Volatile params are applied per-request via _apply_runtime so
            # temperature/top_p/reasoning tweaks never trigger a client
            # rebuild. They now live on the active MODEL PROFILE (not a
            # flattened binding config).
            _VOLATILE_LLM_KEYS = {
                "temperature", "top_k", "top_p", "repeat_penalty", "repeat_last_n",
                "reasoning_activation", "reasoning_effort", "reasoning_summary",
                "put_thoughts_in_context", "max_output_tokens",
                "think", "thinking", "thinking_effort",
            }
            runtime_from_config: Dict[str, Any] = {}
            if active_prof is not None:
                for vk in _VOLATILE_LLM_KEYS:
                    if vk in active_prof and active_prof[vk] is not None:
                        runtime_from_config[vk] = active_prof[vk]

            registry_key = _registry_key(registry_payload)

            # Merge runtime params: reasoning fields + volatile llm fields
            runtime = {
                k: active_prof[k]
                for k in ("reasoning_activation", "reasoning_effort")
                if active_prof is not None and k in active_prof and active_prof[k] is not None
            }
            runtime.update(runtime_from_config)

            # Fast path: cached client, no build lock.
            lc = _registry_get(registry_key)
            if lc is not None:
                # Re-assert the resolved context window on the cached client.
                # _apply_runtime alone never touches ctx, so a client cached
                # before the profile's ctx was resolved (or built at a stale
                # binding default such as 4096) would keep serving with the
                # wrong window on every subsequent request. _configure_client
                # calls set_forced_ctx_size(active_ctx), which restarts the
                # llama-server binding when its running ctx differs.
                _configure_client(lc, active_ctx, runtime)
                _apply_tenant_context(lc, username)
                # Refresh the idle timers on every modality resolved into this
                # cached client, so the resource manager keeps this binding
                # resident for the current burst of requests. Best-effort.
                for _engine in _pending_load_engines:
                    _coord_mark_used(_engine)
                if callback:
                    callback("⚡ Universal Engine cached - Instant access enabled.", 28, {})
                return lc

            # Slow path: one builder per key; others wait with a timeout instead of freezing.
            build_lock = _registry_build_lock(registry_key)
            if not build_lock.acquire(timeout=BUILD_WAIT_TIMEOUT):
                raise HTTPException(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    detail="Model engine is still loading. Retry shortly.",
                    headers={"Retry-After": "5"},
                )
            try:
                # Another thread may have finished the build while we waited.
                lc = _registry_get(registry_key)
                if lc is not None:
                    # Same reasoning as the fast path: always re-assert the
                    # resolved ctx on the cached client so a stale window can
                    # never leak into a new request.
                    _configure_client(lc, active_ctx, runtime)
                    _apply_tenant_context(lc, username)
                    for _engine in _pending_load_engines:
                        _coord_mark_used(_engine)
                    return lc

                try:
                    # ── Resource coordination (best-effort) ───────────────────
                    # A fresh LollmsClient build lazily loads every modality
                    # flagged load_X=True. Before we trigger that load, ask idle
                    # lower-priority holders to release VRAM/RAM so the new
                    # binding can allocate. LLM (CRITICAL tier) is protected by
                    # default; only a CRITICAL requester can evict it. This is
                    # a no-op when the resource manager is unavailable.
                    for _engine in _pending_load_engines:
                        _coord_request_capacity(_engine)
                    lc = LollmsClient(**registry_payload, callback=callback)
                    # Post-construction: push forced ctx + runtime params onto the
                    # live binding (the client's default model is the profile
                    # marked is_default=True in llm_model_profiles).
                    _configure_client(lc, active_ctx, runtime)
                    _apply_tenant_context(lc, username)
                    _registry_put(registry_key, lc)
                    # Successfully loaded → refresh idle timers on every loaded
                    # engine so they are not auto-released mid-conversation.
                    for _engine in _pending_load_engines:
                        _coord_mark_used(_engine)
                    return lc
                except Exception as engine_err:
                    binding_alias_to_show = target_binding_alias or 'N/A'
                    err_text = str(engine_err)
                    ASCIIColors.warning(f"Engine Load Failed >> Binding: {binding_alias_to_show} | Error: {err_text}")
                    if callback:
                        callback(f"⚠️ Configuration Issue: {err_text}", 24, {})

                    # If the failure looks like an MCP handshake problem, isolate the
                    # bad servers: record them and retry once with the tools binding removed.
                    is_mcp_failure = (
                        isinstance(engine_err, TimeoutError)
                        or "mcp init" in err_text.lower()
                        or "failed to initialize mcp" in err_text.lower()
                    )
                    tools_cfg = registry_payload.get("tools_binding_config")
                    if is_mcp_failure and tools_cfg and attempted_mcp_servers:
                        failure_registry = session.setdefault("mcp_failures", {})
                        now_fail = time.monotonic()
                        for server_name in attempted_mcp_servers:
                            failure_registry[server_name] = now_fail
                        ASCIIColors.warning(
                            f"[MCP] Recording handshake failure for: {', '.join(attempted_mcp_servers)}. "
                            f"Retrying engine without the tools binding."
                        )
                        try:
                            retry_payload = {k: v for k, v in registry_payload.items() if k != "tools_binding_config"}
                            retry_payload.update(load_tti=False, load_tts=False, load_stt=False)
                            lc = LollmsClient(**retry_payload)
                            _configure_client(lc, active_ctx, runtime)
                            _apply_tenant_context(lc, username)
                            _registry_put(registry_key, lc, ttl=FAILURE_COOLDOWN)
                            return lc
                        except Exception as retry_err:
                            ASCIIColors.warning(f"Engine Load Retry (no MCP) Failed >> {retry_err}")

                    degraded_payload = {k: v for k, v in registry_payload.items() if not k.startswith("llm_")}
                    degraded_payload.update(load_llm=False, load_tti=False, load_tts=False, load_stt=False)
                    degraded_lc = LollmsClient(**degraded_payload)
                    # Short TTL: the broken binding is retried after a cooldown, not on every request.
                    _registry_put(registry_key, degraded_lc, ttl=FAILURE_COOLDOWN)
                    return degraded_lc
            finally:
                build_lock.release()
        except Exception as e:
            trace_exception(e)
    finally:
        db.close()

def _migrate_datastore_sqlite_schema(db_path: Path):
    if not db_path.exists() or db_path.is_dir():
        return
    import sqlite3
    try:
        conn = sqlite3.connect(str(db_path))
        cursor = conn.cursor()
        cursor.execute("SELECT name FROM sqlite_master WHERE type='table'")
        tables = {row[0] for row in cursor.fetchall()}

        if "documents" in tables:
            cursor.execute("PRAGMA table_info(documents)")
            doc_cols = {row[1] for row in cursor.fetchall()}
            if "full_text" not in doc_cols:
                cursor.execute("ALTER TABLE documents ADD COLUMN full_text TEXT")
            if "metadata" not in doc_cols:
                cursor.execute("ALTER TABLE documents ADD COLUMN metadata TEXT")
            if "created_at" not in doc_cols:
                cursor.execute("ALTER TABLE documents ADD COLUMN created_at DATETIME")
            if "updated_at" not in doc_cols:
                cursor.execute("ALTER TABLE documents ADD COLUMN updated_at DATETIME")
            conn.commit()

        if "chunks" in tables:
            cursor.execute("PRAGMA table_info(chunks)")
            chunk_cols = {row[1] for row in cursor.fetchall()}
            if "metadata" not in chunk_cols:
                cursor.execute("ALTER TABLE chunks ADD COLUMN metadata TEXT")
            if "chunk_index" not in chunk_cols:
                cursor.execute("ALTER TABLE chunks ADD COLUMN chunk_index INTEGER")
            conn.commit()

        conn.close()
    except Exception as e:
        print(f"Warning: Failed to auto-migrate SQLite schema for {db_path.name}: {e}")

def get_safe_store_instance(
    requesting_user_username: str,
    datastore_id: str,
    db: Session,
    permission_level: str = "read_query"
) -> Any:
    if safe_store is None:
        raise HTTPException(status_code=501, detail="SafeStore library not installed. RAG is disabled.")
    
    datastore_record = db.query(DBDataStore).options(joinedload(DBDataStore.owner)).filter(DBDataStore.id == datastore_id).first()
    if not datastore_record:
        raise HTTPException(status_code=404, detail=f"DataStore '{datastore_id}' not found.")

    owner_username = datastore_record.owner.username
    requesting_user_record = db.query(DBUser).filter(DBUser.username == requesting_user_username).first()
    if not requesting_user_record:
        raise HTTPException(status_code=404, detail="Requesting user not found.")

    is_owner = (owner_username == requesting_user_username)
    
    if not is_owner:
        link = db.query(DBSharedDataStoreLink).filter_by(
            datastore_id=datastore_id,
            shared_with_user_id=requesting_user_record.id
        ).first()

        if not link:
            raise HTTPException(status_code=403, detail="Access denied to this DataStore.")
        
        user_permission = link.permission_level
        
        permission_hierarchy = {
            "read_query": ["read_query", "read_write", "revectorize"],
            "read_write": ["read_write", "revectorize"],
            "revectorize": ["revectorize"]
        }

        if user_permission not in permission_hierarchy.get(permission_level, []):
            raise HTTPException(
                status_code=403,
                detail=f"You do not have the required '{permission_level}' permission for this DataStore."
            )

    session = user_sessions.get(requesting_user_username)
    if not session:
        raise HTTPException(status_code=500, detail="User session not found for SafeStore access.")
    
    if datastore_id not in session.get("safe_store_instances", {}):
        ss_db_path = get_datastore_db_path(owner_username, datastore_id)
        _migrate_datastore_sqlite_schema(ss_db_path)
        try:
            vectorizer_config = datastore_record.vectorizer_config or {}
            if isinstance(vectorizer_config, str):
                try:
                    vectorizer_config = json.loads(vectorizer_config)
                except Exception:
                    vectorizer_config = {}
            
            v_config = vectorizer_config.copy()
            if 'model_name' in v_config and 'model' not in v_config:
                v_config['model'] = v_config['model_name']

            # Enforce use_shared_server for sentence-transformer vectorizers
            if is_sentence_transformer_vectorizer(datastore_record.vectorizer_name, v_config):
                v_config["use_shared_server"] = True

            strategy = getattr(datastore_record, "chunking_strategy", "recursive") or "recursive"
            strategy_kwargs = getattr(datastore_record, "chunking_kwargs", {}) or {}


            ss_instance = safe_store.SafeStore(
                name=datastore_record.name,
                description=datastore_record.description,
                db_path=ss_db_path,
                vectorizer_name=datastore_record.vectorizer_name,
                vectorizer_config=v_config,
                chunk_size=datastore_record.chunk_size,
                chunk_overlap=datastore_record.chunk_overlap,
                expand_before=10,
                expand_after=10,
                chunking_strategy=strategy,
                chunking_kwargs=strategy_kwargs if isinstance(strategy_kwargs, dict) else {}
            )
            ss_instance.name = datastore_record.name
            ss_instance.description = datastore_record.description

            # Inject active LollmsClient generator into SafeStore instance
            try:
                from backend.routers.stores import _make_safe_store_llm_generator
                active_lc = get_user_lollms_client(requesting_user_username)
                if active_lc:
                    gen = _make_safe_store_llm_generator(active_lc)
                    if hasattr(ss_instance, "set_llm_generator"):
                        ss_instance.set_llm_generator(gen)
                    else:
                        ss_instance.llm_generator = gen
            except Exception as gen_attach_err:
                pass

            session.setdefault("safe_store_instances", {})[datastore_id] = ss_instance
        except Exception as e:
            trace_exception(e)
            raise HTTPException(status_code=500, detail=f"Could not initialize SafeStore for {datastore_id}: {str(e)}")

    return session["safe_store_instances"][datastore_id]

def get_user_data_root(username: str) -> Path:
    safe_username = secure_filename(username)
    path = APP_DATA_DIR / USERS_DIR_NAME / safe_username
    path.mkdir(parents=True, exist_ok=True)
    (path / VOICES_DIR_NAME).mkdir(exist_ok=True)
    return path

def get_user_images_path(username: str) -> Path:
    path = get_user_data_root(username) / IMAGES_DIR_NAME
    path.mkdir(parents=True, exist_ok=True)
    return path

def get_user_discussion_path(username: str) -> Path:
    path = get_user_data_root(username) / "discussions"
    return path

def get_user_discussion_assets_path(username: str) -> Path:
    path = get_user_data_root(username) / DISCUSSION_ASSETS_DIR_NAME
    path.mkdir(parents=True, exist_ok=True)
    return path

def get_user_dm_assets_path(username: str) -> Path:
    path = get_user_data_root(username) / DM_ASSETS_DIR_NAME
    path.mkdir(parents=True, exist_ok=True)
    return path

def get_user_social_assets_path(username: str) -> Path:
    path = get_user_data_root(username) / "social_assets"
    path.mkdir(parents=True, exist_ok=True)
    return path

def get_user_temp_uploads_path(username: str) -> Path:
    path = get_user_data_root(username) / TEMP_UPLOADS_DIR_NAME
    path.mkdir(parents=True, exist_ok=True)
    return path

def get_user_datastore_root_path(username: str) -> Path:
    path = get_user_data_root(username) / DATASTORES_DIR_NAME
    path.mkdir(parents=True, exist_ok=True)
    return path

def get_datastore_db_path(owner_username: str, datastore_id: str) -> Path:
    safe_datastore_id = secure_filename(datastore_id)
    return get_user_datastore_root_path(owner_username) / f"{safe_datastore_id}.db"

def get_user_notebook_assets_path(username: str, notebook_id: str) -> Path:
    path = get_user_data_root(username) / NOTEBOOK_ASSETS_DIR_NAME / secure_filename(notebook_id)
    path.mkdir(parents=True, exist_ok=True)
    return path


def get_user_flow_artefacts_path(username: str) -> Path:
    """Root folder holding every Flow Studio artefact for the user (disk space)."""
    path = get_user_data_root(username) / FLOW_ARTEFACTS_DIR_NAME
    path.mkdir(parents=True, exist_ok=True)
    return path

def get_universal_model_profile(
    db: Session,
    requested_model: Optional[str],
    modality: str = "llm"
) -> Tuple[Optional[str], Optional[str], Optional[Dict[str, Any]]]:
    """Cached wrapper around `_resolve_universal_model_profile`.

    Runs on every authenticated request (via `get_current_active_user`), so
    the DB query + alias JSON decode is cached for a few seconds. The
    returned profile dict is copied per call so callers cannot mutate it.
    """
    cache_key = (modality, (requested_model or "").strip())
    now = time.monotonic()
    with _profile_cache_lock:
        cached = _profile_cache.get(cache_key)
        if cached and cached[0] > now:
            alias, key, cfg = cached[1]
            return alias, key, (dict(cfg) if isinstance(cfg, dict) else cfg)

    alias, key, cfg = _resolve_universal_model_profile(db, requested_model, modality)
    cached_cfg = dict(cfg) if isinstance(cfg, dict) else cfg
    with _profile_cache_lock:
        _profile_cache[cache_key] = (now + PROFILE_CACHE_TTL, (alias, key, cached_cfg))
        if len(_profile_cache) > 512:
            _profile_cache.clear()
    # Hand the caller its own copy so a mutation can never poison the cache.
    return alias, key, (dict(cached_cfg) if isinstance(cached_cfg, dict) else cached_cfg)


def invalidate_profile_cache() -> None:
    """Drop the Universal Model Profile cache (call after binding edits)."""
    with _profile_cache_lock:
        _profile_cache.clear()


def _resolve_universal_model_profile(
    db: Session,
    requested_model: Optional[str],
    modality: str = "llm"
) -> Tuple[Optional[str], Optional[str], Optional[Dict[str, Any]]]:
    """
    Authoritative Universal Model Profile resolver.
    Matches incoming requested model by:
    1. Full profile ID ('binding_alias/profile_key')
    2. Profile key ('profile_key')
    3. Profile title or name
    4. Underlying physical model name
    Returns (binding_alias, profile_key, profile_dict).
    """
    binding_classes = {
        "llm": DBLLMBinding,
        "tti": DBTTIBinding,
        "tts": DBTTSBinding,
        "stt": DBSTTBinding,
        "ttv": DBTTVBinding,
        "ttm": DBTTMBinding
    }
    binding_cls = binding_classes.get(modality, DBLLMBinding)
    all_bindings = db.query(binding_cls).filter(binding_cls.is_active == True).all()

    def _normalize_cfg(cfg: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
        """Ensure a resolved profile dict always carries the vision flags.

        Mirrors the normalisation in `_build_universal_profiles_for_modality`
        (L1193) so downstream consumers (the OpenAI-v1 vision guard, /v1/models
        capability advertisement) never see a resolved profile that lacks them.
        """
        if cfg is None:
            return None
        if not isinstance(cfg, dict):
            return cfg
        if "vision_enabled" not in cfg or cfg.get("vision_enabled") is None:
            cfg = dict(cfg)
            cfg["vision_enabled"] = cfg.get("has_vision", cfg.get("supports_vision", False))
        if "has_vision" not in cfg or cfg.get("has_vision") is None:
            cfg = dict(cfg)
            cfg["has_vision"] = cfg.get("vision_enabled", False)
        return cfg

    if not requested_model or not requested_model.strip():
        if all_bindings:
            first_b = all_bindings[0]
            aliases = first_b.model_aliases or {}
            if isinstance(aliases, str):
                try: aliases = json.loads(aliases)
                except Exception: aliases = {}
            if isinstance(aliases, dict) and aliases:
                p_key = next(iter(aliases))
                p_val = aliases[p_key]
                cfg = p_val.get('alias', p_val) if isinstance(p_val, dict) else {"title": str(p_val)}
                return first_b.alias, p_key, _normalize_cfg(cfg)
            return first_b.alias, first_b.default_model_name, None
        return None, None, None

    req_str = requested_model.strip()
    req_lower = req_str.lower()
    has_slash = '/' in req_str
    prefix_alias = req_str.split('/', 1)[0] if has_slash else None
    suffix_model = req_str.split('/', 1)[1] if has_slash else req_str
    suffix_lower = suffix_model.lower()

    # Pass 1: Direct matches against bindings and profiles
    for binding in all_bindings:
        if prefix_alias and binding.alias != prefix_alias:
            continue

        aliases = binding.model_aliases or {}
        if isinstance(aliases, str):
            try: aliases = json.loads(aliases)
            except Exception: aliases = {}
        if not isinstance(aliases, dict):
            aliases = {}

        # 1. Exact profile key match
        if suffix_model in aliases:
            p_val = aliases[suffix_model]
            cfg = p_val.get('alias', p_val) if isinstance(p_val, dict) else {"title": str(p_val)}
            return binding.alias, suffix_model, _normalize_cfg(cfg)

        # 2. Case-insensitive key, title, name, or model_name match
        for p_key, p_val in aliases.items():
            if not isinstance(p_val, dict):
                p_val = {"title": str(p_val)}
            cfg = p_val.get('alias', p_val) if isinstance(p_val, dict) else p_val
            p_title = (cfg.get('title') or '').strip().lower()
            p_name = (cfg.get('name') or '').strip().lower()
            p_model = (cfg.get('model_name') or '').strip().lower()
            p_key_lower = p_key.strip().lower()

            if (
                suffix_lower == p_key_lower or
                suffix_lower == p_title or
                suffix_lower == p_name or
                suffix_lower == p_model or
                req_lower == f"{binding.alias}/{p_key}".lower() or
                req_lower == f"{binding.alias}/{p_title}".lower()
            ):
                return binding.alias, p_key, _normalize_cfg(cfg)

    # Pass 2: Fallback for raw physical models running on a binding
    if prefix_alias:
        target_b = next((b for b in all_bindings if b.alias == prefix_alias), None)
        if target_b:
            return target_b.alias, suffix_model, None

    # Pass 3: Global search without slash fallback
    for binding in all_bindings:
        if binding.default_model_name and suffix_lower == binding.default_model_name.lower():
            return binding.alias, binding.default_model_name, None

    return None, None, None

def find_model_by_alias(db: Session, alias_title: str) -> Tuple[Optional[str], Optional[str]]:
    binding_alias, profile_key, _ = get_universal_model_profile(db, alias_title, modality="llm")
    return binding_alias, profile_key




def resolve_model_name(db: Session, requested_model: str, fallback_to_default: bool = True) -> Tuple[str, str]:
    binding_alias, profile_key, _ = get_universal_model_profile(db, requested_model, modality="llm")
    if binding_alias and profile_key:
        return binding_alias, profile_key

    if fallback_to_default:
        default_binding = db.query(DBLLMBinding).filter(DBLLMBinding.is_active == True).order_by(DBLLMBinding.id).first()
        if default_binding:
            def_alias, def_prof, _ = get_universal_model_profile(db, None, modality="llm")
            target_model = def_prof or default_binding.default_model_name or "default"
            ASCIIColors.warning(f"Universal profile '{requested_model}' not found. Falling back to default: {default_binding.alias}/{target_model}")
            return default_binding.alias, target_model

    raise HTTPException(status_code=400, detail=f"Model profile '{requested_model}' not found. Please use an active universal profile name or 'binding/profile' format.")