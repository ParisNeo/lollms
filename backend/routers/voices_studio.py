# backend/routers/voices_studio.py
import shutil
import uuid
import io
import json
import base64
import threading
import time
from pathlib import Path
from typing import List, Optional, Dict, Any, Union

from pydantic import BaseModel
from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, status, Form, Response
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session
from werkzeug.utils import secure_filename
from ascii_colors import trace_exception

from backend.db import get_db
from backend.db.models.user import User as DBUser
from backend.db.models.voice import UserVoice as DBUserVoice
from backend.models import UserAuthDetails
from backend.models.voice import UserVoicePublic, UserVoiceCreate, UserVoiceUpdate, TestTTSRequest, ApplyEffectsRequest
from backend.session import (
    get_current_active_user, get_user_data_root, build_lollms_client_from_params,
    async_build_lollms_client_from_params,
)
from backend.discussion import get_user_discussion
from backend.generation.tts import _clean_text_for_tts
from backend.generation import tts_engine

try:
    from pydub import AudioSegment
    from pydub.effects import speedup
    pydub_available = True
except ImportError:
    pydub_available = False

voices_studio_router = APIRouter(
    prefix="/api/voices-studio",
    tags=["Voices Studio"],
    dependencies=[Depends(get_current_active_user)]
)

class SynthesizeTTSRequest(TestTTSRequest):
    voice_id: Optional[str] = None
    model: Optional[str] = None
    # Preset voice id of the active TTS model (e.g. a Kokoro voice like
    # ``af_heart``). When set it is forwarded as ``voice`` to the engine.
    preset_voice: Optional[str] = None
    # Voice cloning: use the selected profile's reference clip as the cloning
    # reference instead of a preset voice. ``reference_text`` is the transcript
    # of the reference clip (some audio.cpp families accept/require it).
    use_reference: Optional[bool] = None
    reference_text: Optional[str] = None
    task: Optional[str] = None
    instruct: Optional[str] = None
    # Extra synthesis controls exposed by the binding contract
    # (voxtral/xtts `response_format`, FishSpeech `temperature`/`top_p`,
    # vllm_omni `instructions`, streaming `stream`).
    instructions: Optional[str] = None
    response_format: Optional[str] = None
    temperature: Optional[float] = None
    top_p: Optional[float] = None
    stream: Optional[bool] = None


def get_user_voices_path(username: str) -> Path:
    safe_uname = secure_filename(username)
    path = get_user_data_root(safe_uname) / "voices"
    path.mkdir(parents=True, exist_ok=True)
    return path

def _normalize_audio_bytes(raw_output: Any) -> bytes:
    if isinstance(raw_output, bytes):
        return raw_output
    if hasattr(raw_output, 'read') and callable(raw_output.read):
        return raw_output.read()
    if isinstance(raw_output, io.BytesIO):
        return raw_output.getvalue()
    if isinstance(raw_output, str):
        if raw_output.startswith("data:audio"):
            b64_part = raw_output.split(",", 1)[1] if "," in raw_output else raw_output
            return base64.b64decode(b64_part)
        file_p = Path(raw_output)
        if file_p.exists() and file_p.is_file():
            return file_p.read_bytes()
        try:
            return base64.b64decode(raw_output)
        except Exception:
            pass
    raise ValueError("TTS engine did not return valid audio data.")

def _process_audio_effects(
    input_path: Path,
    output_path: Path,
    pitch: float,
    speed: float,
    gain: float,
    reverb_params: Optional[dict],
    trim_start: Optional[float] = None,
    trim_end: Optional[float] = None
):
    if not pydub_available:
        if (trim_start is None and trim_end is None and abs(pitch - 1.0) < 0.01 and abs(speed - 1.0) < 0.01 and abs(gain) < 0.01 and not reverb_params):
            shutil.copyfile(input_path, output_path)
            return
        raise HTTPException(status_code=501, detail="Audio processing library (pydub) is not installed.")
    try:
        sound = AudioSegment.from_file(input_path)

        if trim_start is not None and trim_end is not None and trim_end > trim_start:
            start_ms = int(trim_start * 1000)
            end_ms = int(trim_end * 1000)
            sound = sound[start_ms:end_ms]

        if gain != 0.0:
            sound = sound + gain

        if speed != 1.0:
            if abs(pitch - 1.0) < 0.01:
                sound = speedup(sound, playback_speed=speed)
            else:
                octaves = (pitch - 1.0) * 1.0
                new_sample_rate = int(sound.frame_rate * (2.0 ** octaves) * speed)
                sound = sound._spawn(sound.raw_data, overrides={'frame_rate': new_sample_rate})
                sound = sound.set_frame_rate(sound.frame_rate)
        elif pitch != 1.0:
            octaves = (pitch - 1.0) * 1.0
            new_sample_rate = int(sound.frame_rate * (2.0 ** octaves))
            sound = sound._spawn(sound.raw_data, overrides={'frame_rate': new_sample_rate})
            sound = sound.set_frame_rate(sound.frame_rate)

        if reverb_params and reverb_params.get("delay", 0) > 0 and reverb_params.get("attenuation", 0.0) > 0.0:
            delay_ms = int(reverb_params["delay"])
            attenuation_db = float(reverb_params["attenuation"])
            reverb = sound - attenuation_db
            sound = sound.overlay(reverb, position=delay_ms)

        sound.export(output_path, format="wav")
    except Exception as e:
        trace_exception(e)
        raise HTTPException(status_code=500, detail=f"Failed to apply audio effects: {e}")

@voices_studio_router.get("", response_model=List[UserVoicePublic])
async def get_user_voices(current_user: UserAuthDetails = Depends(get_current_active_user), db: Session = Depends(get_db)):
    return db.query(DBUserVoice).filter(DBUserVoice.owner_user_id == current_user.id).order_by(DBUserVoice.alias).all()

@voices_studio_router.get("/{voice_id}/audio")
async def get_voice_audio(voice_id: str, current_user: UserAuthDetails = Depends(get_current_active_user), db: Session = Depends(get_db)):
    voice = db.query(DBUserVoice).filter(DBUserVoice.id == voice_id, DBUserVoice.owner_user_id == current_user.id).first()
    if not voice:
        raise HTTPException(status_code=404, detail="Voice not found.")

    user_voices_path = get_user_voices_path(current_user.username)
    safe_fn = secure_filename(voice.file_path)
    file_path = (user_voices_path / safe_fn).resolve()
    if not file_path.is_relative_to(user_voices_path) or not file_path.is_file():
        raise HTTPException(status_code=404, detail="Audio file not found on disk.")

    try:
        with open(file_path, "rb") as f:
            audio_content = f.read()
        return Response(content=audio_content, media_type="audio/wav", headers={"Cache-Control": "no-cache"})
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Could not read audio file: {e}")

