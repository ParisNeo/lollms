# backend/routers/services/ollama_v1.py
import time
import datetime
import json
import asyncio
import threading
import uuid
from typing import List, Optional, Dict, Any, Union
from concurrent.futures import ThreadPoolExecutor

from fastapi import APIRouter, Depends, HTTPException, Request, Query
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from sqlalchemy.orm import Session
from sse_starlette.sse import EventSourceResponse

from backend.db import get_db
from backend.db.models.user import User as DBUser
from backend.db.models.api_key import OpenAIAPIKey as DBAPIKey
from backend.db.models.config import LLMBinding as DBLLMBinding
from backend.security import verify_api_key
from backend.session import (
    user_sessions, build_lollms_client_from_params,
    _build_universal_profiles_for_modality, reset_client_state,
    cancel_client_generation, evict_client_from_registry
)
from backend.settings import settings
from backend.utils import track_service_usage, check_rate_limit
from backend.db.models.generation_metric import record_generation_metric
from backend.token_quota import get_quota_status, build_exhausted_message
from lollms_client import MSG_TYPE
from ascii_colors import ASCIIColors, trace_exception
from backend.routers.services.openai_v1 import (
    ChatCompletionRequest, UsageInfo, DeltaMessage, 
    ChatCompletionResponseStreamChoice, ChatCompletionStreamResponse,
    preprocess_openai_messages, resolve_model_name, handle_tools_injection,
    parse_tool_calls_from_text, ChatCompletionResponse, ChatCompletionResponseChoice, ChatMessage,
    extract_reasoning_parameters
)

ollama_v1_router = APIRouter(prefix="/ollama/v1")
bearer_scheme = HTTPBearer(auto_error=False) 

# Create a thread pool for blocking operations
executor = ThreadPoolExecutor(max_workers=50)


def _record_api_generation(user: DBUser, model_name: str, binding_alias: Optional[str],
                           prompt_tokens: int, completion_tokens: int) -> None:
    """Best-effort metric recording so per-user quotas also meter API traffic.

    Quota accounting (backend.token_quota.compute_usage) sums every
    GenerationMetric row regardless of source, so recording here with
    ``source="api"`` makes API generations count against the same quota as
    WebUI chat. Failures must never break the API response.
    """
    try:
        record_generation_metric(
            db=None,
            user_id=user.id,
            username=user.username,
            model_name=model_name or "unknown",
            binding_name=binding_alias,
            prompt_tokens=max(0, int(prompt_tokens or 0)),
            completion_tokens=max(0, int(completion_tokens or 0)),
            source="api",
        )
    except Exception as metric_err:
        ASCIIColors.warning(f"[ollama_v1] Failed to record generation metric: {metric_err}")


async def get_user_from_api_key(authorization: Optional[HTTPAuthorizationCredentials] = Depends(bearer_scheme), db: Session = Depends(get_db)) -> DBUser:
    if not settings.get("ollama_service_enabled", False):
        raise HTTPException(status_code=403, detail="Ollama API service disabled.")

    require_key = settings.get("ollama_require_key", True)
    if not require_key:
        # Keyless mode: all traffic is attributed to the first admin account.
        # Deterministic ordering prevents flapping between admins.
        user = (
            db.query(DBUser)
            .filter(DBUser.is_admin == True)
            .order_by(DBUser.id)
            .first()
        )
    else:
        if not authorization: raise HTTPException(status_code=401, detail="API Key required.")
        api_key = authorization.credentials
        if '_' not in api_key: raise HTTPException(status_code=401)
        key_parts = api_key.split('_')
        if len(key_parts) < 2: raise HTTPException(status_code=401)
        key_prefix = key_parts[0] + "_" + key_parts[1]
        db_key = db.query(DBAPIKey).filter(DBAPIKey.key_prefix == key_prefix).first()
        if not db_key or not verify_api_key(api_key, db_key.key_hash): raise HTTPException(status_code=401)
        user = db.query(DBUser).filter(DBUser.id == db_key.user_id).first()

    if not user or not user.is_active: raise HTTPException(status_code=401)
    
    identifier = authorization.credentials if authorization else "anonymous"
    if not check_rate_limit(identifier, "ollama"): raise HTTPException(status_code=429)

    track_service_usage("ollama", user.id)
    return user

