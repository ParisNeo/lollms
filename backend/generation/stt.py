
# backend/routers/discussion/generation/stt.py
import asyncio
import os
import re
import tempfile
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Dict, List
from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, Form
from sqlalchemy.orm import Session
from ascii_colors import ASCIIColors, trace_exception

from backend.session import get_current_active_user, async_build_lollms_client_from_params
from backend.models.user import UserAuthDetails


def _call_transcribe(method, payload, language=None, progress_callback=None):
    """Call an STT method, forwarding ``language`` / ``progress_callback`` only
    when they are provided and the method actually accepts them (keeps
    compatibility with engines that do not declare those kwargs)."""
    # Progress callback is passed as a kwarg so engines that advertise it (the
    # lollms_client base contract) surface per-chunk fractions to the caller.
    kwargs = {}
    if progress_callback is not None:
        kwargs["progress_callback"] = progress_callback
    if language:
        kwargs["language"] = language
    if kwargs:
        try:
            return method(payload, **kwargs)
        except TypeError:
            # The engine rejected at least one kwarg; retry without the
            # optional progress channel first, then without language.
            pass
    if progress_callback is not None:
        try:
            return method(payload, progress_callback=progress_callback)
        except TypeError:
            pass
    if language:
        try:
            return method(payload, language=language)
        except TypeError:
            pass
    return method(payload)


def _execute_transcription(stt_engine, audio_bytes: bytes, language: str = None,
                           progress_callback=None) -> str:
    """Transcribe raw ``audio_bytes`` using the given STT engine.

    Tries the in-memory helpers first (``transcribe_audio`` / ``transcribe``),
    then falls back to writing the bytes to a temp file and passing its path,
    which is what several backends require. An optional ``language`` hint and a
    ``progress_callback`` (``fn(fraction, info)``) are forwarded when the
    backend supports them.
    """
    in_memory_error = None
    for method_name in ("transcribe_audio", "transcribe"):
        method = getattr(stt_engine, method_name, None)
        if not callable(method):
            continue
        try:
            result = _call_transcribe(method, audio_bytes, language, progress_callback)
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
                result = _call_transcribe(method, tmp_path, language, progress_callback)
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


def _execute_diarization(stt_engine, audio_bytes: bytes, voice_samples=None, language: str = None,
                         progress_callback=None):
    """Transcribe ``audio_bytes`` into speaker-attributed segments.

    Returns ``{"text": str, "segments": [{"speaker", "start", "end", "text"}]}``.
    Prefers a native engine diarization helper; otherwise degrades to a single
    unnamed-speaker segment covering the whole clip. An optional ``language``
    hint and a ``progress_callback`` are forwarded when the backend supports
    them.
    """
    voice_samples = voice_samples or []

    for method_name in ("diarize_audio", "transcribe_with_diarization", "diarize"):
        method = getattr(stt_engine, method_name, None)
        if not callable(method):
            continue
        for kwargs in (
            {"voice_samples": voice_samples, "language": language, "progress_callback": progress_callback},
            {"voice_samples": voice_samples, "progress_callback": progress_callback},
            {"voice_samples": voice_samples, "language": language} if language else {"voice_samples": voice_samples},
            {"voice_samples": voice_samples},
            {"language": language} if language else {},
            {},
        ):
            # Drop None values so engines that reject an explicit None kwarg
            # still work; ``progress_callback`` is a plain callable or None.
            clean = {k: v for k, v in kwargs.items() if v is not None}
            try:
                raw = method(audio_bytes, **clean)
                return _normalize_diarization_result(raw)
            except TypeError:
                continue
            except Exception:
                break

    text = _execute_transcription(stt_engine, audio_bytes, language, progress_callback)
    return {
        "text": text,
        "segments": [{"speaker": "Speaker 1", "start": 0.0, "end": None, "text": text}],
    }


