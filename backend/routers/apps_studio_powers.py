# backend/routers/apps_studio_powers.py
"""
Platform powers for Apps Studio apps.

Apps are static, sandboxed documents. Historically, an app that needed to talk
to a model had to ship (and the author had to paste) their own API keys: a
secret leaked into a served file, and every author re-implemented the same
client. This module fixes that by exposing the platform's already-configured
bindings as first-class backend routes: text, image, video, music, speech,
speech-to-text and RAG.

Security model
--------------
* The app never holds a credential. It authenticates with the path-scoped
  ``access_token`` cookie minted by the serve endpoint, exactly like its
  ``appDB`` calls (see ``apps_studio_data``); the shared asset resolver
  (``_resolve_asset_user``) turns that into a ``UserAuthDetails``.
* Every power routes through the *viewer's* configured bindings, so usage is
  attributed to a real user and bounded by their own setup.
* Each power is individually switchable per project ("Design tab"): a disabled
  power returns 403 and names the toggle the user must flip.
* Generation is expensive, so every endpoint is capped: prompt length, token
  budget, image dimensions, upload sizes, RAG ``top_k`` and a wall-clock
  timeout. The app is untrusted input and nothing it sends is passed through
  unbounded.
* Failures become concise 400/502 responses with an actionable message. Full
  tracebacks are logged server-side (``trace_exception``) and never returned.

This mirrors the other ``build_app_*_router`` siblings: the host module's
helpers are imported lazily *inside* each endpoint because
``backend.routers.apps_studio`` imports this module while its own body is still
executing.
"""

import asyncio
import base64
import io
import json
import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from ascii_colors import trace_exception
from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import Response, StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.db import get_db
from backend.models import UserAuthDetails
from backend.routers.discussion.artefacts import _resolve_asset_user
from backend.session import build_lollms_client_from_params, get_safe_store_instance

__all__ = [
    "POWER_KEYS",
    "DEFAULT_POWERS",
    "POWERS_KEY",
    "read_powers",
    "write_powers",
    "powers_sdk_script",
    "build_app_powers_router",
]


# --------------------------------------------------------------------------- #
# Power registry
#
# Order matters only for display. Each label is a short human sentence shown in
# the Design tab so the owner understands what enabling it allows.
# --------------------------------------------------------------------------- #
POWER_KEYS: Dict[str, str] = {
    "text": "Generate text with the viewer's LLM binding",
    "vision": "Answer questions about images (webcam frames, photos) with the viewer's vision-capable LLM binding",
    "image": "Generate images with the viewer's text-to-image binding",
    "video": "Generate short videos (long-running, binding-dependent)",
    "music": "Generate music (long-running, binding-dependent)",
    "speech": "Read text aloud with the viewer's text-to-speech binding",
    "transcribe": "Transcribe audio with the viewer's speech-to-text binding",
    "rag": "Query the viewer's shared knowledge datastores",
}

# All powers start enabled except video and music: both are long-running and
# depend on a binding many installs do not have configured, so turning them on
# must be an explicit, informed choice by the owner.
DEFAULT_POWERS: Dict[str, bool] = {
    key: key not in ("video", "music") for key in POWER_KEYS
}

POWERS_KEY = "app_powers"


# --------------------------------------------------------------------------- #
# Caps (untrusted input)
# --------------------------------------------------------------------------- #
MAX_TEXT_PROMPT_CHARS = 8_000
MAX_TEXT_TOKENS = 2_048
MAX_VISION_IMAGES = 4
MAX_VISION_IMAGE_BYTES = 8 * 1024 * 1024
MAX_IMAGE_DIM = 1_536
MAX_AUDIO_BYTES = 25 * 1024 * 1024
MAX_STT_BYTES = 25 * 1024 * 1024
MAX_RAG_TOP_K = 20
MAX_RAG_QUERY_CHARS = 2_000
MAX_TTS_CHARS = 5_000
GENERATION_TIMEOUT_S = 180.0

# Reused across every request: spinning up a pool per call would let a busy
# app create unbounded threads. The pool is small on purpose; generation is
# I/O-bound and the event loop keeps serving while these run.
_EXECUTOR = ThreadPoolExecutor(max_workers=8, thread_name_prefix="apps-powers")


# --------------------------------------------------------------------------- #
# Metadata helpers (mirror apps_studio_templates.py)
# --------------------------------------------------------------------------- #
def read_powers(discussion) -> Dict[str, bool]:
    """The stored power switches, normalised and defaulted."""
    meta = discussion.metadata or {}
    stored = meta.get(POWERS_KEY)
    stored = stored if isinstance(stored, dict) else {}
    return {
        key: bool(stored.get(key, DEFAULT_POWERS[key])) for key in POWER_KEYS
    }


def write_powers(discussion, payload: Dict[str, Any]) -> Dict[str, bool]:
    """Apply a partial update and return the resulting switch set."""
    current = read_powers(discussion)
    for key, value in (payload or {}).items():
        if key in POWER_KEYS:
            current[key] = bool(value)
    discussion.set_metadata_item(POWERS_KEY, current)
    return current


def _require_power(discussion, key: str) -> None:
    """Raise 403 when the requested power is disabled for this app."""
    if read_powers(discussion).get(key):
        return
    raise HTTPException(
        status_code=403,
        detail=(
            f"The '{key}' power is disabled for this app. Enable '{POWER_KEYS.get(key, key)}' "
            f"in the app's Design tab to allow it."
        ),
    )


def build_powers_brief(powers: Dict[str, bool]) -> str:
    """
    Turn the enabled powers into instructions the companion can act on.

    Without this the model writes an app that *could* call the platform but never
    does: it has no reason to suspect ``window.lollmsPowers`` exists. Naming each
    enabled power, and the exact call, is what turns a capability into a design
    decision (an agent-driven game, a captioning tool, an image generator).
    """
    if not isinstance(powers, dict):
        return ""

    blocks: List[str] = []
    if powers.get("text"):
        blocks.append(
            "- TEXT: `await lollmsPowers.text({ prompt, systemPrompt?, temperature?, maxTokens? })`"
            " returns `{ text }`. Use it for any LLM reasoning, agents, NPC dialogue,"
            " summarisation or generation the app needs. Never ask the user for an API key."
        )
    if powers.get("vision"):
        blocks.append(
            "- VISION: `await lollmsPowers.vision(prompt, { images: [dataUrl], systemPrompt?,"
            " maxTokens?, temperature? })` returns `{ text }`. Pass one or more images as"
            " data URIs or raw base64 (up to 4). Use this for live camera / photo Q&A:"
            " capture a frame to a canvas, `canvas.toDataURL('image/jpeg', 0.6)`, and send"
            " it here. In the studio preview the app may call `navigator.mediaDevices."
            "getUserMedia({ video: true })` (the preview grants camera/microphone)."
            " Poll at a modest rate (<= 1 frame/sec) and show a live status; never block"
            " the UI on the answer. `lollmsPowers.visionStream(prompt, options, onDelta)`"
            " streams tokens where the binding supports it."
        )
    if powers.get("image"):
        blocks.append(
            "- IMAGE: `await lollmsPowers.image({ prompt, width?, height? })` returns"
            " `{ image }` with a data URI you can assign straight to `img.src`."
        )
    if powers.get("video"):
        blocks.append(
            "- VIDEO: `await lollmsPowers.video({ prompt, ... })` returns `{ video }`"
            " (a data URI or URL). Video generation is slow: show progress and never"
            " block the UI on it."
        )
    if powers.get("music"):
        blocks.append(
            "- MUSIC: `await lollmsPowers.music({ prompt, ... })` returns `{ audio }`"
            " with a playable source."
        )
    if powers.get("speech"):
        blocks.append(
            "- SPEECH: `await lollmsPowers.speech({ text, voice?, language? })` returns a"
            " Blob. Play it with `URL.createObjectURL(blob)`; never assume a fixed format."
        )
    if powers.get("transcribe"):
        blocks.append(
            "- TRANSCRIBE: `await lollmsPowers.transcribe(file)` (a File/Blob from a"
            " microphone or file input) returns `{ text }`. Dictation is a first-class"
            " input method, not an afterthought."
        )
    if powers.get("rag"):
        blocks.append(
            "- KNOWLEDGE: `await lollmsPowers.ragDatastores()` lists the viewer's stores,"
            " and `await lollmsPowers.rag({ datastoreId, query, topK? })` returns"
            " `{ chunks }`. Use it whenever the app needs grounded, private knowledge"
            " instead of the model's memory."
        )

    if not blocks:
        return ""

    return (
        "## PLATFORM POWERS (ENABLED FOR THIS APP)\n"
        "These are real backend routes, authenticated automatically by the app's session"
        " cookie. They are already injected as `window.lollmsPowers` before your code runs.\n"
        + "\n".join(blocks)
        + "\n\nRules: call these instead of shipping fake data or asking for keys."
        " Every call is async and may fail - handle errors with a designed in-app state,"
        " never a native `alert`. Do not wrap them in your own fetch to the API."
    )


