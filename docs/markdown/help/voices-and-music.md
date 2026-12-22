
---
title: Voices & music
summary: Speech-to-text, text-to-speech with custom voices, music generation and meeting memos.
group: studios
order: 2
audience: intermediate
icon: speaker
aliases: tts, stt, voices, music, meeting
---
# Voices & music

LoLLMs speaks and listens: **Voices Studio** manages TTS/STT, **Music Studio** generates music, and DM **meetings** can be recorded and summarised.

## Voices Studio

Open **Voices Studio** from the sidebar.

### Text to speech

- Pick a **voice** from your TTS binding, or **create a custom voice**.
- **Custom voices** can be saved from a short audio sample (zero-shot cloning) where the binding supports it.
- Write text in the visualiser to preview a voice before using it in a chat.
- Enable **auto-read** in a chat to hear every reply.

### Speech to text

- Record with the microphone or upload an audio file.
- The **transcription** uses your configured **STT** binding.
- Voice messages in chats are transcribed automatically when STT is available.

### Meeting memos

Inside a DM you can start a **meeting**: the recording is transcribed, and a **meeting memo** is generated with the summary, decisions and action items. Memos can be attached to a note or an artefact.

## Music Studio

Open **Music Studio** to generate music from a text prompt (requires a **TTM** music binding, e.g. MiniMax Music).

- Describe style, mood, instruments and structure.
- Generated tracks are stored as artefacts with a player.
- Music generation is slow — it runs as a **background task**; follow it in the Task manager.

## In a conversation

- **TTS**: the speaker button on a message reads it aloud.
- **STT**: the microphone in the composer records and transcribes.
- **Video**: a video binding (`TTV`) can produce short videos; see **[Image generation & editing](/help?topic=image-generation)** for the visual side.

## Related

- **[Settings & themes](/help?topic=settings-and-themes)** — TTS / STT profiles
- **[Social & friends](/help?topic=social-friends)** — meetings in DMs
- **[API reference](/help?topic=api-reference)** — `/v1/audio/*`, `/lollms/v1/videos`