def _execute_timestamped(stt_engine, audio_bytes: bytes, language: str = None,
                         progress_callback=None):
    """Transcribe ``audio_bytes`` into a flat list of timed segments.

    Returns ``{"text": str, "segments": [{"start", "end", "text"}]}`` with
    ``start``/``end`` expressed in **seconds** (float). This is the timestamping
    primitive the Text Visualizer relies on to sync HTML animations to speech.

    Strategy (ordered from most to least reliable across bindings):
      1. **Timestamped text transcription** — the *universal* lollms_client
         contract. ``transcribe_audio(..., timestamp=True,
         time_granularity="milliseconds")`` is rendered through the shared
         ``compose_transcript`` for EVERY binding and yields one fine-grained
         ``[HH:MM:SS.mmm] text`` line per recognised phrase. This is the path we
         want: it produces MANY segments, not one blob. Tried first because it
         degrades gracefully and never collapses the whole clip into a single
         turn (which is what the visualizer must avoid).
      2. **Structured diarization** — only used as a fallback when the
         timestamped text path returned nothing parseable. Native only on the
         ``whisper`` binding; on other bindings diarization falls back to a
         *single* whole-clip turn, so it must NOT run before the text path or it
         would short-circuit and suppress the fine timing.
      3. Final fallback: a single segment covering the whole clip.
    """
    # Strategy 1: timestamped text (universal + fine-grained).
    for method_name in ("transcribe_audio", "transcribe"):
        method = getattr(stt_engine, method_name, None)
        if not callable(method):
            continue
        try:
            text = _call_timestamped_transcribe(method, audio_bytes, language, progress_callback)
        except Exception:
            continue
        parsed = _parse_timestamped_lines(text)
        if parsed:
            return {
                "text": "\n".join(p["text"] for p in parsed).strip(),
                "segments": parsed,
            }
        # No timestamp prefixes but we did get some text: keep it so the
        # visualizer can still degrade to a single paced segment.
        if isinstance(text, str) and text.strip():
            return {
                "text": text.strip(),
                "segments": [{"start": 0.0, "end": None, "text": text.strip()}],
            }

    # Strategy 2: structured diarization (native on whisper; whole-clip turn
    # elsewhere). Only reached when the text path produced nothing usable.
    for method_name in ("transcribe_audio_with_diarization", "diarize_audio", "diarize"):
        method = getattr(stt_engine, method_name, None)
        if not callable(method):
            continue
        try:
            call_kwargs = {}
            if language:
                call_kwargs["language"] = language
            if progress_callback is not None:
                call_kwargs["progress_callback"] = progress_callback
            raw = method(audio_bytes, **call_kwargs)
        except TypeError:
            try:
                raw = method(audio_bytes)
            except Exception:
                continue
        except Exception:
            continue
        normalized = _normalize_diarization_result(raw)
        segments = _segments_from_diarization(normalized)
        if segments:
            return {
                "text": normalized.get("text") or " ".join(s["text"] for s in segments).strip(),
                "segments": segments,
            }

    # Strategy 3: absolute fallback.
    text = _execute_transcription(stt_engine, audio_bytes, language, progress_callback)
    return {
        "text": text,
        "segments": [{"start": 0.0, "end": None, "text": text}] if text else [],
    }


def _call_timestamped_transcribe(method, audio_bytes, language, progress_callback=None):
    """Invoke an STT method requesting millisecond timestamps, with kwargs
    fallbacks for engines that don't accept those tuning arguments.

    ``progress_callback`` is threaded through every attempt so the engine can
    report live per-chunk fractions for long audio.
    """
    kwargs_options = [
        {"timestamp": True, "time_granularity": "milliseconds"},
        {"timestamp": True},
        {},
    ]
    for kwargs in kwargs_options:
        try:
            call_kwargs = dict(kwargs)
            if language:
                call_kwargs["language"] = language
            if progress_callback is not None:
                call_kwargs["progress_callback"] = progress_callback
            return method(audio_bytes, **call_kwargs)
        except TypeError:
            # Some engines reject progress_callback; retry without it on the
            # same tuning kwargs before dropping to the next tier.
            if progress_callback is not None:
                try:
                    base = dict(kwargs)
                    if language:
                        base["language"] = language
                    return method(audio_bytes, **base)
                except TypeError:
                    continue
            continue
    return method(audio_bytes)