@voices_studio_router.post("/upload", response_model=UserVoicePublic)
async def upload_voice(
    alias: str = Form(...),
    language: str = Form("en"),
    pitch: float = Form(1.0),
    speed: float = Form(1.0),
    gain: float = Form(0.0),
    reverb_params_json: str = Form("{}"),
    file: UploadFile = File(...),
    current_user: UserAuthDetails = Depends(get_current_active_user),
    db: Session = Depends(get_db)
):
    user_voices_path = get_user_voices_path(current_user.username)
    clean_alias = alias.strip()
    if not clean_alias:
        raise HTTPException(status_code=400, detail="Voice alias cannot be empty.")

    is_temp_file = False
    temp_id = str(uuid.uuid4())
    temp_original_path = user_voices_path / f"upload_temp_{temp_id}.wav"

    try:
        with open(temp_original_path, "wb") as buffer:
            shutil.copyfileobj(file.file, buffer)
        is_temp_file = True

        final_filename = f"{uuid.uuid4().hex}.wav"
        final_path = user_voices_path / final_filename

        try:
            reverb_params = json.loads(reverb_params_json)
        except json.JSONDecodeError:
            reverb_params = {}

        _process_audio_effects(temp_original_path, final_path, pitch, speed, gain, reverb_params)

        new_voice = DBUserVoice(
            owner_user_id=current_user.id,
            alias=clean_alias,
            language=language,
            pitch=pitch,
            speed=speed,
            gain=gain,
            reverb_params=reverb_params,
            file_path=final_filename
        )
        db.add(new_voice)
        db.commit()
        db.refresh(new_voice)
        return new_voice
    finally:
        if is_temp_file and temp_original_path.exists():
            temp_original_path.unlink(missing_ok=True)
        file.file.close()

@voices_studio_router.put("/{voice_id}", response_model=UserVoicePublic)
async def update_voice(
    voice_id: str,
    alias: str = Form(...),
    language: str = Form(...),
    pitch: float = Form(...),
    speed: float = Form(1.0),
    gain: float = Form(0.0),
    reverb_params_json: str = Form("{}"),
    current_user: UserAuthDetails = Depends(get_current_active_user),
    db: Session = Depends(get_db)
):
    voice_to_update = db.query(DBUserVoice).filter(DBUserVoice.id == voice_id, DBUserVoice.owner_user_id == current_user.id).first()
    if not voice_to_update:
        raise HTTPException(status_code=404, detail="Voice not found.")

    user_voices_path = get_user_voices_path(current_user.username)
    safe_fn = secure_filename(voice_to_update.file_path)
    original_file_path = user_voices_path / safe_fn

    if not original_file_path.exists():
        raise HTTPException(status_code=404, detail="Original audio file not found. Cannot apply effects.")

    try:
        reverb_params = json.loads(reverb_params_json)
    except json.JSONDecodeError:
        reverb_params = {}

    temp_output_path = user_voices_path / f"temp_{uuid.uuid4().hex}.wav"
    try:
        _process_audio_effects(original_file_path, temp_output_path, pitch, speed, gain, reverb_params)
        shutil.move(str(temp_output_path), str(original_file_path))
    finally:
        temp_output_path.unlink(missing_ok=True)

    voice_to_update.alias = alias.strip()
    voice_to_update.language = language
    voice_to_update.pitch = pitch
    voice_to_update.speed = speed
    voice_to_update.gain = gain
    voice_to_update.reverb_params = reverb_params
    db.commit()
    db.refresh(voice_to_update)
    return voice_to_update

@voices_studio_router.post("/{voice_id}/replace_audio", response_model=UserVoicePublic)
async def replace_voice_audio(
    voice_id: str,
    file: UploadFile = File(...),
    current_user: UserAuthDetails = Depends(get_current_active_user),
    db: Session = Depends(get_db)
):
    voice_to_update = db.query(DBUserVoice).filter(DBUserVoice.id == voice_id, DBUserVoice.owner_user_id == current_user.id).first()
    if not voice_to_update:
        raise HTTPException(status_code=404, detail="Voice not found.")

    user_voices_path = get_user_voices_path(current_user.username)
    safe_fn = secure_filename(voice_to_update.file_path)
    target_path = user_voices_path / safe_fn

    try:
        with open(target_path, "wb") as buffer:
            shutil.copyfileobj(file.file, buffer)
        db.commit()
        db.refresh(voice_to_update)
        return voice_to_update
    except Exception as e:
        trace_exception(e)
        raise HTTPException(status_code=500, detail=f"Failed to replace audio file: {e}")
    finally:
        file.file.close()

@voices_studio_router.delete("/{voice_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_voice(
    voice_id: str,
    current_user: UserAuthDetails = Depends(get_current_active_user),
    db: Session = Depends(get_db)
):
    voice_to_delete = db.query(DBUserVoice).filter(DBUserVoice.id == voice_id, DBUserVoice.owner_user_id == current_user.id).first()
    if not voice_to_delete:
        raise HTTPException(status_code=404, detail="Voice not found.")

    user_voices_path = get_user_voices_path(current_user.username)
    safe_fn = secure_filename(voice_to_delete.file_path)
    file_path = user_voices_path / safe_fn
    if file_path.exists():
        file_path.unlink(missing_ok=True)

    db.delete(voice_to_delete)
    db.commit()

@voices_studio_router.post("/set-active/{voice_id}", response_model=UserAuthDetails)
async def set_active_voice(
    voice_id: str,
    current_user: UserAuthDetails = Depends(get_current_active_user),
    db: Session = Depends(get_db)
):
    voice_to_set = db.query(DBUserVoice).filter(DBUserVoice.id == voice_id, DBUserVoice.owner_user_id == current_user.id).first()
    if not voice_to_set:
        raise HTTPException(status_code=404, detail="Voice not found.")

    user_db = db.query(DBUser).filter(DBUser.id == current_user.id).first()
    user_db.active_voice_id = voice_id
    db.commit()
    db.refresh(user_db)
    current_user.active_voice_id = voice_id
    return current_user