def _catalog() -> List[Dict[str, Any]]:
    """The powers a UI may render as toggles."""
    return [
        {"key": key, "label": label, "default": DEFAULT_POWERS[key]}
        for key, label in POWER_KEYS.items()
    ]


# --------------------------------------------------------------------------- #
# Small single-purpose helpers
# --------------------------------------------------------------------------- #
async def _run_in_thread(fn, *args, **kwargs):
    """
    Run a blocking engine call off the event loop, bounded by a timeout.

    Engine bindings are synchronous; awaiting them on the loop would stall every
    other request for the duration of a generation.
    """
    loop = asyncio.get_running_loop()
    return await asyncio.wait_for(
        loop.run_in_executor(_EXECUTOR, lambda: fn(*args, **kwargs)),
        timeout=GENERATION_TIMEOUT_S,
    )


def _normalize_vision_images(images: Any) -> List[str]:
    """
    Validate + normalise a list of image payloads into raw base64 strings.

    Each entry may be a ``data:`` URI or bare base64. The decoded size is capped
    so an untrusted app cannot push an unbounded frame into the model call.
    """
    if images is None:
        return []
    if isinstance(images, str):
        images = [images]
    if not isinstance(images, (list, tuple)):
        raise HTTPException(status_code=400, detail="'images' must be a list of image data URIs or base64.")
    if len(images) > MAX_VISION_IMAGES:
        raise HTTPException(
            status_code=400,
            detail=f"At most {MAX_VISION_IMAGES} images may be sent per request.",
        )
    normalized: List[str] = []
    for index, raw in enumerate(images):
        if not isinstance(raw, str) or not raw.strip():
            raise HTTPException(status_code=400, detail=f"Image #{index + 1} is empty or not a string.")
        text = raw.strip()
        if text.startswith("data:"):
            header, _, payload = text.partition(",")
            if ";base64" not in header.lower():
                raise HTTPException(status_code=400, detail=f"Image #{index + 1} must be base64-encoded.")
            b64 = payload.strip()
        else:
            b64 = text
        try:
            decoded = base64.b64decode(b64, validate=True)
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"Image #{index + 1} is not valid base64.")
        if not decoded:
            raise HTTPException(status_code=400, detail=f"Image #{index + 1} decoded to zero bytes.")
        if len(decoded) > MAX_VISION_IMAGE_BYTES:
            raise HTTPException(
                status_code=400,
                detail=f"Image #{index + 1} exceeds the {MAX_VISION_IMAGE_BYTES // (1024 * 1024)} MB limit.",
            )
        normalized.append(b64)
    return normalized


def _coerce_text_result(raw: Any) -> str:
    """Normalise the various shapes a text engine may return to a plain string."""
    if raw is None:
        return ""
    if isinstance(raw, str):
        return raw
    if isinstance(raw, bytes):
        return raw.decode("utf-8", errors="replace")
    # Some clients return objects with a ``text`` attribute.
    text = getattr(raw, "text", None)
    if isinstance(text, str):
        return text
    return str(raw)


def _coerce_transcript(raw: Any) -> str:
    """Extract plain transcript text from an STT engine result."""
    if isinstance(raw, str):
        return raw
    if isinstance(raw, dict):
        return str(raw.get("text") or raw.get("transcript") or "")
    return str(raw or "")


def _detect_mime_from_bytes(data: bytes, default_mime: str) -> str:
    """Best-effort sniff of a media payload; falls back to ``default_mime``."""
    if not data:
        return default_mime
    head = data[:16]
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if head.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if head.startswith(b"GIF87a") or head.startswith(b"GIF89a"):
        return "image/gif"
    if head.startswith(b"RIFF") and head[8:12] == b"WEBP":
        return "image/webp"
    if head.startswith(b"RIFF") and head[8:12] == b"WAVE":
        return "audio/wav"
    if head.startswith(b"ID3") or head[:2] in (b"\xff\xfb", b"\xff\xf3"):
        return "audio/mpeg"
    if head.startswith(b"OggS"):
        return "audio/ogg"
    if head.startswith(b"fLaC"):
        return "audio/flac"
    return default_mime


def _normalize_media(raw: Any, default_mime: str) -> Tuple[bytes, str]:
    """
    Coerce an engine's media result into ``(bytes, mime)``.

    Engines return bytes, a filesystem path, or a ``data:`` URI. Each is handled
    explicitly; anything else raises ``ValueError`` for the caller to convert.
    """
    if isinstance(raw, bytearray):
        raw = bytes(raw)
    if isinstance(raw, bytes):
        return raw, _detect_mime_from_bytes(raw, default_mime)

    if hasattr(raw, "read") and callable(getattr(raw, "read")):
        data = raw.read()
        if isinstance(data, bytearray):
            data = bytes(data)
        if isinstance(data, bytes):
            return data, _detect_mime_from_bytes(data, default_mime)

    if isinstance(raw, io.BytesIO):
        data = raw.getvalue()
        return data, _detect_mime_from_bytes(data, default_mime)

    if isinstance(raw, str):
        if raw.startswith("data:"):
            header, _, payload = raw.partition(",")
            mime = default_mime
            if header[5:].split(";", 1)[0]:
                mime = header[5:].split(";", 1)[0]
            data = base64.b64decode(payload)
            return data, mime
        candidate = Path(raw)
        if candidate.is_file():
            data = candidate.read_bytes()
            return data, _detect_mime_from_bytes(data, default_mime)
        # Some engines hand back raw base64.
        try:
            data = base64.b64decode(raw, validate=True)
            return data, _detect_mime_from_bytes(data, default_mime)
        except Exception as exc:
            raise ValueError(f"Engine returned an unrecognised media value: {exc}")

    raise ValueError("Engine did not produce usable media data.")


def _to_data_uri(data: bytes, mime: str) -> str:
    return f"data:{mime};base64,{base64.b64encode(data).decode('ascii')}"


def _safe_datastore_id(value: Any) -> str:
    """Validate a datastore id (opaque but restricted to a safe alphabet)."""
    text = str(value or "").strip()
    if not text or not re.match(r"^[A-Za-z0-9_.-]{1,128}$", text):
        raise HTTPException(status_code=400, detail="Invalid datastore id.")
    return text


def _clip_text(value: Any, limit: int, field_name: str) -> str:
    text = "" if value is None else str(value)
    if not text.strip():
        raise HTTPException(status_code=400, detail=f"'{field_name}' must not be empty.")
    if len(text) > limit:
        raise HTTPException(
            status_code=400,
            detail=f"'{field_name}' exceeds the {limit}-character limit.",
        )
    return text


