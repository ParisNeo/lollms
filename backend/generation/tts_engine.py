
"""
Capability layer for local audio engines (audio.cpp TTS / STT and friends).

The Voice Studio previously spoke to ``lc.tts.generate_audio(text, voice=<path>)``
directly, which mis-used the audio.cpp binding: the reference clip was passed as
``voice`` (a preset voice id) instead of ``reference_audio`` and no ``model`` /
``task`` was ever forwarded.  This module centralises every engine call behind
feature-detected wrappers so that:

* audio.cpp specifics (shared daemon status, family/model ids, preset voices,
  voice cloning, device pinning, runtime/model installation, diagnostics) are
  reachable from the studio;
* other bindings (remote TTS APIs, whisper STT, …) keep working because each
  helper checks whether the underlying method exists and degrades gracefully.

Nothing in here raises for a missing capability — callers receive a structured
dict describing what the engine supports.  Real failures are captured as
``"error"`` fields and, for synthesis, re-raised to the caller.
"""
from __future__ import annotations

import base64
import inspect
import io
import logging
from pathlib import Path
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)

# Binding methods that may or may not exist depending on the binding family.
_TTS_PROBE_METHODS = (
    "list_models",
    "list_voices",
    # Profile-aware voice hook + default-voice selection (binding contract §1.2)
    "list_voices_for_profile",
    "set_voice",
    # Custom/cloned voice management on the binding itself
    "upload_voice",
    "delete_voice",
    "list_zoo_models",
    "list_installed_models",
    "list_cloning_models",
    "supports_cloning",
    "clone_voice",
    "get_zoo",
    "is_local",
    "is_server_running",
    "has_active_resources",
    # Resource contract: free memory for a loaded model
    "unload_model",
    "release_resources",
    "install_model",
    "resource_port",
    "resource_footprint",
    "resource_priority",
    "resource_unload_endpoint",
    "check_installation",
    "list_devices",
    "set_device",
    "get_loaded_models",
    "is_model_loaded",
    "get_server_logs",
    "get_last_error",
)


def _has(obj: Any, name: str) -> bool:
    return obj is not None and callable(getattr(obj, name, None))


def _safe_call(obj: Any, name: str, default: Any = None, **kwargs: Any) -> Any:
    """Call ``obj.<name>(**kwargs)`` if it exists, swallowing errors.

    ``default`` is returned for a missing method or any exception; errors are
    logged at debug level so a misbehaving optional capability never takes the
    studio down.
    """
    if not _has(obj, name):
        return default
    method = getattr(obj, name)
    try:
        try:
            signature = inspect.signature(method)
        except (TypeError, ValueError):
            signature = None
        if signature is not None:
            accepts_var_kw = any(
                p.kind == inspect.Parameter.VAR_KEYWORD
                for p in signature.parameters.values()
            )
            if not accepts_var_kw:
                kwargs = {k: v for k, v in kwargs.items() if k in signature.parameters}
        return method(**kwargs) if kwargs else method()
    except Exception as exc:  # pragma: no cover - defensive
        logger.debug("Engine capability %s failed: %s", name, exc)
        return default


def _safe_positional(obj: Any, name: str, *args: Any, default: Any = None, **kwargs: Any) -> Any:
    if not _has(obj, name):
        return default
    method = getattr(obj, name)
    try:
        return method(*args, **kwargs)
    except Exception as exc:  # pragma: no cover - defensive
        logger.debug("Engine capability %s failed: %s", name, exc)
        return default


# --------------------------------------------------------------------------
# engine identification / status
# --------------------------------------------------------------------------

def _binding_class_name(engine: Any) -> Optional[str]:
    return type(engine).__name__ if engine is not None else None