@voices_studio_router.post("/test", response_model=Dict[str, str])
async def test_voice(
    request: SynthesizeTTSRequest,
    current_user: UserAuthDetails = Depends(get_current_active_user),
    db: Session = Depends(get_db)
):
    """
    Synthesizes speech from text using the active TTS service and optionally applies custom voice reference & effects.
    """
    clean_prompt = _clean_text_for_tts(request.text)
    if not clean_prompt:
        raise HTTPException(status_code=400, detail="Text to synthesize cannot be empty.")

    lc = build_lollms_client_from_params(username=current_user.username, load_llm=False, load_tts=True)
    if not lc.tts:
        raise HTTPException(status_code=400, detail="Text-to-Speech (TTS) service is not configured or active.")

    user_voices_path = get_user_voices_path(current_user.username)
    voice_file_path = None
    language_to_use = request.language or "en"

    if request.voice_id:
        voice = db.query(DBUserVoice).filter(DBUserVoice.id == request.voice_id, DBUserVoice.owner_user_id == current_user.id).first()
        if voice:
            safe_fn = secure_filename(voice.file_path)
            candidate = user_voices_path / safe_fn
            if candidate.exists():
                voice_file_path = candidate
                if not request.language:
                    language_to_use = voice.language

    temp_test_file_path = None
    effective_voice_path_str = None
    preset_voice = (request.preset_voice or "").strip() or None
    model_to_use = (request.model or "").strip() or None

    # A selected profile is a CLONING reference by default (audio.cpp cloning
    # families: chatterbox, qwen3_tts_base) unless a preset voice was chosen or
    # the caller explicitly opts out with use_reference=False.
    use_reference = request.use_reference
    if use_reference is None:
        use_reference = bool(voice_file_path) and not preset_voice

    try:
        reference_audio_path = None
        if voice_file_path and use_reference:
            reverb_params_dict = request.reverb_params.model_dump() if request.reverb_params else {}
            needs_fx = (
                abs((request.pitch or 1.0) - 1.0) > 0.01 or
                abs((request.speed or 1.0) - 1.0) > 0.01 or
                abs(request.gain or 0.0) > 0.01 or
                bool(reverb_params_dict)
            )

            if needs_fx and pydub_available:
                temp_test_file_path = user_voices_path / f"test_{uuid.uuid4().hex}.wav"
                _process_audio_effects(
                    voice_file_path, temp_test_file_path,
                    request.pitch or 1.0, request.speed or 1.0, request.gain or 0.0,
                    reverb_params_dict
                )
                effective_voice_path_str = str(temp_test_file_path.resolve())
            else:
                effective_voice_path_str = str(voice_file_path.resolve())
            reference_audio_path = effective_voice_path_str

        # Route through the engine capability layer: a reference clip goes to
        # ``reference_audio`` (implies task=clon), a preset voice goes to
        # ``voice``, and the model family is forwarded when known.
        result = tts_engine.synthesize(
            lc.tts,
            clean_prompt,
            model=model_to_use,
            voice=preset_voice if not reference_audio_path else None,
            reference_audio=reference_audio_path,
            reference_text=request.reference_text,
            language=language_to_use,
            task=request.task,
            speed=request.speed,
            instruct=request.instruct,
            instructions=request.instructions,
            response_format=request.response_format,
            temperature=request.temperature,
            top_p=request.top_p,
            stream=request.stream,
        )

        return {"audio_b64": result["audio_b64"]}

    except HTTPException:
        raise
    except Exception as e:
        trace_exception(e)
        raise HTTPException(status_code=500, detail=f"TTS synthesis failed: {str(e)}")
    finally:
        if temp_test_file_path and temp_test_file_path.exists():
            temp_test_file_path.unlink(missing_ok=True)


@voices_studio_router.post("/synthesize", response_model=Dict[str, str])
async def direct_synthesize_speech(
    request: SynthesizeTTSRequest,
    current_user: UserAuthDetails = Depends(get_current_active_user),
    db: Session = Depends(get_db)
):
    return await test_voice(request, current_user, db)

@voices_studio_router.post("/apply-effects", response_model=Dict[str, str])
async def apply_effects_to_audio(
    request: ApplyEffectsRequest,
    current_user: UserAuthDetails = Depends(get_current_active_user)
):
    user_voices_path = get_user_voices_path(current_user.username)
    temp_input_path = user_voices_path / f"temp_in_{uuid.uuid4().hex}.wav"
    temp_output_path = user_voices_path / f"temp_out_{uuid.uuid4().hex}.wav"

    try:
        audio_data = base64.b64decode(request.audio_b64)
        with open(temp_input_path, "wb") as f:
            f.write(audio_data)

        _process_audio_effects(
            temp_input_path, temp_output_path, request.pitch, request.speed, request.gain,
            request.reverb_params.model_dump() if request.reverb_params else None, request.trim_start, request.trim_end
        )

        with open(temp_output_path, "rb") as f:
            processed_audio_bytes = f.read()

        processed_audio_b64 = base64.b64encode(processed_audio_bytes).decode('utf-8')
        return {"audio_b64": processed_audio_b64}
    finally:
        temp_input_path.unlink(missing_ok=True)
        temp_output_path.unlink(missing_ok=True)

@voices_studio_router.post("/audio-to-audio", response_model=Dict[str, Any])
async def audio_to_audio_translation(
    file: UploadFile = File(...),
    voice_id: Optional[str] = Form(None),
    source_language: Optional[str] = Form(None),
    target_language: Optional[str] = Form("en"),
    translate: bool = Form(True),
    current_user: UserAuthDetails = Depends(get_current_active_user),
    db: Session = Depends(get_db)
):
    user_db = db.query(DBUser).filter(DBUser.id == current_user.id).first()
    if not user_db:
        raise HTTPException(status_code=404, detail="User not found.")

    audio_bytes = await file.read()
    if not audio_bytes:
        raise HTTPException(status_code=400, detail="Empty audio file provided.")

    # 1. Speech-to-Text (STT)
    lc_stt = build_lollms_client_from_params(username=current_user.username, load_llm=False, load_stt=True)
    if not lc_stt.stt:
        raise HTTPException(status_code=400, detail="Speech-to-Text (STT) service is not configured.")

    try:
        from backend.generation.stt import _execute_transcription
        source_text = _execute_transcription(lc_stt.stt, audio_bytes)
    except Exception as e:
        trace_exception(e)
        raise HTTPException(status_code=500, detail=f"Speech transcription failed: {e}")

    if not source_text or not source_text.strip():
        raise HTTPException(status_code=400, detail="Could not transcribe any speech from the provided audio.")

    source_text = source_text.strip()
    translated_text = source_text

    # 2. Translation via LLM if requested
    if translate and target_language:
        try:
            lc_llm = build_lollms_client_from_params(username=current_user.username, load_llm=True)
            system_prompt = (
                "You are an expert real-time audio translator. Translate the given text accurately and naturally "
                f"into the target language code '{target_language}'. Preserve emotion, tone, and formatting. "
                "Output ONLY the translated text without commentary or quotes."
            )
            user_prompt = f"Source Text:\n{source_text}"
            translated_text = lc_llm.generate_text(user_prompt, system_prompt=system_prompt, max_new_tokens=1024).strip()
        except Exception as e:
            trace_exception(e)
            translated_text = source_text

    # 3. Text-to-Speech (TTS) Synthesis
    lc_tts = build_lollms_client_from_params(username=current_user.username, load_llm=False, load_tts=True)
    if not lc_tts.tts:
        raise HTTPException(status_code=400, detail="Text-to-Speech (TTS) service is not configured.")

    voice_path = None
    language_to_use = target_language or "en"

    if voice_id:
        voice = db.query(DBUserVoice).filter(DBUserVoice.id == voice_id, DBUserVoice.owner_user_id == current_user.id).first()
        if voice:
            user_voices_path = get_user_voices_path(current_user.username)
            file_path = user_voices_path / secure_filename(voice.file_path)
            if file_path.exists():
                voice_path = str(file_path.resolve())
    elif user_db.active_voice_id:
        active_voice = db.query(DBUserVoice).filter(DBUserVoice.id == user_db.active_voice_id).first()
        if active_voice:
            user_voices_path = get_user_voices_path(current_user.username)
            file_path = user_voices_path / secure_filename(active_voice.file_path)
            if file_path.exists():
                voice_path = str(file_path.resolve())

    try:
        result = tts_engine.synthesize(
            lc_tts.tts,
            _clean_text_for_tts(translated_text),
            voice=None,
            reference_audio=voice_path,
            language=language_to_use,
        )
        return {
            "source_text": source_text,
            "translated_text": translated_text,
            "target_language": language_to_use,
            "audio_b64": result["audio_b64"]
        }
    except Exception as e:
        trace_exception(e)
        raise HTTPException(status_code=500, detail=f"Audio synthesis failed: {e}")