def _clamp_dim(value: Any, default: int) -> int:
    try:
        dim = int(value)
    except (TypeError, ValueError):
        return default
    if dim < 16:
        return 16
    return min(dim, MAX_IMAGE_DIM)


def _clamp_top_k(value: Any, default: int) -> int:
    try:
        top_k = int(value)
    except (TypeError, ValueError):
        return default
    return max(1, min(top_k, MAX_RAG_TOP_K))


def _engine_error(power: str, exc: Exception) -> HTTPException:
    """
    Convert an engine failure into a concise, actionable HTTPException.

    A signature mismatch (``TypeError``) means the configured binding does not
    support this power; that is a 400. Any other failure is treated as an
    upstream problem (502). The full traceback is logged, never returned.
    """
    trace_exception(exc)
    if isinstance(exc, asyncio.TimeoutError):
        return HTTPException(
            status_code=502,
            detail=f"The '{power}' generation timed out after {int(GENERATION_TIMEOUT_S)}s.",
        )
    if isinstance(exc, TypeError):
        return HTTPException(
            status_code=400,
            detail=(
                f"The '{power}' engine did not accept the requested parameters. "
                f"Check that the viewer's '{power}' binding is configured correctly."
            ),
        )
    message = str(exc).strip() or exc.__class__.__name__
    return HTTPException(status_code=502, detail=f"The '{power}' generation failed: {message}")


def _vision_kwargs(prompt: str, images: List[str], system_prompt: Optional[str],
                   max_tokens: int, temperature: float) -> List[Dict[str, Any]]:
    """Progressively simpler call signatures for a vision request."""
    base = {
        "prompt": prompt,
        "images": images,
        "system_prompt": system_prompt,
        "max_new_tokens": max_tokens,
        "n_predict": max_tokens,
        "temperature": temperature,
    }
    return [
        base,
        {"prompt": prompt, "images": images, "system_prompt": system_prompt},
        {"prompt": prompt, "images": images},
    ]


def _generate_vision(client, prompt: str, images: List[str], system_prompt: Optional[str],
                     max_tokens: int, temperature: float) -> str:
    engine = getattr(client, "llm", None)
    if engine is None:
        raise TypeError("LLM is not configured for this user.")
    last_error = None
    for signature in _vision_kwargs(prompt, images, system_prompt, max_tokens, temperature):
        try:
            raw = _probe_call(
                engine,
                ["generate_text", "generate", "generate_content"],
                **signature,
            )
            return _coerce_text_result(raw)
        except TypeError as exc:
            last_error = exc
            continue
    raise TypeError("No compatible vision generation method.") from last_error


def _build_client(load_flag: str):
    """
    Build a client loader for the viewer's ``load_flag`` binding.

    The actual build is deferred into the executor so the blocking binding
    initialisation never touches the event loop.
    """
    return load_flag


async def _client_for(current_user: UserAuthDetails, load_flag: str):
    """Instantiate the viewer's client with only the requested binding loaded."""
    kwargs = {
        "username": current_user.username,
        "load_llm": False,
        "load_tti": False,
        "load_tts": False,
        "load_stt": False,
        "load_ttv": False,
        "load_ttm": False,
        "load_mcp": False,
    }
    kwargs[load_flag] = True
    return await _run_in_thread(build_lollms_client_from_params, **kwargs)


def _probe_call(engine, method_names: List[str], *args, **kwargs):
    """
    Call the first available named method on ``engine``.

    Engines differ in method names, so probing keeps a whole power from failing
    merely because the binding spells it differently.
    """
    if engine is None:
        raise TypeError("Engine is not configured.")
    for name in method_names:
        method = getattr(engine, name, None)
        if callable(method):
            return method(*args, **kwargs)
    raise TypeError(
        f"Engine exposes none of: {', '.join(method_names)}."
    )


# --------------------------------------------------------------------------- #
# Request models
# --------------------------------------------------------------------------- #
def build_remote_powers_router(router: APIRouter) -> None:
    """
    Token-authenticated powers for a STANDALONE exported app.

    An exported bundle runs on someone else's machine with no studio cookie and
    no project to authorize against, so the per-app endpoints above are the wrong
    contract. These routes are keyed by nothing but the caller's identity, which
    makes them usable by a generated server that holds a bearer token.

    They are deliberately a *separate* surface rather than a relaxed branch of
    the app endpoints: an exported app must never be able to reach a project it
    was not given, and keeping the two routers distinct makes that structural
    instead of a permission check somebody can later loosen.
    """
    from backend.session import get_current_active_user as _auth_user

    @router.get("/remote-powers")
    async def describe_remote_powers(
        current_user: UserAuthDetails = Depends(_auth_user),
    ) -> Dict[str, Any]:
        """What a token holder may call, so a generated client can self-configure."""
        return {
            "powers": {key: True for key in POWER_KEYS},
            "caps": {
                "max_text_prompt_chars": MAX_TEXT_PROMPT_CHARS,
                "max_text_tokens": MAX_TEXT_TOKENS,
                "max_image_dim": MAX_IMAGE_DIM,
                "max_tts_chars": MAX_TTS_CHARS,
                "max_rag_top_k": MAX_RAG_TOP_K,
            },
        }

    @router.post("/remote-powers/text")
    async def remote_text(
        payload: TextRequest,
        current_user: UserAuthDetails = Depends(_auth_user),
    ) -> Dict[str, Any]:
        prompt = _clip_text(payload.prompt, MAX_TEXT_PROMPT_CHARS, "prompt")
        system_prompt = _clip_text(payload.system_prompt, MAX_TEXT_PROMPT_CHARS, "system_prompt")
        max_tokens = max(16, min(int(payload.max_tokens or 1024), MAX_TEXT_TOKENS))
        client = await _client_for(current_user, "load_llm")

        def _generate():
            return _probe_call(
                client,
                ["generate_text", "generate", "generate_content"],
                prompt,
                system_prompt=system_prompt or None,
                temperature=float(payload.temperature),
                max_tokens=max_tokens,
                streaming=False,
            )

        try:
            raw = await _run_in_thread(_generate)
        except Exception as exc:
            raise _engine_error("text", exc)
        return {"text": _coerce_text_result(raw)}

    def _vision_kwargs(prompt: str, images: List[str], system_prompt: Optional[str],
                       max_tokens: int, temperature: float) -> List[Dict[str, Any]]:
        """Progressively simpler call signatures for a vision request."""
        base = {
            "prompt": prompt,
            "images": images,
            "system_prompt": system_prompt,
            "max_new_tokens": max_tokens,
            "n_predict": max_tokens,
            "temperature": temperature,
        }
        return [
            base,
            {"prompt": prompt, "images": images, "system_prompt": system_prompt},
            {"prompt": prompt, "images": images},
        ]

    def _generate_vision(client, prompt: str, images: List[str], system_prompt: Optional[str],
                         max_tokens: int, temperature: float) -> str:
        engine = getattr(client, "llm", None)
        if engine is None:
            raise TypeError("LLM is not configured for this user.")
        last_error = None
        for signature in _vision_kwargs(prompt, images, system_prompt, max_tokens, temperature):
            try:
                raw = _probe_call(
                    engine,
                    ["generate_text", "generate", "generate_content"],
                    **signature,
                )
                return _coerce_text_result(raw)
            except TypeError as exc:
                last_error = exc
                continue
        raise TypeError("No compatible vision generation method.") from last_error

    @router.post("/remote-powers/vision")
    async def remote_vision(
        payload: VisionRequest,
        current_user: UserAuthDetails = Depends(_auth_user),
    ) -> Dict[str, Any]:
        prompt = _clip_text(payload.prompt, MAX_TEXT_PROMPT_CHARS, "prompt")
        images = _normalize_vision_images(payload.images)
        if not images:
            raise HTTPException(status_code=400, detail="At least one image is required for the 'vision' power.")
        system_prompt = _clip_text(payload.system_prompt, MAX_TEXT_PROMPT_CHARS, "system_prompt") if payload.system_prompt else None
        max_tokens = max(16, min(int(payload.max_tokens or 1024), MAX_TEXT_TOKENS))
        temperature = float(payload.temperature) if payload.temperature is not None else 0.4
        client = await _client_for(current_user, "load_llm")
        try:
            text = await _run_in_thread(
                _generate_vision, client, prompt, images, system_prompt, max_tokens, temperature
            )
        except HTTPException:
            raise
        except Exception as exc:
            raise _engine_error("vision", exc)
        if not text.strip():
            raise HTTPException(status_code=502, detail="The vision engine returned an empty result.")
        return {"text": text}

    @router.post("/remote-powers/image")
    async def remote_image(
        payload: ImageRequest,
        current_user: UserAuthDetails = Depends(_auth_user),
    ) -> Dict[str, Any]:
        prompt = _clip_text(payload.prompt, MAX_TEXT_PROMPT_CHARS, "prompt")
        width = _clamp_dim(payload.width, 512)
        height = _clamp_dim(payload.height, 512)
        client = await _client_for(current_user, "load_tti")

        def _generate():
            return _probe_call(
                client.tti,
                ["generate_image", "generate"],
                prompt=prompt,
                width=width,
                height=height,
            )

        try:
            raw = await _run_in_thread(_generate)
        except Exception as exc:
            raise _engine_error("image", exc)
        try:
            data, mime = _normalize_media(raw, "image/png")
        except ValueError as exc:
            raise HTTPException(status_code=502, detail=str(exc))
        return {"image": _to_data_uri(data, mime), "mime": mime}

    @router.post("/remote-powers/speech")
    async def remote_speech(
        payload: SpeechRequest,
        current_user: UserAuthDetails = Depends(_auth_user),
    ):
        from backend.generation.tts import _clean_text_for_tts, _normalize_raw_tts_output

        text = _clip_text(payload.text, MAX_TTS_CHARS, "text")
        cleaned = _clean_text_for_tts(text)
        if not cleaned:
            raise HTTPException(status_code=400, detail="Nothing to speak once the text was cleaned.")
        client = await _client_for(current_user, "load_tts")

        def _generate():
            return _probe_call(
                client.tts,
                ["generate_audio", "generate"],
                text=cleaned,
                voice=payload.voice or None,
                model=None,
                language=payload.language or "en",
            )

        try:
            raw = await _run_in_thread(_generate)
        except Exception as exc:
            raise _engine_error("speech", exc)
        try:
            audio = _normalize_raw_tts_output(raw)
        except Exception as exc:
            raise HTTPException(status_code=502, detail=f"The speech engine returned unusable audio: {exc}")
        return Response(content=audio, media_type="audio/wav")

    @router.post("/remote-powers/rag/query")
    async def remote_rag_query(
        payload: RagQueryRequest,
        current_user: UserAuthDetails = Depends(_auth_user),
        db: Session = Depends(get_db),
    ) -> Dict[str, Any]:
        query = _clip_text(payload.query, MAX_RAG_QUERY_CHARS, "query")
        top_k = _clamp_top_k(payload.top_k, 6)
        datastore_id = _safe_datastore_id(payload.datastore_id)
        if not datastore_id:
            raise HTTPException(status_code=400, detail="'datastoreId' is required.")

        def _retrieve():
            store = get_safe_store_instance(current_user.username, datastore_id, db)
            with store:
                try:
                    return store.hybrid_query(
                        query_text=query,
                        top_k=top_k,
                        min_similarity_percent=float(payload.min_similarity_percent),
                    )
                except TypeError:
                    return store.query(
                        query,
                        top_k=top_k,
                        min_similarity_percent=float(payload.min_similarity_percent),
                    )

        try:
            chunks = await _run_in_thread(_retrieve)
        except Exception as exc:
            raise _engine_error("rag", exc)
        return {"chunks": chunks or [], "count": len(chunks or [])}