@ollama_v1_router.get("/models")
async def list_models(
    mode: Optional[str] = Query(None, description="Listing mode: 'profiles_only' (default) or 'all_models'"),
    user: DBUser = Depends(get_user_from_api_key),
    db: Session = Depends(get_db)
):
    # --- FORCE MODEL MODE FOR LISTING ---
    force_model_mode = settings.get("force_model_mode", "disabled")
    forced_model = settings.get("force_model_name")
    if force_model_mode == "force_always" and forced_model:
        return {
            "object": "list",
            "data": [{
                "id": forced_model,
                "name": forced_model,
                "object": "model",
                "created": int(time.time()),
                "owned_by": "lollms"
            }]
        }

    listing_mode = (mode or settings.get("llm_models_advertisement_mode", "profiles_only")).lower().strip()

    from backend.routers.admin.bindings_management import get_all_universal_profiles
    try:
        profiles_dict = await get_all_universal_profiles(modality="llm", db=db)
        model_profiles = profiles_dict.get("profiles", {})
    except Exception as e:
        trace_exception(e)
        model_profiles = {}

    all_models = []
    created_time = int(time.time())
    seen_ids = set()

    for prof_id, prof_info in model_profiles.items():
        if prof_info.get("is_available") is False or prof_info.get("is_online") is False:
            continue

        binding_alias = prof_info.get("binding_alias") or prof_info.get("binding_profile_name", "lollms")
        # The advertised MODEL ID must be the stable PROFILE NAME (the profile's
        # dict key = ``original_model_name``), never the underlying engine model
        # (``model_name`` — often a raw GGUF/file path) nor a stale display label.
        profile_key = prof_info.get("original_model_name") or prof_id.split("/")[-1]
        display_name = prof_info.get("title") or prof_info.get("name") or profile_key

        target_id = prof_id if listing_mode in ["all_models", "binding_model"] else profile_key
        if target_id in seen_ids:
            target_id = f"{binding_alias}/{profile_key}"

        if target_id not in seen_ids:
            seen_ids.add(target_id)
            all_models.append({
                "id": target_id,
                "name": display_name,
                "object": "model",
                "created": created_time,
                "owned_by": binding_alias
            })

    unique_models = {m["id"]: m for m in all_models}
    return {"object": "list", "data": sorted(list(unique_models.values()), key=lambda x: x['id'])}