@voices_studio_router.post("/{voice_id}/duplicate", response_model=UserVoicePublic)
async def duplicate_voice(
    voice_id: str,
    current_user: UserAuthDetails = Depends(get_current_active_user),
    db: Session = Depends(get_db)
):
    original_voice = db.query(DBUserVoice).filter(DBUserVoice.id == voice_id, DBUserVoice.owner_user_id == current_user.id).first()
    if not original_voice:
        raise HTTPException(status_code=404, detail="Voice to duplicate not found.")

    user_voices_path = get_user_voices_path(current_user.username)
    safe_fn = secure_filename(original_voice.file_path)
    original_file_path = user_voices_path / safe_fn
    if not original_file_path.exists():
        raise HTTPException(status_code=404, detail="Original voice file not found on disk.")

    new_filename = f"{uuid.uuid4().hex}.wav"
    new_file_path = user_voices_path / new_filename
    shutil.copy(original_file_path, new_file_path)

    new_voice = DBUserVoice(
        owner_user_id=current_user.id,
        alias=f"{original_voice.alias} (Copy)",
        language=original_voice.language,
        file_path=new_filename,
        pitch=original_voice.pitch,
        speed=original_voice.speed,
        gain=original_voice.gain,
        reverb_params=original_voice.reverb_params
    )
    db.add(new_voice)
    db.commit()
    db.refresh(new_voice)
    return new_voice


# --------------------------------------------------------------------------- #
# Dedicated "Voice Project" workspaces (Text Visualizer / Meeting Memo).
#
# These projects are backed by REAL LollmsDiscussions (so they inherit the
# workspace storage + artefacts + streaming generation pipeline) but are tagged
# with `metadata.voice_project_kind` so the standard discussion sidebar filters
# them out — they live in their own Voices Studio space, never mixed with chat.
# --------------------------------------------------------------------------- #

VOICE_PROJECT_KINDS = {"visualizer", "meeting"}

# Capability flags a voice-project companion always runs with. Voice Studio is
# spoken-first: the companion synthesises speech (TTS) and its transcripts feed
# the STT pipeline, so those capabilities are on regardless of the user's global
# chat flags. Kept in one place so the seeding + the per-turn force stay in
# lock-step with ``backend/capability_registry.py``.
VOICE_COMPANION_AUDIO_CAPABILITIES = (
    "enable_synthesize_speech",   # text-to-speech (TTS) synthesis
    "enable_generate_music",      # audio/music generation in the voice workspace
    "enable_edit_music",          # audio/music editing
)


def _voice_project_public(discussion) -> Dict[str, Any]:
    """Serialize a voice-project discussion into the light view model the
    Voices Studio consumes (id + title + kind + timestamps)."""
    metadata = discussion.metadata or {}
    settings = metadata.get("voice_project_settings")
    return {
        "id": discussion.id,
        "title": metadata.get("title") or f"Voice Project {discussion.id[:8]}",
        "kind": metadata.get("voice_project_kind"),
        "settings": settings if isinstance(settings, dict) else {},
        "created_at": discussion.created_at.isoformat() if discussion.created_at else None,
        "updated_at": discussion.updated_at.isoformat() if discussion.updated_at else None,
    }


class VoiceProjectCreateRequest(json.JSONDecoder):
    pass


@voices_studio_router.get("/projects", response_model=List[Dict[str, Any]])
async def list_voice_projects(current_user: UserAuthDetails = Depends(get_current_active_user)):
    """List every voice-project workspace owned by the current user.

    Reads discussion metadata directly from the user's discussion database and
    keeps only entries tagged with a valid `voice_project_kind`. Never mixes in
    ordinary chat discussions, and never raises (degrades to an empty list).
    """
    from backend.discussion_manager import get_user_discussion_manager

    projects: List[Dict[str, Any]] = []
    try:
        dm = get_user_discussion_manager(current_user.username)

        # `LollmsDataManager.list_discussions()` omits the raw `discussion_metadata`
        # column, so fetch the real metadata map directly in one roundtrip.
        metadata_by_id: Dict[str, Any] = {}
        with dm.get_session() as s_meta:
            for d_id, raw_meta in s_meta.query(
                dm.DiscussionModel.id,
                dm.DiscussionModel.discussion_metadata,
            ).all():
                if isinstance(raw_meta, str):
                    try:
                        raw_meta = json.loads(raw_meta)
                    except Exception:
                        raw_meta = {}
                metadata_by_id[d_id] = raw_meta if isinstance(raw_meta, dict) else {}

        for row in dm.list_discussions() or []:
            if not isinstance(row, dict):
                continue
            d_id = row.get("id")
            meta = metadata_by_id.get(d_id)
            if not isinstance(meta, dict):
                continue
            kind = meta.get("voice_project_kind")
            if kind not in VOICE_PROJECT_KINDS:
                continue
            settings = meta.get("voice_project_settings")
            projects.append({
                "id": d_id,
                "title": meta.get("title") or f"Voice Project {str(d_id)[:8]}",
                "kind": kind,
                "settings": settings if isinstance(settings, dict) else {},
                "created_at": str(row.get("created_at")) if row.get("created_at") else None,
                "updated_at": str(row.get("updated_at")) if row.get("updated_at") else None,
            })
    except Exception as e:
        trace_exception(e)
        return []
    return projects


@voices_studio_router.post("/projects", response_model=Dict[str, Any], status_code=201)
async def create_voice_project(
    title: str = Form(default="Voice Project"),
    kind: str = Form(default="visualizer"),
    current_user: UserAuthDetails = Depends(get_current_active_user),
):
    """Create a dedicated voice-project workspace (a tagged discussion).

    `kind` must be one of ``visualizer`` or ``meeting``. The discussion is a
    normal LollmsDiscussion so it carries its own workspace + artefacts, but the
    ``voice_project_kind`` metadata keeps it OUT of the chat sidebar.
    """
    clean_kind = (kind or "visualizer").strip().lower()
    if clean_kind not in VOICE_PROJECT_KINDS:
        raise HTTPException(status_code=400, detail="Invalid voice project kind.")

    discussion_id = str(uuid.uuid4())
    try:
        discussion = get_user_discussion(
            current_user.username, discussion_id, create_if_missing=True
        )
    except Exception as e:
        trace_exception(e)
        raise HTTPException(status_code=500, detail=f"Failed to create voice project: {e}")
    if not discussion:
        raise HTTPException(status_code=500, detail="Failed to create voice project.")

    clean_title = (title or "Voice Project").strip() or "Voice Project"
    discussion.set_metadata_item("title", clean_title)
    discussion.set_metadata_item("voice_project_kind", clean_kind)
    # Voice projects are spoken-first: their companion ALWAYS owns the audio
    # capabilities (text-to-speech synthesis, and the matching STT pipeline the
    # voice studio drives), independent of the user's global chat flags. Seeded
    # here so the companion settings panel shows them on from the start; the
    # generator also force-enables them per turn (see generation/llm.py).
    try:
        # Seed via the shared studio-companion registry (DRY) then force the
        # voice-specific audio capabilities on top of the profile defaults.
        from backend.studio_companion import seed_studio_companion
        from backend.routers.apps_studio_templates import read_companion, write_companion

        seed_studio_companion(discussion, "voice")
        seed = read_companion(discussion)
        seed_caps = dict(seed.get("capabilities") or {})
        seed_caps.update({key: True for key in VOICE_COMPANION_AUDIO_CAPABILITIES})
        seed["capabilities"] = seed_caps
        write_companion(discussion, seed)
    except Exception:
        pass
    try:
        discussion.commit()
    except Exception:
        pass
    return _voice_project_public(discussion)


