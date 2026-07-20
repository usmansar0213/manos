import json
import io
import sys
import urllib.error
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_ROOT))

from fastapi.testclient import TestClient

from app.config import settings
from app.main import app
from app.whatsapp_client import MESSAGES_FILE, check_api_connection, refresh_local_inbox, whatsapp_settings_status

AUTH_HEADERS = {"Authorization": f"Bearer {settings.manos_api_token}"} if settings.manos_api_token else {}


def test_refresh_local_inbox_creates_persistent_cache_file():
    if MESSAGES_FILE.exists():
        MESSAGES_FILE.unlink()

    result = refresh_local_inbox()

    assert result["source"] == "whatsapp"
    assert result["mode"] == "webhook_local_cache"
    assert result["can_fetch_remote_history"] is False
    assert result["messages"] == []
    assert MESSAGES_FILE.exists()
    assert json.loads(MESSAGES_FILE.read_text(encoding="utf-8")) == []


def test_whatsapp_status_describes_webhook_cache_limit():
    status = whatsapp_settings_status()

    assert status["refresh_mode"] == "webhook_local_cache"
    assert status["can_fetch_remote_history"] is False
    assert "inbox/history" in status["refresh_note"]
    assert "latest_message" in status


def test_whatsapp_refresh_endpoint_returns_cache_snapshot():
    client = TestClient(app)

    response = client.post("/api/whatsapp/refresh", headers=AUTH_HEADERS)

    assert response.status_code == 200
    payload = response.json()
    assert payload["source"] == "whatsapp"
    assert payload["mode"] == "webhook_local_cache"
    assert payload["can_fetch_remote_history"] is False


def test_whatsapp_webhook_is_public_for_meta_callbacks():
    client = TestClient(app)
    payload = {
        "entry": [
            {
                "changes": [
                    {
                        "value": {
                            "contacts": [
                                {"wa_id": "6280000000000", "profile": {"name": "Webhook Test"}}
                            ],
                            "messages": [
                                {
                                    "id": "wamid.public-test",
                                    "from": "6280000000000",
                                    "timestamp": "1784436000",
                                    "type": "text",
                                    "text": {"body": "tes webhook tanpa auth"},
                                }
                            ],
                        }
                    }
                ]
            }
        ]
    }

    response = client.post("/api/whatsapp/webhook", json=payload)

    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_check_api_connection_uses_authorization_header(monkeypatch):
    class DummyResponse:
        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

        def read(self):
            return b'{"display_phone_number": "+6280000000000", "verified_name": "ManOs", "quality_rating": "GREEN"}'

    captured = {}

    def fake_urlopen(request, timeout=8):
        captured["url"] = request.full_url
        captured["auth"] = request.headers.get("Authorization")
        return DummyResponse()

    monkeypatch.setattr("app.whatsapp_client.urllib.request.urlopen", fake_urlopen)

    result = check_api_connection()

    assert result["ok"] is True
    assert "access_token=" not in captured["url"]
    assert captured["auth"]
    assert captured["auth"].startswith("Bearer ")


def test_check_api_connection_marks_expired_token(monkeypatch):
    meta_error = {
        "error": {
            "message": "Error validating access token: Session has expired on Saturday, 18-Jul-26 18:00:00 PDT. The current time is Saturday, 18-Jul-26 20:22:17 PDT.",
            "type": "OAuthException",
            "code": 190,
            "error_subcode": 463,
        }
    }

    def fake_urlopen(request, timeout=8):
        raise urllib.error.HTTPError(
            request.full_url,
            400,
            "Bad Request",
            hdrs=None,
            fp=io.BytesIO(json.dumps(meta_error).encode("utf-8")),
        )

    monkeypatch.setattr("app.whatsapp_client.urllib.request.urlopen", fake_urlopen)

    result = check_api_connection()

    assert result["ok"] is False
    assert result["token_expired"] is True
    assert result["token_expiry_time"] == "Saturday, 18-Jul-26 18:00:00 PDT"
    assert result["meta_error_code"] == 190
    assert result["meta_error_subcode"] == 463
