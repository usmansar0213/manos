import sys
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_ROOT))

from app import gemini_client  # noqa: E402


def test_web_info_intent_uses_configured_classifier(monkeypatch):
    from app.routing import dispatcher

    def fake_classifier_json_response(system_instruction, payload, *, max_tokens):
        assert "permintaan info dari web" in system_instruction
        assert payload["user_message"] == "cuaca jakarta sekarang"
        assert max_tokens == 160
        return {"intent": "weather", "confidence": 0.9}, "gemini"

    monkeypatch.setattr(dispatcher, "classifier_json_response", fake_classifier_json_response)

    assert dispatcher._web_info_intent("cuaca jakarta sekarang") == "weather"


def test_vscode_local_tool_intent_uses_configured_classifier(monkeypatch):
    from app.turns import vscode_turns

    def fake_classifier_json_response(system_instruction, payload, *, max_tokens):
        assert "router intent ManOs" in system_instruction
        assert "C:\\Manos\\manos-app" in payload["user_message"]
        assert max_tokens == 120
        return {"tool": "local-content-read", "confidence": 0.9}, "gemini"

    monkeypatch.setattr(vscode_turns, "classifier_json_response", fake_classifier_json_response)

    assert vscode_turns._vscode_local_tool_intent("jelaskan isi C:\\Manos\\manos-app", "test-qwen-local") == "local-content-read"


def test_route_tool_intent_uses_configured_classifier(monkeypatch):
    def fake_classifier_json_response(system_instruction, payload, *, max_tokens):
        assert "router tool" in system_instruction
        assert payload["user_message"] == "baca email terbaru dari Google"
        assert max_tokens == 256
        return {"toolIntent": "read_latest_email", "maxResults": 20, "query": "", "senderHint": " Google ", "subjectHint": None, "emailIndex": None, "reason": "user asks for latest email"}, "gemini"

    monkeypatch.setattr(gemini_client, "classifier_json_response", fake_classifier_json_response)

    result = gemini_client.route_tool_intent("baca email terbaru dari Google")

    assert result["toolIntent"] == "read_latest_email"
    assert result["maxResults"] == 10
    assert result["query"] is None
    assert result["senderHint"] == "Google"
    assert result["aiSource"] == "gemini-router"


def test_route_tool_intent_falls_back_when_classifier_fails(monkeypatch):
    def fake_classifier_json_response(system_instruction, payload, *, max_tokens):
        raise RuntimeError("classifier unavailable")

    monkeypatch.setattr(gemini_client, "classifier_json_response", fake_classifier_json_response)

    result = gemini_client.route_tool_intent("cek email")

    assert result["toolIntent"] == "none"
    assert result["aiSource"] == "fallback"
    assert "classifier unavailable" in result["reason"]