@voices_studio_router.put("/projects/{project_id}/settings", response_model=Dict[str, Any])
async def update_voice_project_settings(
    project_id: str,
    payload: Dict[str, Any],
    current_user: UserAuthDetails = Depends(get_current_active_user),
):
    """Persist a voice project's UI/authoring settings in the discussion metadata.

    The Text Visualizer (and any future sub-app) keeps its authoring state —
    source mode, pasted text, design brief, chosen language — alongside the
    project instead of only in browser memory, so a user can close the app and
    resume refining the SAME visualization days later. Arbitrary JSON scalars
    are stored under a namespaced ``voice_project_settings`` map so the rest of
    the discussion metadata is never touched.
    """
    try:
        discussion = get_user_discussion(
            current_user.username, project_id, create_if_missing=False
        )
    except Exception as e:
        trace_exception(e)
        raise HTTPException(status_code=500, detail=f"Failed to load voice project: {e}")
    if not discussion:
        raise HTTPException(status_code=404, detail="Voice project not found.")
    metadata = discussion.metadata or {}
    if metadata.get("voice_project_kind") not in VOICE_PROJECT_KINDS:
        raise HTTPException(status_code=400, detail="Not a voice project.")

    if not isinstance(payload, dict):
        raise HTTPException(status_code=400, detail="Settings payload must be an object.")

    existing = metadata.get("voice_project_settings")
    merged = dict(existing) if isinstance(existing, dict) else {}
    merged.update(payload)
    discussion.set_metadata_item("voice_project_settings", merged)
    try:
        discussion.commit()
    except Exception:
        pass
    return {"message": "Settings saved.", "settings": merged}


@voices_studio_router.delete("/projects/{project_id}", status_code=200)
async def delete_voice_project(
    project_id: str,
    current_user: UserAuthDetails = Depends(get_current_active_user),
):
    """Delete a voice-project workspace and its on-disk assets."""
    from backend.discussion_manager import get_user_discussion_manager
    from backend.session import get_user_discussion_assets_path

    try:
        dm = get_user_discussion_manager(current_user.username)
        if not dm.discussion_exists(project_id):
            raise HTTPException(status_code=404, detail="Voice project not found.")
        dm.delete_discussion(project_id)
    except HTTPException:
        raise
    except Exception as e:
        trace_exception(e)
        raise HTTPException(status_code=500, detail=f"Failed to delete voice project: {e}")

    assets_path = get_user_discussion_assets_path(current_user.username) / project_id
    if assets_path.exists() and assets_path.is_dir():
        shutil.rmtree(assets_path, ignore_errors=True)
    return {"message": f"Voice project '{project_id}' deleted."}


# --------------------------------------------------------------------------- #
# Memo artefacts: materialize a transcription as REAL workspace state.
#
# The Voices Studio must never paste a whole transcript into a chat message and
# hope the model "writes a file". Instead it registers two first-class artefacts
# in the project discussion — a Markdown document holding the editable
# transcript, and the original audio preserved `as_is` — then marks BOTH as
# FULL (loaded/visible) so the LLM reads them from context and can drive the
# normal artefact/tool pipeline (export to docx/pdf/xlsx/...).
# --------------------------------------------------------------------------- #


@voices_studio_router.post("/projects/{project_id}/memo-artefacts", response_model=Dict[str, Any])
async def register_memo_artefacts(
    project_id: str,
    transcript: str = Form(...),
    transcript_title: str = Form(default="transcript.md"),
    file: Optional[UploadFile] = File(default=None),
    audio_title: Optional[str] = Form(default=None),
    speaker_labels: bool = Form(default=False),
    segments_json: Optional[str] = Form(default=None),
    segments_title: str = Form(default="viz_segments.json"),
    current_user: UserAuthDetails = Depends(get_current_active_user),
):
    """Store the transcript (and optional audio) as visible artefacts.

    Returns the artefact titles so the caller can reference them in the
    follow-up instruction it sends to the model. Both artefacts are set to
    ``FULL`` visibility so they are injected into the next generation's
    context instead of being pasted as message text.
    """
    from lollms_client.lollms_artefact import ArtefactVisibility

    discussion = get_user_discussion(
        current_user.username, project_id, create_if_missing=False
    )
    if not discussion:
        raise HTTPException(status_code=404, detail="Voice project not found.")

    clean_transcript = (transcript or "").strip()
    if not clean_transcript:
        raise HTTPException(status_code=400, detail="Transcript cannot be empty.")

    safe_title = secure_filename(transcript_title or "transcript.md") or "transcript.md"
    if not safe_title.lower().endswith(".md"):
        safe_title += ".md"

    created: Dict[str, Any] = {"transcript": None, "audio": None, "segments": None, "warnings": []}

    # 1) Transcript document (Markdown, FULL so it enters context).
    try:
        discussion.add_artefact(
            safe_title,
            clean_transcript,
            author=current_user.username,
            active=False,
            artefact_type="document",
        )
        discussion.artefacts.set_visibility(safe_title, ArtefactVisibility.FULL)
        created["transcript"] = safe_title
    except Exception as e:
        trace_exception(e)
        raise HTTPException(status_code=500, detail=f"Failed to register transcript artefact: {e}")

    # 2) Original audio, preserved byte-for-byte via the `as_is` import mode.
    if file is not None:
        import tempfile
        suffix = Path(file.filename or "meeting_audio.wav").suffix or ".wav"
        tmp_path: Optional[Path] = None
        try:
            with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
                tmp.write(await file.read())
                tmp_path = Path(tmp.name)

            audio_name = secure_filename(audio_title or file.filename or f"audio{suffix}") or f"audio{suffix}"
            result = discussion.import_file(
                path=tmp_path,
                mode="as_is",
                title=audio_name,
                activate=True,
                on_conflict="suffix",
            )
            audio_art = result.get("text_artefact") if isinstance(result, dict) else None
            resolved_audio_title = None
            if isinstance(audio_art, dict):
                resolved_audio_title = audio_art.get("title")
            resolved_audio_title = resolved_audio_title or audio_name
            try:
                discussion.artefacts.set_visibility(resolved_audio_title, ArtefactVisibility.FULL)
            except Exception as vis_err:
                created["warnings"].append(f"Audio registered but not set to FULL: {vis_err}")
            created["audio"] = resolved_audio_title
        except Exception as e:
            trace_exception(e)
            created["warnings"].append(f"Audio artefact skipped: {e}")
        finally:
            if tmp_path is not None and tmp_path.exists():
                tmp_path.unlink(missing_ok=True)

    # 3) Optional structured timed-segment JSON (Text Visualizer), also FULL so
    # the visualizer engineer can read the exact schedule from context.
    if segments_json and segments_json.strip():
        seg_title = secure_filename(segments_title or "viz_segments.json") or "viz_segments.json"
        if not seg_title.lower().endswith(".json"):
            seg_title += ".json"
        try:
            discussion.add_artefact(
                seg_title,
                segments_json.strip(),
                author=current_user.username,
                active=False,
                artefact_type="document",
            )
            discussion.artefacts.set_visibility(seg_title, ArtefactVisibility.FULL)
            created["segments"] = seg_title
        except Exception as e:
            trace_exception(e)
            created["warnings"].append(f"Segments artefact skipped: {e}")

    try:
        discussion.commit()
    except Exception:
        pass

    return created