@ollama_v1_router.post("/chat/completions")
async def chat_completions(request: ChatCompletionRequest, user: DBUser = Depends(get_user_from_api_key), db: Session = Depends(get_db)):
    loop = asyncio.get_running_loop()

    # Enforce the per-user token quota BEFORE any generation work. The quota is
    # shared with the WebUI: when an admin activates it, API access is bounded
    # by the same budget. Admins/exempt users are never blocked (the resolver
    # forces enforced=False for them). Return an Ollama-shaped error payload.
    try:
        quota_status = get_quota_status(db, user)
        if quota_status.enforced and quota_status.exhausted:
            raise HTTPException(status_code=429, detail={"error": build_exhausted_message(quota_status)})
    except HTTPException:
        raise
    except Exception as quota_err:
        # Never turn a broken quota resolver into an outage.
        ASCIIColors.warning(f"[ollama_v1] Quota check failed, allowing generation: {quota_err}")

    # Offload potentially blocking database model resolution
    binding_alias, model_name = await loop.run_in_executor(
        executor,
        lambda: resolve_model_name(db, request.model)
    )

    client_effort, client_thinking, extra_thinking_kwargs = extract_reasoning_parameters(request)

    llm_runtime_params = {
        "temperature": request.temperature,
        "max_output_tokens": request.max_tokens or request.max_completion_tokens
    }

    if client_effort is None or str(client_effort).lower() in ("none", "null", "off", "disabled", "false") or client_thinking is False:
        llm_runtime_params["think"] = None
        llm_runtime_params["thinking_effort"] = None
        llm_runtime_params["reasoning_effort"] = None
        llm_runtime_params["thinking"] = False
        llm_runtime_params["reasoning_activation"] = False
    else:
        llm_runtime_params["think"] = True
        llm_runtime_params["thinking"] = True
        llm_runtime_params["thinking_effort"] = client_effort
        llm_runtime_params["reasoning_effort"] = client_effort
        llm_runtime_params["reasoning_activation"] = True

    # Wrap client build — only load MCP when tools are declared in the request
    lc = await loop.run_in_executor(
        executor, 
        lambda: build_lollms_client_from_params(
            user.username, binding_alias, model_name,
            llm_params=llm_runtime_params, load_llm=True,
            load_mcp=bool(request.tools)
        )
    )
    reset_client_state(lc)

    messages = list(request.messages)
    if request.personality:
        from backend.db.models.personality import Personality as DBPersonality
        def _fetch_personality():
            personality = db.query(DBPersonality).filter(DBPersonality.id == request.personality).first()
            return personality

        personality = await loop.run_in_executor(executor, _fetch_personality)
        if personality:
             messages.insert(0, ChatMessage(role="system", content=personality.prompt_text))

    openai_messages, images = preprocess_openai_messages(messages)
    if request.tools: openai_messages = handle_tools_injection(openai_messages, request.tools)

    # Cheap prompt token estimate for the non-streaming metric. For streaming
    # (where usage is not surfaced by Ollama's wire format) this is the only
    # figure available, so we use it in both branches for consistency.
    estimated_prompt_tokens = max(0, len(str(openai_messages)) // 4)

    generation_kwargs = {}
    if client_effort is None or str(client_effort).lower() in ("none", "null", "off", "disabled", "false") or client_thinking is False:
        generation_kwargs["think"] = None
        generation_kwargs["thinking_effort"] = None
        generation_kwargs["reasoning_effort"] = None
        generation_kwargs["thinking"] = False
        generation_kwargs["reasoning_activation"] = False
        generation_kwargs["chat_template_kwargs"] = {"thinking": False}
        generation_kwargs["extra_body"] = {"thinking": {"type": "disabled"}}
    else:
        generation_kwargs["think"] = True
        generation_kwargs["thinking"] = True
        generation_kwargs["thinking_effort"] = client_effort
        generation_kwargs["reasoning_effort"] = client_effort
        generation_kwargs["reasoning_activation"] = True
    generation_kwargs.update(extra_thinking_kwargs)

    if request.stream:
        async def stream_generator():
            try:
                if request.tools:
                    # Blocking generation for tools
                    result_content = await loop.run_in_executor(
                        executor,
                        lambda: lc.generate_from_messages(openai_messages, temperature=request.temperature, n_predict=request.max_tokens, images=images, **generation_kwargs)
                    )
                    content, tool_calls = parse_tool_calls_from_text(result_content)
                    # Meter this tool-path generation (streaming tool calls return
                    # the full text at once, so token use can be estimated from
                    # the produced characters — matching the non-tool branch).
                    _record_api_generation(
                        user=user,
                        model_name=request.model,
                        binding_alias=binding_alias,
                        prompt_tokens=estimated_prompt_tokens,
                        completion_tokens=max(0, len(content or "") // 4),
                    )
                    completion_id, created_ts = f"chatcmpl-{uuid.uuid4().hex}", int(time.time())
                    yield f"data: {ChatCompletionStreamResponse(id=completion_id, model=request.model, created=created_ts, choices=[ChatCompletionResponseStreamChoice(index=0, delta=DeltaMessage(role='assistant'))]).model_dump_json()}\n\n"
                    if content: yield f"data: {ChatCompletionStreamResponse(id=completion_id, model=request.model, created=created_ts, choices=[ChatCompletionResponseStreamChoice(index=0, delta=DeltaMessage(content=content))]).model_dump_json()}\n\n"
                    if tool_calls:
                        for i, tc in enumerate(tool_calls):
                            tc.index = i
                            yield f"data: {ChatCompletionStreamResponse(id=completion_id, model=request.model, created=created_ts, choices=[ChatCompletionResponseStreamChoice(index=0, delta=DeltaMessage(tool_calls=[tc]))]).model_dump_json()}\n\n"
                    yield f"data: {ChatCompletionStreamResponse(id=completion_id, model=request.model, created=created_ts, choices=[ChatCompletionResponseStreamChoice(index=0, delta=DeltaMessage(), finish_reason='tool_calls' if tool_calls else 'stop')]).model_dump_json()}\n\n"
                    yield "data: [DONE]\n\n"
                else:
                    main_loop, stream_queue = asyncio.get_running_loop(), asyncio.Queue()
                    completion_id, created_ts = f"chatcmpl-{uuid.uuid4().hex}", int(time.time())
                    def llm_cb(chunk, msg_type, **kwargs):
                        if lc and lc.cancel_generation:
                            return False
                        if lc and hasattr(lc, 'llm') and lc.llm and getattr(lc.llm, 'cancelled', False):
                            return False
                        if msg_type == MSG_TYPE.MSG_TYPE_CHUNK:
                            main_loop.call_soon_threadsafe(stream_queue.put_nowait, f"data: {ChatCompletionStreamResponse(id=completion_id, model=request.model, created=created_ts, choices=[ChatCompletionResponseStreamChoice(index=0, delta=DeltaMessage(content=chunk))]).model_dump_json()}\n\n")
                        return True
                    def bg_gen():
                        _produced_chars = 0
                        try: 
                            result_text = lc.generate_from_messages(openai_messages, streaming_callback=llm_cb, images=images, n_predict=request.max_tokens, **generation_kwargs)
                            _produced_chars = len(result_text or "")
                        except Exception as e:
                            if "connection" in str(e).lower() or "disconnected" in str(e).lower():
                                evict_client_from_registry(lc, user.username)
                        finally: 
                            # Meter the completed stream exactly once. Streaming does
                            # not return a usage block, so completion tokens are
                            # estimated from the produced text length.
                            _record_api_generation(
                                user=user,
                                model_name=request.model,
                                binding_alias=binding_alias,
                                prompt_tokens=estimated_prompt_tokens,
                                completion_tokens=max(0, _produced_chars // 4),
                            )
                            reset_client_state(lc)
                            main_loop.call_soon_threadsafe(stream_queue.put_nowait, None)
                    
                    # Replace explicit threading with run_in_executor
                    main_loop.run_in_executor(executor, bg_gen)
                    
                    yield f"data: {ChatCompletionStreamResponse(id=completion_id, model=request.model, created=created_ts, choices=[ChatCompletionResponseStreamChoice(index=0, delta=DeltaMessage(role='assistant'))]).model_dump_json()}\n\n"
                    while True:
                        item = await stream_queue.get()
                        if item is None: break
                        yield item
                    yield f"data: {ChatCompletionStreamResponse(id=completion_id, model=request.model, created=created_ts, choices=[ChatCompletionResponseStreamChoice(index=0, delta=DeltaMessage(), finish_reason='stop')]).model_dump_json()}\n\n"
                    yield "data: [DONE]\n\n"
            except Exception:
                yield "data: [DONE]\n\n"
        return EventSourceResponse(stream_generator(), media_type="text/event-stream")
    else:
        loop = asyncio.get_running_loop()
        res_content = await loop.run_in_executor(
            executor,
            lambda: lc.generate_from_messages(openai_messages, images=images, n_predict=request.max_tokens, **generation_kwargs)
        )
        content, tool_calls = parse_tool_calls_from_text(res_content)
        prompt_tokens = await loop.run_in_executor(executor, lambda: lc.count_tokens(str(openai_messages)))
        completion_tokens = await loop.run_in_executor(executor, lambda: lc.count_tokens(res_content))
        
        record_generation_metric(
            db=db,
            user_id=user.id,
            username=user.username,
            model_name=request.model,
            binding_name=binding_alias,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            source="api"
        )
        return ChatCompletionResponse(model=request.model, choices=[ChatCompletionResponseChoice(index=0, message=ChatMessage(role="assistant", content=content, tool_calls=tool_calls), finish_reason="tool_calls" if tool_calls else "stop")], usage=UsageInfo(prompt_tokens=prompt_tokens, completion_tokens=completion_tokens, total_tokens=prompt_tokens + completion_tokens))