def engine_status(engine: Any) -> Dict[str, Any]:
    """Describe the TTS/STT engine bound to a lollms_client instance.

    Returns capability flags plus, when the binding is a local shared daemon
    (audio.cpp), live daemon state: running, port, footprint, priority.
    """
    if engine is None:
        return {"available": False, "reason": "No engine configured."}

    class_name = _binding_class_name(engine)
    is_audio_cpp = "AudioCpp" in (class_name or "")
    is_local = bool(_safe_call(engine, "is_local", default=is_audio_cpp))

    capabilities = {name: _has(engine, name) for name in _TTS_PROBE_METHODS}

    status: Dict[str, Any] = {
        "available": True,
        "binding": class_name,
        "is_local": is_local,
        "is_audio_cpp": is_audio_cpp,
        "capabilities": capabilities,
    }

    if capabilities.get("is_server_running"):
        running = _safe_call(engine, "is_server_running", default=False)
        status["daemon"] = {
            "supported": True,
            "running": bool(running),
            "port": _safe_call(engine, "resource_port", default=None),
            "has_active_resources": bool(_safe_call(engine, "has_active_resources", default=False)),
            "unload_endpoint": _safe_call(engine, "resource_unload_endpoint", default=None),
            "priority": _safe_call(engine, "resource_priority", default=None),
            "footprint": _coerce_footprint(_safe_call(engine, "resource_footprint", default=None)),
        }
    else:
        status["daemon"] = {"supported": False}

    try:
        status["loaded_models"] = _coerce_str_list(_safe_call(engine, "get_loaded_models", default=[]))
    except Exception:
        status["loaded_models"] = []

    status["model_loaded"] = bool(_safe_call(engine, "is_model_loaded", default=False))
    status["has_active_resources"] = bool(_safe_call(engine, "has_active_resources", default=False))

    last_error = _safe_call(engine, "get_last_error", default=None)
    if last_error:
        status["last_error"] = str(last_error)

    return status


def _coerce_footprint(fp: Any) -> Any:
    if fp is None:
        return None
    if isinstance(fp, dict):
        return fp
    data: Dict[str, Any] = {}
    for attr in ("vram_bytes", "ram_bytes", "vram_mb", "ram_mb", "description", "notes"):
        if hasattr(fp, attr):
            value = getattr(fp, attr)
            if callable(value):
                try:
                    value = value()
                except Exception:
                    continue
            if not callable(value):
                data[attr] = value
    return data or str(fp)


def _coerce_str_list(value: Any) -> List[str]:
    if value is None:
        return []
    if isinstance(value, dict):
        # zoo entries: keep ids / names
        result = []
        for item in value.values():
            if isinstance(item, dict):
                ident = item.get("id") or item.get("name")
                if ident:
                    result.append(str(ident))
            else:
                result.append(str(item))
        return result
    if isinstance(value, (list, tuple, set)):
        result = []
        for item in value:
            if isinstance(item, dict):
                ident = item.get("id") or item.get("name")
                if ident:
                    result.append(str(ident))
            else:
                result.append(str(item))
        return result
    if isinstance(value, str):
        return [value]
    return []


# --------------------------------------------------------------------------
# catalog: models / voices / cloning / devices / runtime
# --------------------------------------------------------------------------

def list_models(engine: Any) -> Dict[str, Any]:
    """Installable / installed model ids (never voices)."""
    if engine is None:
        return {"models": [], "installed": [], "zoo": [], "available": False}
    models = _coerce_str_list(_safe_call(engine, "list_models", default=[]))
    installed = _coerce_str_list(_safe_call(engine, "list_installed_models", default=[]))
    zoo = _coerce_str_list(_safe_call(engine, "list_zoo_models", default=[]))
    cloning = _coerce_str_list(_safe_call(engine, "list_cloning_models", default=[]))
    return {
        "available": bool(models or installed or zoo),
        "models": models,
        "installed": installed,
        "zoo": zoo,
        "cloning_models": cloning,
    }