# --------------------------------------------------------------------------- #
# Asynchronous Speech-to-Text (STT) jobs with LIVE progress.
#
# Transcribing long audio (a 15+ minute meeting) can far exceed an HTTP
# request's practical lifetime, so a synchronous POST would both time out on
# the client and report no progress. Instead we start a background job that
# runs the STT engine with its native `progress_callback`, expose the live
# fraction + stage via a polling endpoint, and hand back the final transcript
# when the job completes. Jobs are ephemeral (in-memory, per-process) and are
# pruned after completion/expiry.
# --------------------------------------------------------------------------- #

_STT_JOBS: Dict[str, Dict[str, Any]] = {}
_STT_JOBS_LOCK = threading.Lock()
_STT_JOB_TTL_SECONDS = 3600  # keep finished jobs for 1h so late polls succeed


def _stt_job_cleanup():
    """Drop finished jobs older than the TTL. Best-effort, never raises."""
    now = time.time()
    with _STT_JOBS_LOCK:
        stale = [
            jid for jid, job in _STT_JOBS.items()
            if job.get("finished_at") and (now - job["finished_at"]) > _STT_JOB_TTL_SECONDS
        ]
        for jid in stale:
            _STT_JOBS.pop(jid, None)


def _stt_job_update(job_id: str, **fields):
    with _STT_JOBS_LOCK:
        job = _STT_JOBS.get(job_id)
        if job is not None:
            job.update(fields)


def _run_stt_job(job_id: str, audio_bytes: bytes, language: Optional[str], mode: str,
                 voice_sample_bytes: Optional[List[bytes]] = None):
    """Background worker: runs the requested STT mode and records progress.

    Progress events (fraction 0..1 + a human stage label) are pushed into the
    shared job record so the polling endpoint can report a real progress bar.
    The heavy imports + client build happen inside the thread so the initial
    POST returns instantly.
    """
    from backend.generation import stt as stt_mod

    def _on_progress(fraction, info=None):
        _stt_job_update(
            job_id,
            fraction=max(0.0, min(1.0, float(fraction or 0.0))),
            stage=info or "Transcribing…",
        )

    try:
        from backend.session import build_lollms_client_from_params
        lc = build_lollms_client_from_params(
            username=_stt_job_owner(job_id), load_llm=False, load_stt=True
        )
        if not lc or not lc.stt:
            raise RuntimeError("STT service is not configured for this user.")

        _on_progress(0.02, "Preparing audio…")
        if mode == "diarize":
            result = stt_mod._execute_diarization(
                lc.stt, audio_bytes, voice_sample_bytes or [], language,
                progress_callback=_on_progress,
            )
        elif mode == "timestamps":
            result = stt_mod._execute_timestamped(
                lc.stt, audio_bytes, language, progress_callback=_on_progress,
            )
        else:
            result = {"text": stt_mod._execute_transcription(
                lc.stt, audio_bytes, language, progress_callback=_on_progress
            )}

        _stt_job_update(
            job_id, status="completed", finished_at=time.time(),
            fraction=1.0, stage="Done", result=result,
        )
    except Exception as e:
        trace_exception(e)
        _stt_job_update(
            job_id, status="failed", finished_at=time.time(),
            error=str(e) or "Transcription failed.",
        )


def _stt_job_owner(job_id: str) -> str:
    with _STT_JOBS_LOCK:
        job = _STT_JOBS.get(job_id) or {}
        return job.get("owner", "")


def _start_stt_job(owner: str, audio_bytes: bytes, language: Optional[str], mode: str,
                   voice_sample_bytes: Optional[List[bytes]] = None) -> str:
    _stt_job_cleanup()
    job_id = uuid.uuid4().hex
    with _STT_JOBS_LOCK:
        _STT_JOBS[job_id] = {
            "id": job_id,
            "owner": owner,
            "mode": mode,
            "status": "running",
            "fraction": 0.0,
            "stage": "Queued…",
            "result": None,
            "error": None,
            "created_at": time.time(),
            "finished_at": None,
        }
    thread = threading.Thread(
        target=_run_stt_job,
        args=(job_id, audio_bytes, language, mode, voice_sample_bytes),
        daemon=True,
    )
    thread.start()
    return job_id


async def _collect_stt_request(file: UploadFile, language: Optional[str], mode: str,
                               voice_samples: Optional[List[UploadFile]]):
    audio_bytes = await file.read()
    if not audio_bytes:
        raise HTTPException(status_code=400, detail="Empty audio file provided.")
    sample_bytes: List[bytes] = []
    for sample in (voice_samples or []):
        try:
            sample_bytes.append(await sample.read())
        except Exception:
            continue
    return audio_bytes, sample_bytes


@voices_studio_router.post("/stt/jobs", response_model=Dict[str, Any], status_code=202)
async def start_stt_job_plain(
    file: UploadFile = File(...),
    language: str = Form(default=None),
    current_user: UserAuthDetails = Depends(get_current_active_user),
):
    """Start a plain (bulk text) transcription job; returns ``{job_id}``."""
    audio_bytes, _ = await _collect_stt_request(file, language, "text", None)
    job_id = _start_stt_job(current_user.username, audio_bytes, language, "text")
    return {"job_id": job_id}


@voices_studio_router.post("/stt/jobs/timestamps", response_model=Dict[str, Any], status_code=202)
async def start_stt_job_timestamps(
    file: UploadFile = File(...),
    language: str = Form(default=None),
    current_user: UserAuthDetails = Depends(get_current_active_user),
):
    """Start a timestamped transcription job (Text Visualizer); returns ``{job_id}``."""
    audio_bytes, _ = await _collect_stt_request(file, language, "timestamps", None)
    job_id = _start_stt_job(current_user.username, audio_bytes, language, "timestamps")
    return {"job_id": job_id}


@voices_studio_router.post("/stt/jobs/diarize", response_model=Dict[str, Any], status_code=202)
async def start_stt_job_diarize(
    file: UploadFile = File(...),
    voice_samples: List[UploadFile] = File(default=[]),
    language: str = Form(default=None),
    current_user: UserAuthDetails = Depends(get_current_active_user),
):
    """Start a diarized transcription job (Meeting Memo); returns ``{job_id}``."""
    audio_bytes, sample_bytes = await _collect_stt_request(
        file, language, "diarize", voice_samples
    )
    job_id = _start_stt_job(
        current_user.username, audio_bytes, language, "diarize", sample_bytes
    )
    return {"job_id": job_id}