class TextRequest(BaseModel):
    prompt: str
    system_prompt: Optional[str] = None
    max_tokens: Optional[int] = None
    temperature: Optional[float] = None


class VisionRequest(BaseModel):
    prompt: str
    images: List[str] = Field(default_factory=list)
    system_prompt: Optional[str] = None
    max_tokens: Optional[int] = None
    temperature: Optional[float] = None


class ImageRequest(BaseModel):
    prompt: str
    width: Optional[int] = None
    height: Optional[int] = None
    negative_prompt: Optional[str] = None


class VideoRequest(BaseModel):
    prompt: str
    duration_seconds: Optional[float] = None
    width: Optional[int] = None
    height: Optional[int] = None


class MusicRequest(BaseModel):
    prompt: str
    duration_seconds: Optional[float] = None


class SpeechRequest(BaseModel):
    text: str
    voice: Optional[str] = None
    model: Optional[str] = None
    language: Optional[str] = None


class RagQueryRequest(BaseModel):
    query: str
    datastore_id: str
    top_k: Optional[int] = None
    min_similarity_percent: Optional[float] = None
    mode: Optional[str] = Field(default="dense")


class PowersPayload(BaseModel):
    text: Optional[bool] = None
    vision: Optional[bool] = None
    image: Optional[bool] = None
    video: Optional[bool] = None
    music: Optional[bool] = None
    speech: Optional[bool] = None
    transcribe: Optional[bool] = None
    rag: Optional[bool] = None