def list_voices(engine: Any, model: Optional[str] = None, profile: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Preset voices of the active (or requested) model.

    ``list_voices_for_profile(profile)`` is the profile-aware hook mandated by
    the binding contract (docs §1.2) and is preferred when the binding provides
    it and a profile was supplied; otherwise we fall back to ``list_voices``.
    """
    if engine is None:
        return {"voices": [], "model": model, "available": False}
    voices: List[str] = []
    if profile and _has(engine, "list_voices_for_profile"):
        voices = _coerce_str_list(_safe_call(engine, "list_voices_for_profile", default=[], profile=profile))
    if not voices and model and _has(engine, "list_voices"):
        voices = _coerce_str_list(_safe_call(engine, "list_voices", default=[], model=model))
    if not voices:
        voices = _coerce_str_list(_safe_call(engine, "list_voices", default=[]))
    return {"voices": voices, "model": model, "available": bool(voices),
            "profile_aware": _has(engine, "list_voices_for_profile")}


def set_voice(engine: Any, voice: Optional[str], profile: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Select the default voice for the binding/profile (docs §1.2).

    Returns the binding's rich envelope when it provides one (including the
    ``outputs`` options block a UI can use to refresh its voice dropdown), or a
    compact ``{status, voice}`` fallback.
    """
    if engine is None or not _has(engine, "set_voice"):
        return {"supported": False, "status": False, "message": "This TTS binding does not support set_voice."}
    result = _safe_call(engine, "set_voice", default=None, voice=voice, profile=profile)
    if isinstance(result, dict):
        payload = dict(result)
        payload.setdefault("supported", True)
        payload.setdefault("voice", voice)
        return payload
    return {"supported": True, "status": bool(result) if result is not None else True, "voice": voice}


def upload_voice(engine: Any, path: str, name: Optional[str] = None) -> Dict[str, Any]:
    """Register a custom/cloned voice with the binding itself (XTTS, voxtral…)."""
    if engine is None or not _has(engine, "upload_voice"):
        return {"supported": False, "ok": False}
    if not path or not Path(path).exists():
        return {"supported": True, "ok": False, "error": "Reference audio file not found."}
    result = _safe_call(engine, "upload_voice", default=None, path=path, name=name)
    return {"supported": True, "ok": result is not False and result is not None, "details": result}


def delete_voice(engine: Any, name: str) -> Dict[str, Any]:
    """Remove a custom voice previously registered with the binding."""
    if engine is None or not _has(engine, "delete_voice"):
        return {"supported": False, "ok": False}
    if not name:
        return {"supported": True, "ok": False, "error": "Voice name is required."}
    result = _safe_call(engine, "delete_voice", default=None, name=name)
    return {"supported": True, "ok": result is not False and result is not None, "details": result}


def unload_model(engine: Any, model_name: Optional[str] = None) -> Dict[str, Any]:
    """Free the loaded model's memory (binding resource contract, docs §1.3)."""
    if engine is None:
        return {"supported": False, "ok": False}
    if _has(engine, "unload_model"):
        ok = _safe_call(engine, "unload_model", default=False, model_name=model_name)
        return {"supported": True, "ok": bool(ok)}
    if _has(engine, "release_resources"):
        ok = _safe_call(engine, "release_resources", default=False)
        return {"supported": True, "ok": bool(ok)}
    return {"supported": False, "ok": False}


def supports_cloning(engine: Any, model: Optional[str] = None) -> bool:
    if engine is None:
        return False
    if _has(engine, "supports_cloning"):
        value = _safe_call(engine, "supports_cloning", default=None, model=model)
        if value is not None:
            return bool(value)
    if model:
        cloning = list_models(engine).get("cloning_models") or []
        if model in cloning:
            return True
    return _has(engine, "clone_voice")


def list_devices(engine: Any) -> Dict[str, Any]:
    if engine is None or not _has(engine, "list_devices"):
        return {"supported": False, "devices": {}}
    raw = _safe_call(engine, "list_devices", default={}, as_json=True)
    return {"supported": True, "devices": raw or {}}


def check_runtime(engine: Any) -> Dict[str, Any]:
    if engine is None or not _has(engine, "check_installation"):
        return {"supported": False, "ok": None}
    result = _safe_call(engine, "check_installation", default=None)
    return {"supported": True, "ok": bool(result) if isinstance(result, bool) else result, "details": result}


def get_zoo(engine: Any) -> List[Dict[str, Any]]:
    if engine is None:
        return []
    zoo = _safe_call(engine, "get_zoo", default=[])
    if isinstance(zoo, dict):
        zoo = list(zoo.values())
    if not isinstance(zoo, list):
        return []
    cleaned: List[Dict[str, Any]] = []
    for idx, entry in enumerate(zoo):
        if isinstance(entry, dict):
            item = dict(entry)
            item.setdefault("index", idx)
            cleaned.append(item)
    return cleaned


# --------------------------------------------------------------------------
# daemon lifecycle (shared-node service doctrine)
# --------------------------------------------------------------------------

def ensure_daemon(engine: Any, model: Optional[str] = None, timeout_s: float = 45.0) -> Dict[str, Any]:
    if engine is None or not _has(engine, "ensure_server_is_running"):
        return {"supported": False, "ok": False}
    state = _safe_call(engine, "ensure_server_is_running", default=None, model=model, timeout_s=timeout_s)
    running = bool(_safe_call(engine, "is_server_running", default=False))
    return {
        "supported": True,
        "ok": bool(running),
        "state": state,
        "running": running,
        "port": _safe_call(engine, "resource_port", default=None),
    }


def shutdown_daemon(engine: Any) -> Dict[str, Any]:
    if engine is None:
        return {"supported": False, "ok": False}
    if _has(engine, "shutdown_server"):
        ok = _safe_call(engine, "shutdown_server", default=False)
        return {"supported": True, "ok": bool(ok)}
    if _has(engine, "release_resources"):
        ok = _safe_call(engine, "release_resources", default=False)
        return {"supported": True, "ok": bool(ok)}
    return {"supported": False, "ok": False}


# --------------------------------------------------------------------------
# installation helpers (runtime, zoo model, espeak, device pinning)
# --------------------------------------------------------------------------

def install_runtime(engine: Any, accelerator: Optional[str] = None, force: bool = False) -> Dict[str, Any]:
    if engine is None or not _has(engine, "install_runtime"):
        return {"supported": False, "ok": False}
    result = _safe_call(engine, "install_runtime", default=None, force=force, accelerator=accelerator)
    return {"supported": True, "ok": bool(result), "details": result}


def install_espeak(engine: Any) -> Dict[str, Any]:
    if engine is None or not _has(engine, "install_espeak"):
        return {"supported": False, "ok": False}
    result = _safe_call(engine, "install_espeak", default=None)
    return {"supported": True, "ok": bool(result), "details": result}


def install_model(engine: Any, identifier: Any = None, index: Optional[int] = None) -> Dict[str, Any]:
    """Install a zoo model by id or zoo index.

    The simplified backend historically passes the integer list position; the
    audio.cpp bindings accept an int / numeric string / model id, so we forward
    the value that was supplied.
    """
    if engine is None:
        return {"supported": False, "ok": False}
    if index is not None and _has(engine, "download_from_zoo"):
        result = _safe_call(engine, "download_from_zoo", default=None, index=index)
        return {"supported": True, "ok": bool(result), "details": result}
    target = identifier
    if target is None:
        return {"supported": True, "ok": False, "error": "No model identifier supplied."}
    if _has(engine, "install_model"):
        result = _safe_call(engine, "install_model", default=None, model_name=target)
        return {"supported": True, "ok": bool(result), "details": result}
    if _has(engine, "download_model"):
        result = _safe_call(engine, "download_model", default=None, model_name=target)
        return {"supported": True, "ok": bool(result), "details": result}
    if _has(engine, "download_from_zoo"):
        result = _safe_call(engine, "download_from_zoo", default=None, model_name=target)
        return {"supported": True, "ok": bool(result), "details": result}
    return {"supported": False, "ok": False}


def set_device(engine: Any, backend: Optional[str] = None, device: Optional[int] = None,
               device_name: Optional[str] = None, threads: Optional[int] = None) -> Dict[str, Any]:
    if engine is None or not _has(engine, "set_device"):
        return {"supported": False, "ok": False}
    result = _safe_call(
        engine, "set_device", default=None,
        backend=backend, device=device, device_name=device_name, threads=threads,
    )
    return {"supported": True, "ok": bool(result), "details": result}


# --------------------------------------------------------------------------
# synthesis (preset voices, clone references, model family routing)
# --------------------------------------------------------------------------

def _stringify_audio(raw: Any) -> bytes:
    if isinstance(raw, (bytes, bytearray)):
        return bytes(raw)
    if hasattr(raw, "read") and callable(raw.read):
        data = raw.read()
        return bytes(data) if isinstance(data, (bytes, bytearray)) else str(data).encode()
    if isinstance(raw, io.BytesIO):
        return raw.getvalue()
    raise ValueError("TTS engine did not return audio bytes.")


def synthesize(
    engine: Any,
    text: str,
    *,
    model: Optional[str] = None,
    voice: Optional[str] = None,
    reference_audio: Optional[str] = None,
    reference_text: Optional[str] = None,
    language: Optional[str] = None,
    task: Optional[str] = None,
    speed: Optional[float] = None,
    instruct: Optional[str] = None,
    instructions: Optional[str] = None,
    response_format: Optional[str] = None,
    temperature: Optional[float] = None,
    top_p: Optional[float] = None,
    stream: Optional[bool] = None,
) -> Dict[str, Any]:
    """Synthesise ``text`` and return ``{audio_bytes, meta}``.

    * A ``reference_audio`` path (or explicit ``task='clon'``) triggers voice
      cloning; the reference clip is forwarded as ``reference_audio``, NOT as
      ``voice``.  ``voice`` is reserved for preset voice ids of the model.
    * ``model`` should be the family / zoo id the engine expects; the caller
      resolves it from the profile.
    * The call is feature-detected: the base binding only promises
      ``generate_audio(text, voice=None, **kwargs)``.
    """
    if engine is None:
        raise RuntimeError("TTS engine is not available.")

    kwargs: Dict[str, Any] = {}
    if reference_audio:
        kwargs["reference_audio"] = reference_audio
        # A reference clip implies cloning unless an explicit task says otherwise.
        if not task:
            task = "clon"
    if reference_text:
        kwargs["reference_text"] = reference_text
    if task:
        kwargs["task"] = task
    if model:
        kwargs["model"] = model
    if language:
        kwargs["language"] = language
    if speed is not None and speed != 1.0:
        kwargs["speed"] = speed
    if instruct:
        kwargs["instruct"] = instruct
    if instructions:
        kwargs["instructions"] = instructions
    if response_format:
        kwargs["response_format"] = response_format
    if temperature is not None:
        kwargs["temperature"] = temperature
    if top_p is not None:
        kwargs["top_p"] = top_p
    if stream is not None:
        kwargs["stream"] = bool(stream)

    method = getattr(engine, "generate_audio", None) or getattr(engine, "text_to_speech", None)
    if not callable(method):
        raise RuntimeError("TTS engine does not implement generate_audio().")

    try:
        signature = inspect.signature(method)
        accepts_var_kw = any(
            p.kind == inspect.Parameter.VAR_KEYWORD for p in signature.parameters.values()
        )
        if not accepts_var_kw:
            kwargs = {k: v for k, v in kwargs.items() if k in signature.parameters}
    except (TypeError, ValueError):
        pass

    raw = method(text=text, voice=voice, **kwargs)
    audio_bytes = _stringify_audio(raw)

    meta = {
        "model": model,
        "voice": voice,
        "task": task or ("clon" if reference_audio else "tts"),
        "language": language,
        "cloning": bool(reference_audio),
        "bytes": len(audio_bytes),
    }
    try:
        last_model_info = getattr(engine, "last_model_info", None)
        if isinstance(last_model_info, dict):
            meta["engine_info"] = last_model_info
    except Exception:
        pass
    return {"audio_bytes": audio_bytes, "meta": meta, "audio_b64": base64.b64encode(audio_bytes).decode("ascii")}


def clone_voice(
    engine: Any,
    text: str,
    reference_audio: str,
    reference_text: Optional[str] = None,
    *,
    model: Optional[str] = None,
    language: Optional[str] = None,
) -> Dict[str, Any]:
    """Best-effort voice cloning: prefer ``clone_voice``, fall back to
    ``generate_audio`` with ``reference_audio`` + ``task='clon'``."""
    if engine is None:
        raise RuntimeError("TTS engine is not available.")
    if not reference_audio or not Path(reference_audio).exists():
        raise ValueError("A reference audio file is required for voice cloning.")

    if _has(engine, "clone_voice"):
        try:
            raw = _safe_positional(
                engine, "clone_voice",
                text, reference_audio, reference_text,
                default=None,
                model=model, language=language,
            )
            if raw is not None:
                audio_bytes = _stringify_audio(raw)
                return {"audio_bytes": audio_bytes, "audio_b64": base64.b64encode(audio_bytes).decode("ascii"),
                        "meta": {"model": model, "language": language, "cloning": True, "task": "clon"}}
        except Exception as exc:
            logger.debug("clone_voice helper failed, falling back to generate_audio: %s", exc)

    return synthesize(
        engine, text,
        model=model,
        reference_audio=reference_audio,
        reference_text=reference_text,
        language=language,
        task="clon",
    )