@voices_studio_router.get("/stt/jobs/{job_id}", response_model=Dict[str, Any])
async def get_stt_job(
    job_id: str,
    current_user: UserAuthDetails = Depends(get_current_active_user),
):
    """Poll a transcription job: returns status, live ``fraction`` + ``stage``,
    and — once completed — the ``result``. Ownership is enforced."""
    with _STT_JOBS_LOCK:
        job = _STT_JOBS.get(job_id)
        if job is None:
            raise HTTPException(status_code=404, detail="Transcription job not found.")
        if job.get("owner") != current_user.username:
            raise HTTPException(status_code=403, detail="Not authorized for this job.")
        snapshot = {
            "id": job["id"],
            "status": job["status"],
            "fraction": job["fraction"],
            "stage": job["stage"],
            "result": job.get("result"),
            "error": job.get("error"),
        }
    return snapshot


# --------------------------------------------------------------------------- #
# Local audio engine capabilities (audio.cpp shared daemon & friends).
#
# The studio surfaces what the bound TTS/STT engine can actually do so the UI
# can offer preset voices, voice cloning, model-family routing, device pinning
# and shared-daemon diagnostics — all feature-detected through `tts_engine`
# so non-audio.cpp bindings degrade gracefully.
# --------------------------------------------------------------------------- #


def _load_tts_engine(current_user: UserAuthDetails):
    lc = build_lollms_client_from_params(
        username=current_user.username, load_llm=False, load_tts=True
    )
    return getattr(lc, "tts", None)


def _load_stt_engine(current_user: UserAuthDetails):
    lc = build_lollms_client_from_params(
        username=current_user.username, load_llm=False, load_stt=True
    )
    return getattr(lc, "stt", None)


@voices_studio_router.get("/engine/status", response_model=Dict[str, Any])
async def get_tts_engine_status(current_user: UserAuthDetails = Depends(get_current_active_user)):
    """Report the bound TTS engine: capabilities, shared-daemon state, port."""
    engine = _load_tts_engine(current_user)
    return tts_engine.engine_status(engine)


@voices_studio_router.get("/engine/stt-status", response_model=Dict[str, Any])
async def get_stt_engine_status(current_user: UserAuthDetails = Depends(get_current_active_user)):
    """Report the bound STT engine: capabilities, shared-daemon state, port."""
    engine = _load_stt_engine(current_user)
    return tts_engine.engine_status(engine)


@voices_studio_router.get("/engine/models", response_model=Dict[str, Any])
async def get_tts_engine_models(
    current_user: UserAuthDetails = Depends(get_current_active_user),
    include_zoo_details: bool = False,
):
    """List installable/installed TTS models (never voices). Optionally returns
    the full zoo catalogue (repo, file, voices, cloning flag, tags)."""
    engine = _load_tts_engine(current_user)
    result = tts_engine.list_models(engine)
    if include_zoo_details:
        result["zoo_details"] = tts_engine.get_zoo(engine)
    return result


@voices_studio_router.get("/engine/voices", response_model=Dict[str, Any])
async def get_tts_engine_voices(
    model: Optional[str] = None,
    profile_alias: Optional[str] = None,
    current_user: UserAuthDetails = Depends(get_current_active_user),
):
    """Return the preset voices of the active (or requested) TTS model.

    Uses the profile-aware hook ``list_voices_for_profile(profile)`` when a
    profile alias is supplied (docs §1.2), falling back to ``list_voices``.
    """
    engine = _load_tts_engine(current_user)
    profile = {"alias": profile_alias} if profile_alias else None
    return tts_engine.list_voices(engine, model=model, profile=profile)


@voices_studio_router.post("/engine/voice", response_model=Dict[str, Any])
async def set_tts_engine_voice(
    payload: Dict[str, Any],
    current_user: UserAuthDetails = Depends(get_current_active_user),
):
    """Select the default voice (binding ``set_voice(voice, profile)``)."""
    engine = _load_tts_engine(current_user)
    voice = (payload or {}).get("voice")
    profile = (payload or {}).get("profile")
    if profile is not None and not isinstance(profile, dict):
        profile = {"alias": str(profile)}
    return tts_engine.set_voice(engine, voice, profile=profile)


@voices_studio_router.post("/engine/voices/upload", response_model=Dict[str, Any])
async def upload_tts_engine_voice(
    name: str = Form(...),
    file: UploadFile = File(...),
    current_user: UserAuthDetails = Depends(get_current_active_user),
):
    """Register a custom/cloned voice with the binding itself (XTTS, voxtral…)."""
    engine = _load_tts_engine(current_user)
    if engine is None:
        raise HTTPException(status_code=400, detail="Text-to-Speech (TTS) service is not configured or active.")
    clean_name = name.strip()
    if not clean_name:
        raise HTTPException(status_code=400, detail="Voice name cannot be empty.")
    user_voices_path = get_user_voices_path(current_user.username)
    suffix = Path(file.filename or "reference.wav").suffix or ".wav"
    temp_path = user_voices_path / f"engine_upload_{uuid.uuid4().hex}{suffix}"
    try:
        with open(temp_path, "wb") as buffer:
            shutil.copyfileobj(file.file, buffer)
        return tts_engine.upload_voice(engine, str(temp_path.resolve()), name=clean_name)
    finally:
        file.file.close()
        temp_path.unlink(missing_ok=True)


@voices_studio_router.delete("/engine/voices/{name}", response_model=Dict[str, Any])
async def delete_tts_engine_voice(
    name: str,
    current_user: UserAuthDetails = Depends(get_current_active_user),
):
    """Remove a custom voice registered with the binding."""
    engine = _load_tts_engine(current_user)
    return tts_engine.delete_voice(engine, name)


@voices_studio_router.post("/engine/unload", response_model=Dict[str, Any])
async def unload_tts_engine_model(
    payload: Optional[Dict[str, Any]] = None,
    current_user: UserAuthDetails = Depends(get_current_active_user),
):
    """Free the loaded model's memory (binding resource contract, docs §1.3)."""
    engine = _load_tts_engine(current_user)
    return tts_engine.unload_model(engine, (payload or {}).get("model"))


@voices_studio_router.get("/engine/devices", response_model=Dict[str, Any])
async def get_tts_engine_devices(current_user: UserAuthDetails = Depends(get_current_active_user)):
    """List compute devices / backends supported by the local TTS runtime."""
    engine = _load_tts_engine(current_user)
    return tts_engine.list_devices(engine)


@voices_studio_router.get("/engine/check", response_model=Dict[str, Any])
async def check_tts_engine_runtime(current_user: UserAuthDetails = Depends(get_current_active_user)):
    """Verify the local audio.cpp runtime (binaries, eSpeak) is installed."""
    engine = _load_tts_engine(current_user)
    return tts_engine.check_runtime(engine)




@voices_studio_router.post("/engine/device", response_model=Dict[str, Any])
async def set_tts_engine_device(
    payload: Dict[str, Any],
    current_user: UserAuthDetails = Depends(get_current_active_user),
):
    """Pin the TTS engine backend/device/threads for the active profile."""
    engine = _load_tts_engine(current_user)
    return tts_engine.set_device(
        engine,
        backend=(payload or {}).get("backend"),
        device=(payload or {}).get("device"),
        device_name=(payload or {}).get("device_name"),
        threads=(payload or {}).get("threads"),
    )


