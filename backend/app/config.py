"""
Konfigurasi backend ManOs — mengikuti pola yang sama dengan
GEMINI_VERTEX_SETUP.md (proyek "EVA Platform"): Gemini diakses lewat
Vertex AI (google-cloud-aiplatform), bukan lewat Gemini API key langsung.
"""

import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from dotenv import load_dotenv
import google.auth
from google.auth.exceptions import DefaultCredentialsError

load_dotenv(Path(__file__).resolve().parents[1] / ".env", override=True)


@lru_cache(maxsize=1)
def _google_credentials_status() -> tuple[bool, str | None]:
    credentials_path = os.getenv("GOOGLE_APPLICATION_CREDENTIALS", "").strip()
    if credentials_path and not os.path.exists(credentials_path):
        return False, "Path service-account di GOOGLE_APPLICATION_CREDENTIALS tidak ditemukan."

    try:
        google.auth.default()
    except DefaultCredentialsError as exc:
        return False, str(exc)
    return True, None


@dataclass
class Settings:
    google_cloud_project: str = os.getenv("GOOGLE_CLOUD_PROJECT", "")
    google_cloud_location: str = os.getenv("GOOGLE_CLOUD_LOCATION", "us-central1")
    gemini_model: str = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
    gemini_router_model: str = os.getenv("GEMINI_ROUTER_MODEL", os.getenv("GEMINI_MODEL", "gemini-2.5-flash"))
    intent_classifier_provider: str = os.getenv("INTENT_CLASSIFIER_PROVIDER", "gemini")
    # GPT-5.6 (OpenAI) -- jalur reasoning utama Chief Agent untuk kerja
    # agentic/coding (lihat app/openai_client.py). Hanya butuh satu API key,
    # tanpa setup GCP project seperti Gemini/Vertex.
    openai_api_key: str = os.getenv("OPENAI_API_KEY", "")
    openai_model: str = os.getenv("OPENAI_MODEL", "gpt-5.6-sol")
    openai_router_model: str = os.getenv("OPENAI_ROUTER_MODEL", "gpt-4.1-mini")
    openai_stt_model: str = os.getenv("OPENAI_STT_MODEL", "gpt-4o-mini-transcribe")
    openai_tts_model: str = os.getenv("OPENAI_TTS_MODEL", "gpt-4o-mini-tts")
    openai_tts_voice: str = os.getenv("OPENAI_TTS_VOICE", "alloy")
    openai_tts_lang: str = os.getenv("OPENAI_TTS_LANG", "id-ID")
    openai_image_model: str = os.getenv("OPENAI_IMAGE_MODEL", "gpt-image-2")
    openai_base_url: str = os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1")
    openai_timeout_seconds: float = float(os.getenv("OPENAI_TIMEOUT_SECONDS", "60"))
    # Token bearer sederhana untuk melindungi backend begitu diakses dari
    # lebih dari satu channel/device (lihat CATATAN_PROYEK.md). Kosong =
    # auth dilewati (mode dev lokal), diisi = wajib disertakan tiap request.
    manos_api_token: str = os.getenv("MANOS_API_TOKEN", "")
    qwen_api_key: str = os.getenv("QWEN_API_KEY", "")
    qwen_base_url: str = os.getenv("QWEN_BASE_URL", "https://dashscope-intl.aliyuncs.com/compatible-mode/v1")
    qwen_router_model: str = os.getenv("QWEN_ROUTER_MODEL", "qwen-turbo")
    qwen_timeout_seconds: float = float(os.getenv("QWEN_TIMEOUT_SECONDS", "20"))
    google_application_credentials: str = os.getenv("GOOGLE_APPLICATION_CREDENTIALS", "")
    allowed_origin: str = os.getenv("ALLOWED_ORIGIN", "http://localhost:5173")
    backend_url: str = os.getenv(
        "MANOS_BACKEND_URL",
        f"http://127.0.0.1:{os.getenv('MANOS_BACKEND_PORT', '8001')}",
    )
    frontend_url: str = os.getenv("MANOS_FRONTEND_URL", "http://127.0.0.1:5173")
    whatsapp_access_token: str = os.getenv("WHATSAPP_ACCESS_TOKEN", "")
    whatsapp_phone_number_id: str = os.getenv("WHATSAPP_PHONE_NUMBER_ID", "")
    whatsapp_business_account_id: str = os.getenv("WHATSAPP_BUSINESS_ACCOUNT_ID", "")
    whatsapp_verify_token: str = os.getenv("WHATSAPP_VERIFY_TOKEN", "manos-local-verify-token")
    whatsapp_api_version: str = os.getenv("WHATSAPP_API_VERSION", "v20.0")
    vscode_bridge_url: str = os.getenv("VSCODE_BRIDGE_URL", "http://127.0.0.1:8787")
    vscode_bridge_token: str = os.getenv("VSCODE_BRIDGE_TOKEN", "")

    @property
    def allowed_origins(self) -> list[str]:
        origins = [origin.strip() for origin in self.allowed_origin.split(",") if origin.strip()]
        if "http://localhost:5173" in origins and "http://127.0.0.1:5173" not in origins:
            origins.append("http://127.0.0.1:5173")
        if "http://127.0.0.1:5173" in origins and "http://localhost:5173" not in origins:
            origins.append("http://localhost:5173")
        return origins

    @property
    def is_configured(self) -> bool:
        return bool(self.google_cloud_project and self.credentials_configured)

    @property
    def credentials_configured(self) -> bool:
        ready, _ = _google_credentials_status()
        return ready

    @property
    def credentials_error(self) -> str | None:
        _, error = _google_credentials_status()
        return error

    @property
    def whatsapp_configured(self) -> bool:
        return bool(self.whatsapp_access_token and self.whatsapp_phone_number_id)


settings = Settings()