# --------------------------------------------------------------------------- #
# Client SDK (served to the app itself)
# --------------------------------------------------------------------------- #
_SDK_TEMPLATE = """
(function () {
  "use strict";
  var BASE = "__BASE__";

  function request(method, path, body) {
    var init = { method: method, credentials: "include" };
    if (body !== undefined) {
      init.headers = { "Content-Type": "application/json" };
      init.body = JSON.stringify(body);
    }
    return fetch(BASE + path, init).then(function (response) {
      return response.text().then(function (raw) {
        var payload = null;
        if (raw) {
          try { payload = JSON.parse(raw); } catch (error) { payload = raw; }
        }
        if (!response.ok) {
          var detail = (payload && payload.detail) || response.statusText || "request failed";
          throw new Error(method + " " + path + " -> " + response.status + ": " + detail);
        }
        return payload;
      });
    });
  }

  function requestAudio(path, body) {
    return fetch(BASE + path, {
      method: "POST",
      credentials: "include",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body)
    }).then(function (response) {
      if (!response.ok) {
        return response.text().then(function (raw) {
          var detail = raw;
          try { detail = JSON.parse(raw).detail || raw; } catch (error) { /* keep raw */ }
          throw new Error("POST " + path + " -> " + response.status + ": " + detail);
        });
      }
      return response.blob();
    });
  }

  window.lollmsPowers = {
    base: BASE,

    // What this app may use right now.
    available: function () { return request("GET", ""); },

    text: function (prompt, options) {
      var body = { prompt: prompt };
      options = options || {};
      if (options.systemPrompt) { body.system_prompt = options.systemPrompt; }
      if (options.maxTokens) { body.max_tokens = options.maxTokens; }
      if (options.temperature !== undefined) { body.temperature = options.temperature; }
      return request("POST", "/text", body).then(function (res) { return res.text; });
    },

    // Ask the viewer's vision model about one or more images (data URIs / base64).
    vision: function (prompt, options) {
      options = options || {};
      var images = options.images || (options.image ? [options.image] : []);
      var body = { prompt: prompt, images: images };
      if (options.systemPrompt) { body.system_prompt = options.systemPrompt; }
      if (options.maxTokens) { body.max_tokens = options.maxTokens; }
      if (options.temperature !== undefined) { body.temperature = options.temperature; }
      return request("POST", "/vision", body).then(function (res) { return res.text; });
    },

    // Streaming variant: calls onDelta(chunk) as tokens arrive (SSE), resolves
    // to the full text. Falls back to a single chunk if streaming is unavailable.
    visionStream: function (prompt, options, onDelta) {
      options = options || {};
      var images = options.images || (options.image ? [options.image] : []);
      var body = { prompt: prompt, images: images };
      if (options.systemPrompt) { body.system_prompt = options.systemPrompt; }
      if (options.maxTokens) { body.max_tokens = options.maxTokens; }
      if (options.temperature !== undefined) { body.temperature = options.temperature; }
      if (typeof onDelta !== "function") {
        return request("POST", "/vision", body).then(function (res) { return res.text; });
      }
      return fetch(BASE + "/vision/stream", {
        method: "POST",
        credentials: "include",
        headers: { "Content-Type": "application/json", "Accept": "text/event-stream" },
        body: JSON.stringify(body)
      }).then(function (response) {
        if (!response.ok) {
          return response.text().then(function (raw) {
            var detail = raw;
            try { detail = JSON.parse(raw).detail || raw; } catch (error) { /* keep raw */ }
            throw new Error("POST /vision/stream -> " + response.status + ": " + detail);
          });
        }
        var reader = response.body.getReader();
        var decoder = new TextDecoder();
        var buffer = "";
        var full = "";
        function pump() {
          return reader.read().then(function (result) {
            if (result.done) { return full; }
            buffer += decoder.decode(result.value, { stream: true });
            var parts = buffer.split("\\n\\n");
            buffer = parts.pop();
            for (var i = 0; i < parts.length; i++) {
              var line = parts[i].trim();
              if (!line.indexOf("data:")) {
                var payload = line.slice(5).trim();
                if (!payload || payload === "[DONE]") { continue; }
                try {
                  var event = JSON.parse(payload);
                  if (event.delta) { full += event.delta; onDelta(event.delta); }
                } catch (error) { /* ignore malformed frame */ }
              }
            }
            return pump();
          });
        }
        return pump();
      });
    },

    image: function (prompt, options) {
      var body = { prompt: prompt };
      options = options || {};
      if (options.width) { body.width = options.width; }
      if (options.height) { body.height = options.height; }
      if (options.negativePrompt) { body.negative_prompt = options.negativePrompt; }
      // Resolves to a data URI usable directly as an <img> src.
      return request("POST", "/image", body).then(function (res) { return res.image; });
    },

    video: function (prompt, options) {
      var body = { prompt: prompt };
      options = options || {};
      if (options.durationSeconds) { body.duration_seconds = options.durationSeconds; }
      if (options.width) { body.width = options.width; }
      if (options.height) { body.height = options.height; }
      return request("POST", "/video", body).then(function (res) { return res.video; });
    },

    music: function (prompt, options) {
      var body = { prompt: prompt };
      options = options || {};
      if (options.durationSeconds) { body.duration_seconds = options.durationSeconds; }
      return request("POST", "/music", body).then(function (res) { return res.audio; });
    },

    // Resolves to a Blob (audio/wav) the caller can feed to an <audio> element.
    speechBlob: function (text, options) {
      var body = { text: text };
      options = options || {};
      if (options.voice) { body.voice = options.voice; }
      if (options.model) { body.model = options.model; }
      if (options.language) { body.language = options.language; }
      return requestAudio("/speech", body);
    },

    // Convenience: resolves to an object URL (remember to revoke it).
    speechUrl: function (text, options) {
      return window.lollmsPowers.speechBlob(text, options).then(function (blob) {
        return URL.createObjectURL(blob);
      });
    },

    transcribe: function (blob, language) {
      var form = new FormData();
      form.append("audio", blob, "audio.wav");
      if (language) { form.append("language", language); }
      return fetch(BASE + "/transcribe", {
        method: "POST",
        credentials: "include",
        body: form
      }).then(function (response) {
        return response.text().then(function (raw) {
          var payload = null;
          if (raw) {
            try { payload = JSON.parse(raw); } catch (error) { payload = raw; }
          }
          if (!response.ok) {
            var detail = (payload && payload.detail) || response.statusText || "request failed";
            throw new Error("POST /transcribe -> " + response.status + ": " + detail);
          }
          return payload.text || "";
        });
      });
    },

    rag: {
      stores: function () { return request("GET", "/rag").then(function (res) { return res.datastores; }); },
      query: function (query, options) {
        options = options || {};
        var body = { query: query, datastore_id: options.datastoreId };
        if (options.topK) { body.top_k = options.topK; }
        if (options.minSimilarityPercent !== undefined) { body.min_similarity_percent = options.minSimilarityPercent; }
        if (options.mode) { body.mode = options.mode; }
        return request("POST", "/rag/query", body).then(function (res) { return res.chunks; });
      }
    }
  };

  window.appPowers = {
    owner: "__OWNER__",
    slug: "__SLUG__",
    base: BASE
  };
})();
"""


def powers_sdk_script(owner: str, slug: str) -> str:
    """Render the ``window.lollmsPowers`` client for this app."""
    base = f"/api/apps-studio/powers/{owner}/{slug}"
    return (
        _SDK_TEMPLATE
        .replace("__BASE__", base)
        .replace("__OWNER__", str(owner).replace('"', '\\"'))
        .replace("__SLUG__", str(slug).replace('"', '\\"'))
    )


