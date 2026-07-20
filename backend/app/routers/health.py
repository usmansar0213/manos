"""Health/status endpoint: reports OpenAI/Gmail/WhatsApp/skills config state."""

from fastapi import APIRouter

from ..config import settings
from ..gmail_client import gmail_settings_status
from ..openai_client import openai_configured
from ..whatsapp_client import whatsapp_settings_status
from ..skills.registry import skill_registry

router = APIRouter()


@router.get("/api/health")
def health():
    openai_ready = openai_configured()
    gemini_ready = settings.is_configured
    voice_api_configured = openai_configured()
    ai_provider = "gpt" if openai_ready else "gemini" if gemini_ready else None
    ai_model = settings.openai_model if openai_ready else settings.gemini_model if gemini_ready else None
    return {
        "status": "ok",
        "ai_configured": bool(ai_provider),
        "ai_provider": ai_provider,
        "ai_model": ai_model,
        "openai_configured": openai_ready,
        "openai_model": settings.openai_model,
        "voice_api_configured": voice_api_configured,
        "voice_api_provider": "openai" if voice_api_configured else None,
        "voice_stt_model": settings.openai_stt_model,
        "voice_tts_model": settings.openai_tts_model,
        "voice_tts_lang": settings.openai_tts_lang,
        "gemini_configured": gemini_ready,
        "credentials_configured": settings.credentials_configured,
        "credentials_error": settings.credentials_error,
        "project": settings.google_cloud_project or None,
        "location": settings.google_cloud_location,
        "model": settings.gemini_model,
        "gmail": gmail_settings_status(),
        "whatsapp": whatsapp_settings_status(),
        "skills": skill_registry.statuses(),
    }