@voices_studio_router.post("/engine/daemon/start", response_model=Dict[str, Any])
async def start_tts_engine_daemon(
    payload: Optional[Dict[str, Any]] = None,
    current_user: UserAuthDetails = Depends(get_current_active_user),
):
    """Ensure the shared audio.cpp daemon is running (attach or start)."""
    engine = _load_tts_engine(current_user)
    model = (payload or {}).get("model")
    timeout_s = float((payload or {}).get("timeout_s", 45.0) or 45.0)
    return tts_engine.ensure_daemon(engine, model=model, timeout_s=timeout_s)


@voices_studio_router.post("/engine/daemon/stop", response_model=Dict[str, Any])
async def stop_tts_engine_daemon(current_user: UserAuthDetails = Depends(get_current_active_user)):
    """Unload the resident model (and stop the daemon only if we spawned it)."""
    engine = _load_tts_engine(current_user)
    return tts_engine.shutdown_daemon(engine)


@voices_studio_router.post("/engine/runtime/install", response_model=Dict[str, Any])
async def install_tts_engine_runtime(
    payload: Optional[Dict[str, Any]] = None,
    current_user: UserAuthDetails = Depends(get_current_active_user),
):
    """Install or repair the local audio.cpp runtime (prebuilt archive)."""
    engine = _load_tts_engine(current_user)
    accelerator = (payload or {}).get("accelerator")
    force = bool((payload or {}).get("force", False))
    return tts_engine.install_runtime(engine, accelerator=accelerator, force=force)


@voices_studio_router.post("/engine/models/install", response_model=Dict[str, Any])
async def install_tts_engine_model(
    payload: Dict[str, Any],
    current_user: UserAuthDetails = Depends(get_current_active_user),
):
    """Install a zoo model by id or integer list position (backend contract)."""
    engine = _load_tts_engine(current_user)
    identifier = (payload or {}).get("model") or (payload or {}).get("model_name")
    index = (payload or {}).get("index")
    if index is not None:
        try:
            index = int(index)
        except (TypeError, ValueError):
            raise HTTPException(status_code=400, detail="Invalid zoo index.")
    return tts_engine.install_model(engine, identifier=identifier, index=index)


@voices_studio_router.post("/engine/espeak/install", response_model=Dict[str, Any])
async def install_tts_engine_espeak(current_user: UserAuthDetails = Depends(get_current_active_user)):
    """Install eSpeak-ng (Kokoro-family TTS dependency) via pipmaster."""
    engine = _load_tts_engine(current_user)
    return tts_engine.install_espeak(engine)


@voices_studio_router.post("/engine/clone", response_model=Dict[str, Any])
async def clone_voice_with_engine(
    payload: Dict[str, Any],
    current_user: UserAuthDetails = Depends(get_current_active_user),
    db: Session = Depends(get_db),
):
    """Synthesise ``text`` by cloning the selected voice profile's reference.

    Body: ``{text, voice_id, reference_text?, language?, model?, voice?}``.
    Returns ``{audio_b64, meta}``. Cloning uses the profile's reference audio as
    ``reference_audio`` (never as ``voice``), so the audio.cpp shared daemon gets
    the right payload.
    """
    text = _clean_text_for_tts((payload or {}).get("text") or "")
    if not text:
        raise HTTPException(status_code=400, detail="Text to synthesize cannot be empty.")

    engine = _load_tts_engine(current_user)
    if engine is None:
        raise HTTPException(status_code=400, detail="Text-to-Speech (TTS) service is not configured or active.")

    voice_id = (payload or {}).get("voice_id")
    reference_audio_path = None
    language_to_use = (payload or {}).get("language") or None

    if voice_id:
        voice = db.query(DBUserVoice).filter(
            DBUserVoice.id == voice_id, DBUserVoice.owner_user_id == current_user.id
        ).first()
        if not voice:
            raise HTTPException(status_code=404, detail="Voice profile not found.")
        user_voices_path = get_user_voices_path(current_user.username)
        candidate = user_voices_path / secure_filename(voice.file_path)
        if not candidate.exists():
            raise HTTPException(status_code=404, detail="Voice reference audio not found on disk.")
        reference_audio_path = str(candidate.resolve())
        if not language_to_use:
            language_to_use = voice.language

    if not reference_audio_path:
        raise HTTPException(status_code=400, detail="A voice profile with reference audio is required for cloning.")

    try:
        result = tts_engine.clone_voice(
            engine,
            text,
            reference_audio=reference_audio_path,
            reference_text=(payload or {}).get("reference_text"),
            model=(payload or {}).get("model"),
            language=language_to_use,
        )
        return {"audio_b64": result["audio_b64"], "meta": result.get("meta", {})}
    except HTTPException:
        raise
    except Exception as e:
        trace_exception(e)
        raise HTTPException(status_code=500, detail=f"Voice cloning failed: {e}")


class GenerateTextRequest(BaseModel):
    text: Optional[str] = None
    instruction: Optional[str] = None


@voices_studio_router.post("/generate-text")
def generate_visualizer_text(
    payload: GenerateTextRequest,
    current_user: UserAuthDetails = Depends(get_current_active_user)
):
    """Create or rewrite plain text destined to be visualized.

    - Empty ``text`` -> create new text guided by ``instruction`` (a topic/prompt).
    - Non-empty ``text`` -> rewrite/edit the existing text guided by ``instruction``.
    Returns the resulting plain text only.
    """
    existing = (payload.text or "").strip()
    instruction = (payload.instruction or "").strip()

    if not existing and not instruction:
        raise HTTPException(status_code=400, detail="Provide a prompt/instruction to create text, or existing text to rewrite.")

    lc_llm = build_lollms_client_from_params(username=current_user.username, load_llm=True)
    if not getattr(lc_llm, "llm", None):
        raise HTTPException(status_code=400, detail="Language model service is not configured.")

    system_prompt = (
        "You are a skilled writer preparing plain text that will be used as the script for an audio-synced "
        "animated visualizer. The text is shown on screen in short lines, so keep it vivid, concise and well paced "
        "(one idea per line, no markdown, no headings, no bullet characters). Output ONLY the final text without commentary or quotes."
    )

    if existing:
        user_prompt = (
            "Rewrite the following text according to this instruction.\n"
            f"Instruction: {instruction or 'Improve, tighten and make it more engaging while keeping the meaning.'}\n\n"
            f"Original text:\n{existing}\n\n"
            "Return only the rewritten text."
        )
    else:
        user_prompt = (
            f"Create a short, engaging text to visualize from this prompt:\n{instruction}\n\n"
            "Return only the text, one idea per line, no extra commentary."
        )

    try:
        generated = lc_llm.generate_text(user_prompt, system_prompt=system_prompt, max_new_tokens=1024)
        generated = (generated or "").strip()
        # Strip a surrounding code fence if the model wrapped the answer.
        if generated.startswith("```") and generated.endswith("```"):
            generated = generated.strip("`").strip()
    except Exception as e:
        trace_exception(e)
        raise HTTPException(status_code=500, detail=f"Text generation failed: {e}")

    if not generated:
        raise HTTPException(status_code=500, detail="The language model returned an empty response.")

    return {"text": generated}