# --------------------------------------------------------------------------- #
# Router
# --------------------------------------------------------------------------- #
def build_app_powers_router(router: APIRouter) -> None:
    """
    Register the power endpoints on the Apps Studio router.

    Host helpers are imported inside the endpoints, not here: this builder runs
    while ``apps_studio``'s module body is still executing.
    """

    def _authorize_project(owner_username: str, slug: str, current_user: UserAuthDetails):
        from backend.routers.apps_studio import (
            _load_project_for_any_user,
            _resolve_served_app,
        )

        project_id = _resolve_served_app(owner_username, slug)
        discussion = _load_project_for_any_user(project_id, current_user)
        return project_id, discussion

    def _guard_power(discussion, owner_username: str, slug: str, current_user, power: str) -> None:
        """
        Apply abuse guardrails before an expensive power runs.

        Order matters: the request-burst limiter fires first (cheap, in-memory),
        then the durable lifetime quota is metered, and finally the call is
        recorded in the audit ring. A disabled power is already rejected by
        `_require_power` before this runs.
        """
        from backend.routers.apps_studio_security import (
            audit_app_event,
            enforce_power_rate_limit,
            record_power_usage,
        )

        enforce_power_rate_limit(current_user.username, owner_username, slug, power)
        record_power_usage(discussion, power)
        audit_app_event(f"power:{power}", current_user.username, owner_username, slug)

    # ------------------------------------------------------------------ #
    # Introspection
    # ------------------------------------------------------------------ #
    @router.get("/powers/{owner_username}/{slug}")
    async def get_app_powers(
        owner_username: str,
        slug: str,
        current_user: UserAuthDetails = Depends(_resolve_asset_user),
    ):
        """Report which powers this app may use for the current viewer."""
        project_id, discussion = _authorize_project(owner_username, slug, current_user)
        return {
            "app": {"owner": owner_username, "slug": slug, "project_id": project_id},
            "viewer": {"username": current_user.username,
                       "is_admin": bool(getattr(current_user, "is_admin", False))},
            "powers": read_powers(discussion),
            "catalog": _catalog(),
        }

    @router.put("/apps/{project_id}/powers")
    async def update_app_powers(
        project_id: str,
        payload: PowersPayload,
        current_user: UserAuthDetails = Depends(_resolve_asset_user),
    ):
        """Owner/admin toggle for the individual powers of one app."""
        from backend.routers.apps_studio import _load_project_editable

        discussion = _load_project_editable(project_id, current_user)
        supplied = payload.model_dump(exclude_none=True)
        unknown = sorted(set(supplied) - set(POWER_KEYS))
        if unknown:
            raise HTTPException(
                status_code=400,
                detail=f"Unknown power key(s): {', '.join(unknown)}.",
            )
        updated = write_powers(discussion, supplied)
        discussion.commit()
        return {"powers": updated, "catalog": _catalog()}

    # ------------------------------------------------------------------ #
    # Text
    # ------------------------------------------------------------------ #
    @router.post("/powers/{owner_username}/{slug}/text")
    async def generate_text(
        owner_username: str,
        slug: str,
        payload: TextRequest,
        current_user: UserAuthDetails = Depends(_resolve_asset_user),
    ):
        """Generate text with the viewer's LLM binding."""
        _project_id, discussion = _authorize_project(owner_username, slug, current_user)
        _require_power(discussion, "text")
        _guard_power(discussion, owner_username, slug, current_user, "text")

        prompt = _clip_text(payload.prompt, MAX_TEXT_PROMPT_CHARS, "prompt")
        system_prompt = payload.system_prompt
        if system_prompt and len(system_prompt) > MAX_TEXT_PROMPT_CHARS:
            raise HTTPException(
                status_code=400,
                detail=f"'system_prompt' exceeds the {MAX_TEXT_PROMPT_CHARS}-character limit.",
            )
        max_tokens = payload.max_tokens or MAX_TEXT_TOKENS
        if max_tokens > MAX_TEXT_TOKENS or max_tokens < 1:
            raise HTTPException(
                status_code=400,
                detail=f"'max_tokens' must be between 1 and {MAX_TEXT_TOKENS}.",
            )
        temperature = payload.temperature if payload.temperature is not None else 0.7
        temperature = max(0.0, min(float(temperature), 2.0))

        try:
            client = await _client_for(current_user, "load_llm")
            engine = getattr(client, "llm", None)
            if engine is None:
                raise TypeError("LLM is not configured for this user.")

            call_kwargs = {
                "prompt": prompt,
                "system_prompt": system_prompt,
                "max_new_tokens": max_tokens,
                "n_predict": max_tokens,
                "temperature": temperature,
            }

            def _generate():
                # Try progressively simpler signatures; engines differ.
                for signature in (
                    {"prompt": prompt, "system_prompt": system_prompt,
                     "max_new_tokens": max_tokens, "temperature": temperature},
                    {"prompt": prompt, "system_prompt": system_prompt},
                    {"prompt": prompt},
                ):
                    try:
                        return _probe_call(
                            engine,
                            ["generate_text", "generate", "generate_content"],
                            **signature,
                        )
                    except TypeError:
                        continue
                raise TypeError("No compatible text generation method.")

            raw = await _run_in_thread(_generate)
        except HTTPException:
            raise
        except Exception as exc:
            raise _engine_error("text", exc)

        text = _coerce_text_result(raw)
        if not text.strip():
            raise HTTPException(status_code=502, detail="The text engine returned an empty result.")
        model = getattr(client, "llm_model_name", None) or getattr(client, "model_name", None)
        return {"text": text, "model": model, "max_tokens": max_tokens}

    # ------------------------------------------------------------------ #
    # Vision (image -> text)
    # ------------------------------------------------------------------ #
    @router.post("/powers/{owner_username}/{slug}/vision")
    async def generate_vision(
        owner_username: str,
        slug: str,
        payload: VisionRequest,
        current_user: UserAuthDetails = Depends(_resolve_asset_user),
    ):
        """Answer questions about one or more images with the viewer's vision LLM."""
        _project_id, discussion = _authorize_project(owner_username, slug, current_user)
        _require_power(discussion, "vision")
        _guard_power(discussion, owner_username, slug, current_user, "vision")

        prompt = _clip_text(payload.prompt, MAX_TEXT_PROMPT_CHARS, "prompt")
        images = _normalize_vision_images(payload.images)
        if not images:
            raise HTTPException(status_code=400, detail="At least one image is required for the 'vision' power.")
        system_prompt = payload.system_prompt
        if system_prompt and len(system_prompt) > MAX_TEXT_PROMPT_CHARS:
            raise HTTPException(
                status_code=400,
                detail=f"'system_prompt' exceeds the {MAX_TEXT_PROMPT_CHARS}-character limit.",
            )
        max_tokens = payload.max_tokens or MAX_TEXT_TOKENS
        if max_tokens > MAX_TEXT_TOKENS or max_tokens < 1:
            raise HTTPException(
                status_code=400,
                detail=f"'max_tokens' must be between 1 and {MAX_TEXT_TOKENS}.",
            )
        temperature = payload.temperature if payload.temperature is not None else 0.4
        temperature = max(0.0, min(float(temperature), 2.0))

        try:
            client = await _client_for(current_user, "load_llm")
            text = await _run_in_thread(
                _generate_vision, client, prompt, images, system_prompt, max_tokens, temperature
            )
        except HTTPException:
            raise
        except Exception as exc:
            raise _engine_error("vision", exc)

        if not text.strip():
            raise HTTPException(status_code=502, detail="The vision engine returned an empty result.")
        model = getattr(client, "llm_model_name", None) or getattr(client, "model_name", None)
        return {"text": text, "model": model, "max_tokens": max_tokens, "images": len(images)}

    @router.post("/powers/{owner_username}/{slug}/vision/stream")
    async def stream_vision(
        owner_username: str,
        slug: str,
        payload: VisionRequest,
        current_user: UserAuthDetails = Depends(_resolve_asset_user),
    ):
        """
        SSE variant of the vision power: yields ``data: {"delta": "..."}`` frames.

        Streaming depends on the underlying binding exposing a streaming callback;
        when it does not, the full answer is emitted as a single delta so the
        client contract stays identical either way.
        """
        _project_id, discussion = _authorize_project(owner_username, slug, current_user)
        _require_power(discussion, "vision")
        _guard_power(discussion, owner_username, slug, current_user, "vision")

        prompt = _clip_text(payload.prompt, MAX_TEXT_PROMPT_CHARS, "prompt")
        images = _normalize_vision_images(payload.images)
        if not images:
            raise HTTPException(status_code=400, detail="At least one image is required for the 'vision' power.")
        system_prompt = payload.system_prompt
        if system_prompt and len(system_prompt) > MAX_TEXT_PROMPT_CHARS:
            raise HTTPException(status_code=400, detail=f"'system_prompt' exceeds the {MAX_TEXT_PROMPT_CHARS}-character limit.")
        max_tokens = payload.max_tokens or MAX_TEXT_TOKENS
        if max_tokens > MAX_TEXT_TOKENS or max_tokens < 1:
            raise HTTPException(status_code=400, detail=f"'max_tokens' must be between 1 and {MAX_TEXT_TOKENS}.")
        temperature = payload.temperature if payload.temperature is not None else 0.4
        temperature = max(0.0, min(float(temperature), 2.0))

        client = await _client_for(current_user, "load_llm")

        async def event_source():
            loop = asyncio.get_running_loop()
            queue: "asyncio.Queue[Optional[str]]" = asyncio.Queue()

            def _on_chunk(chunk: Any) -> None:
                text_chunk = _coerce_text_result(chunk)
                if text_chunk:
                    loop.call_soon_threadsafe(queue.put_nowait, text_chunk)

            def _run():
                engine = getattr(client, "llm", None)
                if engine is None:
                    raise TypeError("LLM is not configured for this user.")
                # Try a streaming-aware call first, then fall back to the plain call.
                for signature in _vision_kwargs(prompt, images, system_prompt, max_tokens, temperature):
                    try:
                        streaming_signature = dict(signature)
                        streaming_signature["streaming"] = True
                        streaming_signature["streaming_callback"] = _on_chunk
                        return _probe_call(
                            engine,
                            ["generate_text", "generate", "generate_content"],
                            **streaming_signature,
                        )
                    except TypeError:
                        continue
                return _generate_vision(client, prompt, images, system_prompt, max_tokens, temperature)

            try:
                result = await _run_in_thread(_run)
                # If nothing streamed yet and we have a final result, emit it once.
                if queue.empty():
                    final_text = _coerce_text_result(result)
                    if final_text:
                        yield f"data: {json.dumps({'delta': final_text})}\n\n"
                while not queue.empty():
                    chunk = queue.get_nowait()
                    if chunk:
                        yield f"data: {json.dumps({'delta': chunk})}\n\n"
            except HTTPException as exc:
                yield f"data: {json.dumps({'error': exc.detail})}\n\n"
            except Exception as exc:
                error = _engine_error("vision", exc)
                yield f"data: {json.dumps({'error': error.detail})}\n\n"
            yield "data: [DONE]\n\n"

        return StreamingResponse(
            event_source(),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    # ------------------------------------------------------------------ #
    # Image
    # ------------------------------------------------------------------ #
    @router.post("/powers/{owner_username}/{slug}/image")
    async def generate_image(
        owner_username: str,
        slug: str,
        payload: ImageRequest,
        current_user: UserAuthDetails = Depends(_resolve_asset_user),
    ):
        """Generate an image and return it as a base64 data URI."""
        _project_id, discussion = _authorize_project(owner_username, slug, current_user)
        _require_power(discussion, "image")
        _guard_power(discussion, owner_username, slug, current_user, "image")

        prompt = _clip_text(payload.prompt, MAX_TEXT_PROMPT_CHARS, "prompt")
        width = _clamp_dim(payload.width, 512)
        height = _clamp_dim(payload.height, 512)

        try:
            client = await _client_for(current_user, "load_tti")
            engine = getattr(client, "tti", None)
            if engine is None:
                raise TypeError("Text-to-image is not configured for this user.")

            def _generate():
                for signature in (
                    {"prompt": prompt, "width": width, "height": height},
                    {"prompt": prompt},
                ):
                    try:
                        return _probe_call(engine, ["generate_image", "generate"], **signature)
                    except TypeError:
                        continue
                raise TypeError("No compatible image generation method.")

            raw = await _run_in_thread(_generate)
        except HTTPException:
            raise
        except Exception as exc:
            raise _engine_error("image", exc)

        try:
            data, mime = _normalize_media(raw, "image/png")
        except ValueError as exc:
            trace_exception(exc)
            raise HTTPException(status_code=502, detail=f"Image engine returned no usable data: {exc}")

        return {"image": _to_data_uri(data, mime), "mime": mime, "width": width, "height": height}

    # ------------------------------------------------------------------ #
    # Video
    # ------------------------------------------------------------------ #
    @router.post("/powers/{owner_username}/{slug}/video")
    async def generate_video(
        owner_username: str,
        slug: str,
        payload: VideoRequest,
        current_user: UserAuthDetails = Depends(_resolve_asset_user),
    ):
        """Generate a short video; returns a data URI (or a provider URL)."""
        _project_id, discussion = _authorize_project(owner_username, slug, current_user)
        _require_power(discussion, "video")
        _guard_power(discussion, owner_username, slug, current_user, "video")

        prompt = _clip_text(payload.prompt, MAX_TEXT_PROMPT_CHARS, "prompt")
        duration = payload.duration_seconds
        width = _clamp_dim(payload.width, 512)
        height = _clamp_dim(payload.height, 512)

        try:
            client = await _client_for(current_user, "load_ttv")
            engine = getattr(client, "ttv", None)
            if engine is None:
                raise TypeError("Text-to-video is not configured for this user.")

            def _generate():
                base_kwargs: Dict[str, Any] = {"prompt": prompt}
                if duration:
                    base_kwargs["duration_seconds"] = duration
                    base_kwargs["duration"] = duration
                base_kwargs["width"] = width
                base_kwargs["height"] = height
                try:
                    return _probe_call(engine, ["generate_video", "generate"], **base_kwargs)
                except TypeError:
                    return _probe_call(engine, ["generate_video", "generate"], prompt=prompt)

            raw = await _run_in_thread(_generate)
        except HTTPException:
            raise
        except Exception as exc:
            raise _engine_error("video", exc)

        # Video providers may return a URL rather than bytes.
        if isinstance(raw, str) and re.match(r"^https?://", raw.strip()):
            return {"video": raw.strip(), "kind": "url"}

        try:
            data, mime = _normalize_media(raw, "video/mp4")
        except ValueError as exc:
            trace_exception(exc)
            raise HTTPException(status_code=502, detail=f"Video engine returned no usable data: {exc}")

        return {"video": _to_data_uri(data, mime), "mime": mime, "kind": "data"}

    # ------------------------------------------------------------------ #
    # Music
    # ------------------------------------------------------------------ #
    @router.post("/powers/{owner_username}/{slug}/music")
    async def generate_music(
        owner_username: str,
        slug: str,
        payload: MusicRequest,
        current_user: UserAuthDetails = Depends(_resolve_asset_user),
    ):
        """Generate music and return it as a base64 data URI."""
        _project_id, discussion = _authorize_project(owner_username, slug, current_user)
        _require_power(discussion, "music")
        _guard_power(discussion, owner_username, slug, current_user, "music")

        prompt = _clip_text(payload.prompt, MAX_TEXT_PROMPT_CHARS, "prompt")
        duration = payload.duration_seconds

        try:
            client = await _client_for(current_user, "load_ttm")
            engine = getattr(client, "ttm", None)
            if engine is None:
                raise TypeError("Text-to-music is not configured for this user.")

            def _generate():
                if duration:
                    try:
                        return _probe_call(
                            engine, ["generate_music", "generate"],
                            prompt=prompt, duration_seconds=duration,
                        )
                    except TypeError:
                        pass
                return _probe_call(engine, ["generate_music", "generate"], prompt=prompt)

            raw = await _run_in_thread(_generate)
        except HTTPException:
            raise
        except Exception as exc:
            raise _engine_error("music", exc)

        try:
            data, mime = _normalize_media(raw, "audio/mpeg")
        except ValueError as exc:
            trace_exception(exc)
            raise HTTPException(status_code=502, detail=f"Music engine returned no usable data: {exc}")

        return {"audio": _to_data_uri(data, mime), "mime": mime}

    # ------------------------------------------------------------------ #
    # Speech (text-to-speech)
    # ------------------------------------------------------------------ #
    @router.post("/powers/{owner_username}/{slug}/speech")
    async def generate_speech(
        owner_username: str,
        slug: str,
        payload: SpeechRequest,
        current_user: UserAuthDetails = Depends(_resolve_asset_user),
    ):
        """Synthesize speech from text and stream the audio bytes back."""
        _project_id, discussion = _authorize_project(owner_username, slug, current_user)
        _require_power(discussion, "speech")
        _guard_power(discussion, owner_username, slug, current_user, "speech")

        raw_text = _clip_text(payload.text, MAX_TTS_CHARS, "text")
        try:
            from backend.generation.tts import _clean_text_for_tts, _normalize_raw_tts_output
        except Exception as exc:
            trace_exception(exc)
            raise HTTPException(status_code=502, detail="Speech synthesis is unavailable on this server.")

        cleaned = _clean_text_for_tts(raw_text)
        if not cleaned:
            raise HTTPException(status_code=400, detail="Input text for speech is empty after cleaning.")

        try:
            client = await _client_for(current_user, "load_tts")
            engine = getattr(client, "tts", None)
            if engine is None:
                raise TypeError("Text-to-speech is not configured for this user.")

            def _generate():
                call_kwargs: Dict[str, Any] = {"text": cleaned}
                if payload.voice:
                    call_kwargs["voice"] = payload.voice
                if payload.model:
                    call_kwargs["model"] = payload.model
                if payload.language:
                    call_kwargs["language"] = payload.language
                try:
                    return _probe_call(engine, ["generate_audio", "generate"], **call_kwargs)
                except TypeError:
                    return _probe_call(engine, ["generate_audio", "generate"], text=cleaned)

            raw = await _run_in_thread(_generate)
        except HTTPException:
            raise
        except Exception as exc:
            raise _engine_error("speech", exc)

        try:
            audio_bytes = _normalize_raw_tts_output(raw)
        except Exception as exc:
            trace_exception(exc)
            raise HTTPException(status_code=502, detail=f"Speech engine returned no usable audio: {exc}")

        return Response(
            content=audio_bytes,
            media_type="audio/wav",
            headers={"Content-Disposition": "attachment; filename=app_speech.wav"},
        )

    # ------------------------------------------------------------------ #
    # Speech-to-text
    # ------------------------------------------------------------------ #
    @router.post("/powers/{owner_username}/{slug}/transcribe")
    async def transcribe_audio(
        owner_username: str,
        slug: str,
        audio: UploadFile = File(...),
        language: Optional[str] = Form(default=None),
        current_user: UserAuthDetails = Depends(_resolve_asset_user),
    ):
        """Transcribe an uploaded audio clip to text."""
        _project_id, discussion = _authorize_project(owner_username, slug, current_user)
        _require_power(discussion, "transcribe")
        _guard_power(discussion, owner_username, slug, current_user, "transcribe")

        try:
            audio_bytes = await audio.read()
        except Exception as exc:
            trace_exception(exc)
            raise HTTPException(status_code=400, detail="Could not read the uploaded audio.")
        finally:
            try:
                await audio.close()
            except Exception:
                pass

        if not audio_bytes:
            raise HTTPException(status_code=400, detail="The uploaded audio is empty.")
        if len(audio_bytes) > MAX_STT_BYTES:
            raise HTTPException(
                status_code=413,
                detail=f"Audio exceeds the {MAX_STT_BYTES // (1024 * 1024)} MB limit.",
            )

        try:
            client = await _client_for(current_user, "load_stt")
            engine = getattr(client, "stt", None)
            if engine is None:
                raise TypeError("Speech-to-text is not configured for this user.")

            def _generate():
                for method_name in ("transcribe_audio", "transcribe", "transcribe_file"):
                    method = getattr(engine, method_name, None)
                    if not callable(method):
                        continue
                    if language:
                        try:
                            return method(audio_bytes, language=language)
                        except TypeError:
                            pass
                    return method(audio_bytes)
                raise TypeError("Engine exposes no transcription method.")

            raw = await _run_in_thread(_generate)
        except HTTPException:
            raise
        except Exception as exc:
            raise _engine_error("transcribe", exc)

        return {"text": _coerce_transcript(raw), "language": language}

    # ------------------------------------------------------------------ #
    # RAG
    # ------------------------------------------------------------------ #
    @router.get("/powers/{owner_username}/{slug}/rag")
    async def list_rag_datastores(
        owner_username: str,
        slug: str,
        current_user: UserAuthDetails = Depends(_resolve_asset_user),
        db: Session = Depends(get_db),
    ):
        """The datastores this viewer may query (permission-filtered)."""
        _project_id, discussion = _authorize_project(owner_username, slug, current_user)
        _require_power(discussion, "rag")
        _guard_power(discussion, owner_username, slug, current_user, "rag")

        # Mirror backend/routers/stores.py::list_my_datastores: owned stores plus
        # stores shared with this user, deduplicated by id.
        from backend.db.models.datastore import (
            DataStore as DBDataStore,
            SharedDataStoreLink as DBSharedDataStoreLink,
        )
        from backend.db.models.user import User as DBUser
        from sqlalchemy.orm import joinedload

        try:
            user_db_record = db.query(DBUser).filter(DBUser.username == current_user.username).first()
            if not user_db_record:
                raise HTTPException(status_code=404, detail="User record not found.")

            datastores: List[Dict[str, Any]] = []
            seen: set = set()

            owned = (
                db.query(DBDataStore)
                .filter(DBDataStore.owner_user_id == user_db_record.id)
                .order_by(DBDataStore.name)
                .all()
            )
            for ds in owned:
                seen.add(ds.id)
                datastores.append({
                    "id": ds.id,
                    "name": ds.name,
                    "description": ds.description,
                    "permission_level": "owner",
                })

            shared = (
                db.query(DBSharedDataStoreLink, DBDataStore)
                .join(DBDataStore, DBSharedDataStoreLink.datastore_id == DBDataStore.id)
                .filter(DBSharedDataStoreLink.shared_with_user_id == user_db_record.id)
                .order_by(DBDataStore.name)
                .options(joinedload(DBSharedDataStoreLink.datastore).joinedload(DBDataStore.owner))
                .all()
            )
            for link, ds in shared:
                if ds.id in seen:
                    continue
                seen.add(ds.id)
                owner_name = ds.owner.username if getattr(ds, "owner", None) else None
                datastores.append({
                    "id": ds.id,
                    "name": ds.name,
                    "description": ds.description,
                    "permission_level": link.permission_level,
                    "owner_username": owner_name,
                })
        except HTTPException:
            raise
        except Exception as exc:
            trace_exception(exc)
            raise HTTPException(status_code=502, detail=f"Could not list datastores: {exc}")

        return {"datastores": datastores, "count": len(datastores)}

    @router.post("/powers/{owner_username}/{slug}/rag/query")
    async def query_rag(
        owner_username: str,
        slug: str,
        payload: RagQueryRequest,
        current_user: UserAuthDetails = Depends(_resolve_asset_user),
        db: Session = Depends(get_db),
    ):
        """Retrieve the most relevant chunks from a datastore the viewer can read."""
        _project_id, discussion = _authorize_project(owner_username, slug, current_user)
        _require_power(discussion, "rag")
        _guard_power(discussion, owner_username, slug, current_user, "rag")

        query_text = _clip_text(payload.query, MAX_RAG_QUERY_CHARS, "query")
        datastore_id = _safe_datastore_id(payload.datastore_id)
        top_k = _clamp_top_k(payload.top_k, 5)
        min_similarity = payload.min_similarity_percent
        if min_similarity is None:
            min_similarity = 0.0
        min_similarity = max(0.0, min(float(min_similarity), 100.0))

        def _retrieve():
            ss = get_safe_store_instance(current_user.username, datastore_id, db)
            with ss:
                if payload.mode == "hybrid" and hasattr(ss, "hybrid_query"):
                    try:
                        return ss.hybrid_query(
                            query_text=query_text,
                            top_k=top_k,
                            min_similarity_percent=min_similarity,
                        )
                    except TypeError:
                        try:
                            return ss.hybrid_query(query_text=query_text, top_k=top_k)
                        except TypeError:
                            pass
                try:
                    return ss.query(
                        query_text,
                        top_k=top_k,
                        min_similarity_percent=min_similarity,
                    )
                except TypeError:
                    return ss.query(query_text, top_k=top_k)

        try:
            chunks = await _run_in_thread(_retrieve)
        except HTTPException:
            raise
        except PermissionError as exc:
            trace_exception(exc)
            raise HTTPException(status_code=403, detail="You do not have access to this datastore.")
        except Exception as exc:
            raise _engine_error("rag", exc)

        # Only surface the fields an app needs; never leak internal paths.
        cleaned: List[Dict[str, Any]] = []
        for chunk in chunks or []:
            if not isinstance(chunk, dict):
                continue
            cleaned.append({
                "text": chunk.get("chunk_text") or chunk.get("content") or chunk.get("text") or "",
                "score": chunk.get("similarity_percent")
                or chunk.get("relevance_score")
                or chunk.get("fused_score"),
                "document": chunk.get("document_title")
                or Path(str(chunk.get("file_path") or "")).name
                or None,
                "metadata": chunk.get("metadata") or chunk.get("document_metadata") or {},
            })

        return {"chunks": cleaned, "count": len(cleaned), "datastore_id": datastore_id, "top_k": top_k}