def _segments_from_diarization(normalized: dict):
    """Convert normalized diarization segments to the flat timed-segment shape,
    coercing start/end to floats and dropping empty text."""
    result = []
    for seg in normalized.get("segments") or []:
        text = (seg.get("text") or "").strip()
        if not text:
            continue
        start = _coerce_seconds(seg.get("start"))
        end = _coerce_seconds(seg.get("end"))
        result.append({"start": start, "end": end, "text": text})
    return result


def _coerce_seconds(value):
    """Coerce an engine timestamp (float seconds, or ``HH:MM:SS(.mmm)`` string)
    into a float number of seconds. Returns 0.0 when unparseable."""
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return round(float(value), 3)
    raw = str(value).strip()
    if not raw:
        return None
    if ":" in raw:
        try:
            parts = raw.split(":")
            seconds = 0.0
            for part in parts:
                seconds = seconds * 60 + float(part)
            return round(seconds, 3)
        except (ValueError, TypeError):
            return None
    try:
        return round(float(raw), 3)
    except (ValueError, TypeError):
        return None


_TIMESTAMP_LINE_RE = re.compile(
    r"^\s*\[?(\d{1,2}:\d{2}:\d{2}(?:[.,]\d{1,3})?)\]?\s*(.+)$"
)


def _parse_timestamped_lines(text):
    """Parse ``[HH:MM:SS.mmm] sentence`` lines into timed segments.

    Each segment's ``end`` is inferred from the next segment's ``start``; the
    last segment is left open (``end=None``) so the visualizer can clamp it to
    the audio duration.
    """
    if not isinstance(text, str):
        return []
    parsed = []
    for line in text.splitlines():
        match = _TIMESTAMP_LINE_RE.match(line)
        if not match:
            continue
        start = _coerce_seconds(match.group(1).replace(",", "."))
        body = match.group(2).strip()
        if body and start is not None:
            parsed.append({"start": start, "end": None, "text": body})
    # Infer end from the following start.
    for idx in range(len(parsed) - 1):
        if parsed[idx]["end"] is None:
            parsed[idx]["end"] = parsed[idx + 1]["start"]
    return parsed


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
            lc = await async_build_lollms_client_from_params(
                username=current_user.username, load_stt=True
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
            lc = await async_build_lollms_client_from_params(
                username=current_user.username, load_stt=True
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

    @router.post("/stt/timestamps")
    async def speech_to_text_timestamps(
        file: UploadFile = File(...),
        language: str = Form(default=None),
        current_user: UserAuthDetails = Depends(get_current_active_user)
    ):
        """
        Transcribes audio into a flat list of **timed** segments
        (``{start, end, text}`` in seconds). Used by the Text Visualizer to sync
        HTML animations against the spoken content. No speaker labels are
        produced — only timing — so this needs a mere STT binding.
        """
        loop = asyncio.get_running_loop()
        try:
            lc = await async_build_lollms_client_from_params(
                username=current_user.username, load_stt=True
            )
            if not lc or not lc.stt:
                raise HTTPException(status_code=400, detail="STT service is not configured for this user.")

            audio_data = await file.read()

            def _exec():
                return _execute_timestamped(lc.stt, audio_data, language)

            result = await loop.run_in_executor(executor, _exec)
            return result

        except HTTPException as e:
            raise e
        except Exception as e:
            ASCIIColors.error(f"STT timestamped transcription failed: {e}")
            trace_exception(e)
            raise HTTPException(status_code=500, detail=f"STT timestamped transcription failed: {e}")
