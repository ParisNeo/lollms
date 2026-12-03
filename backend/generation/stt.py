
# backend/routers/discussion/generation/stt.py
import asyncio
import os
import tempfile
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Dict, List
from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, Form
from sqlalchemy.orm import Session
from ascii_colors import ASCIIColors, trace_exception

from backend.session import get_current_active_user, async_build_lollms_client_from_params
from backend.models.user import UserAuthDetails


def _call_transcribe(method, payload, language=None):
    """Call an STT method, forwarding ``language`` only when it is provided and
    the method actually accepts it (keeps compatibility with engines that do
    not declare a ``language`` kwarg)."""
    if language:
        try:
            return method(payload, language=language)
        except TypeError:
            pass
    return method(payload)


def _execute_transcription(stt_engine, audio_bytes: bytes, language: str = None) -> str:
    """Transcribe raw ``audio_bytes`` using the given STT engine.

    Tries the in-memory helpers first (``transcribe_audio`` / ``transcribe``),
    then falls back to writing the bytes to a temp file and passing its path,
    which is what several backends require. An optional ``language`` hint is
    forwarded when the backend supports it.
    """
    in_memory_error = None
    for method_name in ("transcribe_audio", "transcribe"):
        method = getattr(stt_engine, method_name, None)
        if not callable(method):
            continue
        try:
            result = _call_transcribe(method, audio_bytes, language)
            return _coerce_transcript(result)
        except Exception as exc:
            in_memory_error = exc

    tmp_path = None
    try:
        with tempfile.NamedTemporaryFile(delete=False, suffix=".wav") as tmp:
            tmp.write(audio_bytes)
            tmp_path = tmp.name

        for method_name in ("transcribe_audio", "transcribe"):
            method = getattr(stt_engine, method_name, None)
            if not callable(method):
                continue
            try:
                result = _call_transcribe(method, tmp_path, language)
                return _coerce_transcript(result)
            except Exception as exc:
                in_memory_error = exc
    finally:
        if tmp_path and os.path.exists(tmp_path):
            try:
                os.unlink(tmp_path)
            except Exception:
                pass

    if in_memory_error:
        raise in_memory_error
    return ""


def _coerce_transcript(result: Any) -> str:
    """Extract plain text from the various shapes an STT engine may return."""
    if isinstance(result, str):
        return result
    if isinstance(result, dict):
        return str(result.get("text") or result.get("transcript") or "")
    return str(result or "")


def _execute_diarization(stt_engine, audio_bytes: bytes, voice_samples=None, language: str = None):
    """Transcribe ``audio_bytes`` into speaker-attributed segments.

    Returns ``{"text": str, "segments": [{"speaker", "start", "end", "text"}]}``.
    Prefers a native engine diarization helper; otherwise degrades to a single
    unnamed-speaker segment covering the whole clip. An optional ``language``
    hint is forwarded when the backend supports it.
    """
    voice_samples = voice_samples or []

    for method_name in ("diarize_audio", "transcribe_with_diarization", "diarize"):
        method = getattr(stt_engine, method_name, None)
        if not callable(method):
            continue
        for kwargs in (
            {"voice_samples": voice_samples, "language": language} if language else {"voice_samples": voice_samples},
            {"voice_samples": voice_samples},
            {"language": language} if language else {},
            {},
        ):
            try:
                raw = method(audio_bytes, **kwargs)
                return _normalize_diarization_result(raw)
            except TypeError:
                continue
            except Exception:
                break

    text = _execute_transcription(stt_engine, audio_bytes, language)
    return {
        "text": text,
        "segments": [{"speaker": "Speaker 1", "start": 0.0, "end": None, "text": text}],
    }


def _normalize_diarization_result(raw):
    """Coerce a heterogeneous engine diarization result into the API shape."""
    if isinstance(raw, dict):
        segments = raw.get("segments") or raw.get("utterances") or []
        text = raw.get("text") or raw.get("transcript") or ""
    elif isinstance(raw, list):
        segments, text = raw, ""
    else:
        return {
            "text": str(raw or ""),
            "segments": [{"speaker": "Speaker 1", "start": 0.0, "end": None, "text": str(raw or "")}],
        }

    normalized = []
    for idx, seg in enumerate(segments or []):
        if isinstance(seg, dict):
            normalized.append({
                "speaker": str(seg.get("speaker") or seg.get("label") or f"Speaker {idx + 1}"),
                "start": seg.get("start"),
                "end": seg.get("end"),
                "text": str(seg.get("text") or seg.get("transcript") or ""),
            })
    if not text:
        text = " ".join(s["text"] for s in normalized if s["text"]).strip()
    if not normalized and text:
        normalized = [{"speaker": "Speaker 1", "start": 0.0, "end": None, "text": text}]
    return {"text": text, "segments": normalized}


def build_stt_router(router: APIRouter):
    """Register the speech-to-text endpoints on the parent discussions router.

    The caller mounts us under ``/api/discussions`` (see
    ``backend/routers/discussion/__init__.py``), so the routes resolve to
    ``/api/discussions/stt`` and ``/api/discussions/stt/diarize`` — matching the
    URLs the WebUI store posts to.
    """
    executor = ThreadPoolExecutor(max_workers=2)

    @router.post("/stt")
    async def speech_to_text(
        file: UploadFile = File(...),
        language: str = Form(default=None),
        current_user: UserAuthDetails = Depends(get_current_active_user)
    ):
        """
        Transcribes audio to text using the user's configured STT binding.
        """
        loop = asyncio.get_running_loop()
        try:
            lc = await loop.run_in_executor(
                executor,
                lambda: async_build_lollms_client_from_params(username=current_user.username, load_stt=True)
            )
            if not lc or not lc.stt:
                raise HTTPException(status_code=400, detail="STT service is not configured for this user.")

            audio_data = await file.read()

            def _exec():
                return _execute_transcription(lc.stt, audio_data, language)

            text = await loop.run_in_executor(executor, _exec)
            return {"text": text}

        except HTTPException as e:
            raise e
        except Exception as e:
            ASCIIColors.error(f"STT transcription failed: {e}")
            trace_exception(e)
            raise HTTPException(status_code=500, detail=f"STT transcription failed: {e}")

    @router.post("/stt/diarize")
    async def speech_to_text_diarized(
        file: UploadFile = File(...),
        voice_samples: List[UploadFile] = File(default=[]),
        language: str = Form(default=None),
        current_user: UserAuthDetails = Depends(get_current_active_user)
    ):
        """
        Transcribes audio into speaker-attributed segments. Optional
        ``voice_samples`` files let engines that support it identify speakers;
        otherwise this degrades to a single-speaker transcript.
        """
        loop = asyncio.get_running_loop()
        try:
            lc = await loop.run_in_executor(
                executor,
                lambda: async_build_lollms_client_from_params(username=current_user.username, load_stt=True)
            )
            if not lc or not lc.stt:
                raise HTTPException(status_code=400, detail="STT service is not configured for this user.")

            audio_data = await file.read()
            samples = []
            for sample in (voice_samples or []):
                try:
                    samples.append(await sample.read())
                except Exception:
                    continue

            def _exec():
                return _execute_diarization(lc.stt, audio_data, samples, language)

            result = await loop.run_in_executor(executor, _exec)
            return result

        except HTTPException as e:
            raise e
        except Exception as e:
            ASCIIColors.error(f"STT diarization failed: {e}")
            trace_exception(e)
            raise HTTPException(status_code=500, detail=f"STT diarization failed: {e}")
