"""Text-to-speech and speech-to-text endpoints."""

import re

from fastapi import APIRouter, File, HTTPException, UploadFile
from fastapi.responses import Response

from ..config import settings
from ..gemini_client import transcribe_audio
from ..openai_client import openai_configured, synthesize_speech_openai, transcribe_audio_openai
from ..core.patterns import WHITESPACE_RE
from ..models.chat import STTResponse, TTSRequest

router = APIRouter()


def _sanitize_transcribed_text(text: str) -> str:
    """
    Sanitize transcribed text: remove control chars, validate encoding,
    normalize whitespace. Handles voice transcription errors gracefully.
    """
    if not text or not isinstance(text, str):
        return ""
    # Remove control characters
    text = re.sub(r"[\x00-\x08\x0B\x0C\x0E-\x1F\x7F]", " ", text)
    # Normalize whitespace
    text = re.sub(r"\s+", " ", text).strip()
    return text[:10000]  # Limit to 10K chars


@router.post("/api/tts")
def tts_audio(payload: TTSRequest):
    text = WHITESPACE_RE.sub(" ", payload.text or "").strip()
    if not text:
        raise HTTPException(status_code=400, detail="TTS text is empty.")
    text = text[:1800]

    if not openai_configured():
        raise HTTPException(status_code=503, detail="OpenAI TTS is not configured.")

    tts_lang = settings.openai_tts_lang or "id-ID"
    try:
        audio_bytes = synthesize_speech_openai(text, lang=tts_lang)
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)[:500]) from exc

    return Response(
        content=audio_bytes,
        media_type="audio/wav",
        headers={"Content-Disposition": 'inline; filename="manos-tts.wav"'},
    )


@router.post("/api/stt", response_model=STTResponse)
def stt_audio(file: UploadFile = File(...)):
    # Sengaja "def" biasa (bukan "async def"): transcribe_audio() adalah
    # panggilan Vertex AI yang blocking. Kalau endpoint ini async, panggilan
    # blocking itu menahan seluruh event loop -- semua request lain (chat,
    # health check, dst) ikut antre selama transkripsi berlangsung. Dengan
    # "def" biasa, FastAPI otomatis menjalankannya di threadpool terpisah,
    # sama seperti endpoint /api/chat.
    audio_bytes = file.file.read()
    if not audio_bytes:
        raise HTTPException(status_code=400, detail="Audio is empty")

    errors = []
    if openai_configured():
        try:
            text = transcribe_audio_openai(audio_bytes, file.content_type or "audio/webm")
            # Sanitize transcribed text to remove encoding errors
            text = _sanitize_transcribed_text(text)
            return {"text": text}
        except RuntimeError as exc:
            errors.append(f"OpenAI: {exc}")

    try:
        text = transcribe_audio(audio_bytes, file.content_type or "audio/webm")
        # Sanitize transcribed text to remove encoding errors
        text = _sanitize_transcribed_text(text)
    except RuntimeError as exc:
        errors.append(f"Gemini/Vertex: {exc}")
        raise HTTPException(status_code=503, detail="Voice transcription failed: " + " | ".join(errors)) from exc
    return {"text": text}
