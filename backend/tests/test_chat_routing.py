"""
Regression tests untuk routing /api/chat.

Ditulis setelah ditemukan (dan diperbaiki) ~216 baris kode mati di chat():
regex yang sama sudah dicek di dalam _policy_route_turn (lanes), lalu
dicek ULANG persis sama di chat() -- padahal hasilnya pasti sama (None)
karena payload.message tidak berubah di antara dua pengecekan itu.

Test di sini menjaga dua hal:
1. Fast path small-talk tetap menjawab tanpa memanggil VS Code Bridge / Gemini.
2. chat() tidak lagi punya blok regex duplikat yang tidak pernah tereksekusi.

Catatan modularisasi: chat() sekarang tinggal di app/routers/chat.py dan
_vscode_agent_turn di app/turns/vscode_turns.py (bukan lagi app/main.py),
jadi guard statis di bawah membaca dari file-file itu.

Jalankan dari folder backend/:
    pytest tests/test_chat_routing.py -v
"""

import ast
import re
import sys
from pathlib import Path

import pytest

BACKEND_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_ROOT))

from fastapi.testclient import TestClient  # noqa: E402

from app.config import settings  # noqa: E402
from app.main import app  # noqa: E402

client = TestClient(app)
AUTH_HEADERS = {"Authorization": f"Bearer {settings.manos_api_token}"} if settings.manos_api_token else {}


@pytest.fixture(autouse=True)
def disable_live_intent_classifier(monkeypatch):
    from app.routing import dispatcher

    monkeypatch.setattr(dispatcher, "classify_intent_openai", lambda message, context=None: None)


def post_chat(payload: dict):
    return client.post("/api/chat", json=payload, headers=AUTH_HEADERS)


def test_small_talk_fastpath_answers_without_ai_source():
    """"halo" harus dijawab lewat fast path lokal (manos-fastpath), instan,
    tanpa pernah menyentuh VS Code Bridge atau Gemini."""
    response = post_chat({"message": "halo", "sessionId": "test-smalltalk"})
    assert response.status_code == 200
    data = response.json()
    assert data["aiSource"] == "manos-fastpath"
    assert data["resultText"]


def test_apa_kabar_routes_to_small_talk_not_calendar():
    response = post_chat({"message": "Apa kabar?", "sessionId": "test-apa-kabar"})
    assert response.status_code == 200
    data = response.json()
    assert data["aiSource"] == "manos-fastpath"
    assert data["agent"] == "Chief Agent"
    assert "kalender" not in data["resultText"].lower()


def test_composed_small_talk_routes_to_fastpath_not_marketplace_with_old_context():
    from app.memory.conversation_store import update_working_context

    session_id = "test-composed-smalltalk-old-marketplace-context"
    update_working_context(session_id, {"lastMarketplace": {"query": "sepeda motor listrik Beliin sepatu Adidas"}})

    for message in ["Halo, apa kabar?", "Apa kabar, Bapak", "Nama siapa, Bro"]:
        response = post_chat({"message": message, "sessionId": session_id})
        assert response.status_code == 200
        data = response.json()
        assert data["aiSource"] == "manos-fastpath"
        assert data["agent"] == "Chief Agent"
        assert "Tokopedia" not in data["resultText"]


def test_whats_up_routes_to_small_talk_not_marketplace_with_old_context():
    from app.memory.conversation_store import update_working_context

    session_id = "test-whats-up-old-marketplace-context"
    update_working_context(session_id, {"lastMarketplace": {"query": "sepeda motor listrik Beliin sepatu Adidas"}})

    response = post_chat({"message": "What's up, bro?", "sessionId": session_id})
    assert response.status_code == 200
    data = response.json()
    assert data["aiSource"] == "manos-fastpath"
    assert data["agent"] == "Chief Agent"
    assert "Tokopedia" not in data["resultText"]


def test_english_identity_question_answers_in_english(monkeypatch):
    from app.models.chat import ChatRequest
    from app.routing import dispatcher

    monkeypatch.setattr(dispatcher, "classify_intent_openai", lambda message, context=None: None)

    result, trace = dispatcher._policy_route_turn(
        ChatRequest(message="What is your name", sessionId="test-english-identity"),
        "test-english-identity",
    )

    selected = next(item for item in trace if item["selected"])
    assert selected["lane"] == "backend_app"
    assert result["aiSource"] == "intent-classifier"
    assert result["resultText"].startswith("My name is ManOs")
    assert "Nama saya" not in result["resultText"]


def test_misheard_wake_word_english_identity_still_answers_in_english(monkeypatch):
    from app.models.chat import ChatRequest
    from app.routing import dispatcher

    monkeypatch.setattr(dispatcher, "classify_intent_openai", lambda message, context=None: None)

    result, trace = dispatcher._policy_route_turn(
        ChatRequest(message="manus What is your name What is your name", sessionId="test-manus-english-identity"),
        "test-manus-english-identity",
    )

    selected = next(item for item in trace if item["selected"])
    assert selected["lane"] == "backend_app"
    assert result["resultText"].startswith("My name is ManOs")


def test_gpt_intent_classifier_small_talk_returns_local_turn_without_regex(monkeypatch):
    from app.models.chat import ChatRequest
    from app.routing import dispatcher

    monkeypatch.setattr(
        dispatcher,
        "classify_intent_openai",
        lambda message, context=None: {"intent": "small_talk", "confidence": 0.9, "reason": "greeting"},
    )

    result, trace = dispatcher._policy_route_turn(ChatRequest(message="random non regex greeting text"), "test-gpt-small-talk")

    selected = next(item for item in trace if item["selected"])
    assert selected["lane"] == "intent_classifier"
    assert result["aiSource"] == "manos-fastpath"
    assert "kalender" not in result["resultText"].lower()


def test_whatsapp_latest_request_routes_to_whatsapp_turn(monkeypatch):
    from app.models.chat import ChatRequest
    from app.routing import dispatcher
    from app.turns import whatsapp_turns

    captured = {}

    def fake_list_messages(limit=10):
        captured["limit"] = limit
        return [
            {"profileName": "Ari", "text": "Pesan satu"},
            {"profileName": "Bima", "text": "Pesan dua"},
            {"profileName": "Citra", "text": "Pesan tiga"},
        ][:limit]

    monkeypatch.setattr(whatsapp_turns, "list_messages", fake_list_messages)

    result, trace = dispatcher._policy_route_turn(
        ChatRequest(message="cek WhatsApp ketiga WhatsApp ketiga teratas", sessionId="test-whatsapp-latest"),
        "test-whatsapp-latest",
    )

    selected = next(item for item in trace if item["selected"])
    assert selected["lane"] == "backend_app"
    assert result["aiSource"] == "whatsapp"
    assert result["agent"] == "WhatsApp Agent"
    assert captured["limit"] == 3
    assert "I found 3 recent WhatsApp messages" in result["resultText"]


def test_gpt_intent_classifier_routes_whatsapp_latest(monkeypatch):
    from app.models.chat import ChatRequest
    from app.routing import dispatcher

    called = {"max_results": None}

    monkeypatch.setattr(
        dispatcher,
        "classify_intent_openai",
        lambda message, context=None: {"intent": "whatsapp.latest", "confidence": 0.9, "reason": "wa latest"},
    )

    def fake_latest_whatsapp_turn(max_results=5, session_id="default"):
        called["max_results"] = max_results
        return {
            "capability": "Communication",
            "department": "communication",
            "agent": "WhatsApp Agent",
            "objectives": ["Membaca pesan WhatsApp terbaru"],
            "tasks": ["Baca inbox WhatsApp lokal"],
            "actionType": None,
            "resultText": "Pesan WhatsApp terbaru.",
            "memoryProposal": None,
            "aiSource": "whatsapp",
        }

    monkeypatch.setattr(dispatcher, "_latest_whatsapp_turn", fake_latest_whatsapp_turn)

    result, trace = dispatcher._policy_route_turn(
        ChatRequest(message="baca 3 pesan WA terbaru", sessionId="test-whatsapp-classifier"),
        "test-whatsapp-classifier",
    )

    selected = next(item for item in trace if item["selected"])
    assert selected["lane"] == "intent_classifier"
    assert result["aiSource"] == "whatsapp"
    assert called["max_results"] == 3


def test_gpt_intent_classifier_routes_whatsapp_read_index(monkeypatch):
    from app.models.chat import ChatRequest
    from app.routing import dispatcher

    called = {"message": None}

    monkeypatch.setattr(
        dispatcher,
        "classify_intent_openai",
        lambda message, context=None: {"intent": "whatsapp.read_index", "confidence": 0.9, "reason": "wa index"},
    )

    def fake_whatsapp_read_index_turn(message):
        called["message"] = message
        return {
            "capability": "Communication",
            "department": "communication",
            "agent": "WhatsApp Agent",
            "objectives": ["Membaca pesan WhatsApp berdasarkan nomor"],
            "tasks": ["Pilih pesan WhatsApp"],
            "actionType": None,
            "resultText": "Pesan WhatsApp nomor 2.",
            "memoryProposal": None,
            "aiSource": "whatsapp",
        }

    monkeypatch.setattr(dispatcher, "_whatsapp_read_index_turn", fake_whatsapp_read_index_turn)

    result, trace = dispatcher._policy_route_turn(
        ChatRequest(message="baca WA nomor 2", sessionId="test-whatsapp-read-index"),
        "test-whatsapp-read-index",
    )

    selected = next(item for item in trace if item["selected"])
    assert selected["lane"] == "intent_classifier"
    assert result["aiSource"] == "whatsapp"
    assert called["message"] == "baca WA nomor 2"


def test_whatsapp_latest_sets_selection_and_followup_number_reads_message(monkeypatch):
    from app.models.chat import ChatRequest
    from app.routing import dispatcher
    from app.turns import whatsapp_turns

    messages = [
        {"id": "wa-1", "profileName": "Ari", "from": "111", "text": "Pesan satu", "timestamp": "1001"},
        {"id": "wa-2", "profileName": "Bima", "from": "222", "text": "Pesan dua lengkap", "timestamp": "1002"},
        {"id": "wa-3", "profileName": "Citra", "from": "333", "text": "Pesan tiga", "timestamp": "1003"},
    ]

    monkeypatch.setattr(whatsapp_turns, "list_messages", lambda limit=10: messages[:limit])

    session_id = "test-whatsapp-selection"
    list_result, list_trace = dispatcher._policy_route_turn(
        ChatRequest(message="cek 3 pesan WhatsApp terbaru", sessionId=session_id),
        session_id,
    )
    list_selected = next(item for item in list_trace if item["selected"])
    assert list_selected["lane"] == "backend_app"
    assert list_result["aiSource"] == "whatsapp"
    assert "1. From Ari" in list_result["resultText"]

    read_result, read_trace = dispatcher._policy_route_turn(
        ChatRequest(message="nomor 2", sessionId=session_id),
        session_id,
    )
    read_selected = next(item for item in read_trace if item["selected"])
    assert read_selected["lane"] == "selection_followup"
    assert read_result["aiSource"] == "whatsapp"
    assert "WhatsApp message number 2 from Bima" in read_result["resultText"]
    assert "Pesan dua lengkap" in read_result["resultText"]


def test_html_generation_request_routes_to_vscode_html_creation_when_intent_classifier_returns_general_chat(monkeypatch):
    from app.models.chat import ChatRequest
    from app.routing import dispatcher

    called = {"hit": False}

    def fake_html_creation_turn(message, session_id="default"):
        called["hit"] = True
        return {
            "capability": "Automation",
            "department": "platform",
            "agent": "VS Code Agent",
            "objectives": ["Membuat HTML"],
            "tasks": ["Generate HTML lewat VS Code AI"],
            "actionType": None,
            "resultText": "Sudah saya buat dan simpan file HTML.",
            "memoryProposal": None,
            "aiSource": "vscode",
        }

    monkeypatch.setattr(dispatcher, "classify_intent_openai", lambda message, context=None: {"intent": "general.chat", "confidence": 0.9, "reason": "general chat"})
    monkeypatch.setattr(dispatcher, "_vscode_html_creation_turn", fake_html_creation_turn)

    result, trace = dispatcher._policy_route_turn(
        ChatRequest(message="Bantu saya bikin dashboard HTML untuk manajemen risiko.", sessionId="test-html-route"),
        "test-html-route",
    )

    selected = next(item for item in trace if item["selected"])
    assert selected["lane"] == "intent_classifier"
    assert called["hit"] is True
    assert result["agent"] == "VS Code Agent"
    assert result["aiSource"] == "vscode"
    assert "HTML" in result["resultText"]


def test_form_registration_request_routes_to_vscode_html_creation_with_typo(monkeypatch):
    from uuid import uuid4

    from app.models.chat import ChatRequest
    from app.routing import dispatcher

    called = {"message": None}

    def fake_html_creation_turn(message, session_id="default"):
        called["message"] = message
        return {
            "capability": "Automation",
            "department": "platform",
            "agent": "VS Code Agent",
            "objectives": ["Membuat HTML"],
            "tasks": ["Generate HTML lewat VS Code AI"],
            "actionType": None,
            "resultText": "Sudah saya buat dan simpan file HTML.",
            "memoryProposal": None,
            "aiSource": "vscode",
        }

    session_id = f"test-form-route-{uuid4()}"
    message = "buatkan saya form pendapftaran siswa baru SDN cilangkap jakarta timur"
    monkeypatch.setattr(dispatcher, "classify_intent_openai", lambda message, context=None: {"intent": "general.chat", "confidence": 0.9, "reason": "general chat"})
    monkeypatch.setattr(dispatcher, "_vscode_html_creation_turn", fake_html_creation_turn)

    result, trace = dispatcher._policy_route_turn(ChatRequest(message=message, sessionId=session_id), session_id)

    selected = next(item for item in trace if item["selected"])
    assert selected["lane"] == "intent_classifier"
    assert called["message"] == message
    assert result["agent"] == "VS Code Agent"
    assert result["aiSource"] == "vscode"


def test_gpt_intent_classifier_identity_does_not_fall_back_to_marketplace(monkeypatch):
    from app.memory.conversation_store import update_working_context
    from app.models.chat import ChatRequest
    from app.routing import dispatcher

    session_id = "test-gpt-identity-not-marketplace"
    update_working_context(session_id, {"lastMarketplace": {"query": "sepeda motor listrik Beliin sepatu Adidas"}})
    monkeypatch.setattr(
        dispatcher,
        "classify_intent_openai",
        lambda message, context=None: {"intent": "general.identity", "confidence": 0.95, "reason": "identity question"},
    )

    result, trace = dispatcher._policy_route_turn(
        ChatRequest(message="Nama kamu siapa? Kamu nggak punya nama ya?", sessionId=session_id),
        session_id,
    )

    assert trace[0]["lane"] == "intent_classifier"
    assert trace[0]["selected"] is True
    assert result["aiSource"] == "intent-classifier"
    assert "ManOs" in result["resultText"]
    assert "Tokopedia" not in result["resultText"]


def test_high_confidence_none_does_not_fall_back_to_marketplace(monkeypatch):
    from app.memory.conversation_store import update_working_context
    from app.models.chat import ChatRequest
    from app.routing import dispatcher

    session_id = "test-high-confidence-none-not-marketplace"
    update_working_context(session_id, {"lastMarketplace": {"query": "sepeda motor listrik Beliin sepatu Adidas"}})
    monkeypatch.setattr(
        dispatcher,
        "classify_intent_openai",
        lambda message, context=None: {"intent": "none", "confidence": 0.9, "reason": "general chat"},
    )
    monkeypatch.setattr(
        dispatcher,
        "_vscode_agent_turn",
        lambda message, session_id="default", tone="formal": {
            "capability": "Reasoning",
            "department": "platform",
            "agent": "General Reasoning",
            "objectives": ["Jawab pertanyaan umum"],
            "tasks": ["Pakai general reasoning"],
            "actionType": None,
            "resultText": f"General answer for: {message}",
            "memoryProposal": None,
            "aiSource": "general-reasoning-test",
        },
    )

    result, trace = dispatcher._policy_route_turn(ChatRequest(message="Nama kamu siapa?", sessionId=session_id), session_id)

    assert trace[0]["lane"] == "intent_classifier"
    assert trace[0]["selected"] is True
    assert result["aiSource"] == "general-reasoning-test"
    assert result["agent"] == "General Reasoning"
    assert "Tokopedia" not in result["resultText"]


def test_unmatched_message_falls_back_gracefully():
    """Pesan yang tidak cocok lane manapun harus tetap dapat resultText,
    walau VS Code Bridge & Gemini sama-sama tidak tersedia di lingkungan test
    (bukan malah 500 / exception tak tertangani)."""
    response = post_chat({"message": "ceritakan strategi ekspansi bisnis untuk tahun depan", "sessionId": "test-fallback"})
    assert response.status_code == 200
    data = response.json()
    assert "resultText" in data and data["resultText"]
    # aiSource harus salah satu dari jalur yang valid, bukan None/crash
    assert data.get("aiSource")


def test_prayer_schedule_routes_to_dedicated_tool(monkeypatch):
    """Permintaan jadwal sholat tidak boleh jatuh ke konteks dokumen/attachment
    lama hanya karena memakai kata kerja umum seperti "cek"."""
    from app.routing import dispatcher

    def fake_prayer_turn(message):
        return {
            "capability": "Research",
            "department": "research",
            "agent": "Prayer Schedule Tool",
            "objectives": ["Mengecek jadwal sholat"],
            "tasks": ["Ambil jadwal sholat"],
            "actionType": None,
            "resultText": "Jadwal sholat Jakarta hari ini berdasarkan Aladhan:\n- Subuh: 04:30",
            "memoryProposal": None,
            "aiSource": "aladhan-test",
        }

    monkeypatch.setattr(dispatcher, "_prayer_schedule_turn", fake_prayer_turn)
    response = post_chat({"message": "cek jadwal sholat hari ini", "sessionId": "test-prayer-schedule"})
    assert response.status_code == 200
    data = response.json()
    assert data["agent"] == "Prayer Schedule Tool"
    assert data["aiSource"] == "aladhan-test"
    assert "Final_Report" not in data["resultText"]


def test_world_cup_result_routes_to_dedicated_tool(monkeypatch):
    """Pertanyaan hasil/skor Piala Dunia harus masuk tool hasil pertandingan,
    bukan fallback umum yang mengaku tidak punya akses internet realtime."""
    from app.routing import dispatcher

    def fake_web_info_intent(message):
        return "football-world-cup-result"

    def fake_result_turn(message):
        return {
            "capability": "Research",
            "department": "research",
            "agent": "World Cup Result Tool",
            "objectives": ["Mengecek hasil pertandingan Piala Dunia"],
            "tasks": ["Ambil scoreboard ESPN"],
            "actionType": None,
            "resultText": "Hasil pertandingan Piala Dunia tadi malam berdasarkan ESPN:\n1. Tim A 2 - Tim B 1; pemenang: Tim A",
            "memoryProposal": None,
            "aiSource": "espn-test",
        }

    monkeypatch.setattr(dispatcher, "_web_info_intent", fake_web_info_intent)
    monkeypatch.setattr(dispatcher, "_football_world_cup_result_turn", fake_result_turn)
    response = post_chat({"message": "hasil pertandingan bola piala dunia tadi malam siapa yang menang", "sessionId": "test-world-cup-result"})
    assert response.status_code == 200
    data = response.json()
    assert data["agent"] == "World Cup Result Tool"
    assert data["aiSource"] == "espn-test"
    assert "tidak punya akses internet" not in data["resultText"].lower()


def test_quality_gate_retries_web_when_realtime_answer_is_weak(monkeypatch):
    """Lapisan quality gate tidak boleh membiarkan fallback umum menjawab
    permintaan info realtime dengan "tidak punya akses internet"."""
    from app.models.chat import ChatRequest
    from app.routing import dispatcher

    weak_result = {
        "capability": "Reasoning",
        "department": "platform",
        "agent": "VS Code Agent",
        "objectives": [],
        "tasks": [],
        "actionType": None,
        "resultText": "Maaf, saya tidak punya akses internet real-time. Cek saja di Google atau FlashScore.",
        "memoryProposal": None,
        "aiSource": "vscode",
    }

    def fake_classifier_json_response(system_instruction, payload, *, max_tokens):
        assert "quality gate" in system_instruction
        assert "tidak punya akses internet" in payload["candidate_response"]
        assert max_tokens == 160
        return {"decision": "retry_web", "intent": "football-world-cup-result"}, "gemini"

    def fake_result_turn(message):
        return {
            "capability": "Research",
            "department": "research",
            "agent": "World Cup Result Tool",
            "objectives": [],
            "tasks": [],
            "actionType": None,
            "resultText": "Hasil pertandingan Piala Dunia tadi malam berdasarkan ESPN: Tim A menang 2-1.",
            "memoryProposal": None,
            "aiSource": "espn-test",
        }

    monkeypatch.setattr(dispatcher, "classifier_json_response", fake_classifier_json_response)
    monkeypatch.setattr(dispatcher, "_football_world_cup_result_turn", fake_result_turn)
    monkeypatch.setattr(dispatcher, "_web_lane", lambda payload, session_id: pytest.fail("quality gate should call the selected web tool directly"))

    result, trace = dispatcher._quality_gate_result(
        ChatRequest(message="hasil pertandingan bola piala dunia tadi malam siapa yang menang", sessionId="test-quality-gate"),
        "test-quality-gate",
        weak_result,
        [{"lane": "web", "selected": False}],
    )

    assert result["agent"] == "World Cup Result Tool"
    assert result["aiSource"] == "espn-test"
    assert trace[-1]["lane"] == "quality_gate"
    assert trace[-1]["decision"] == "retry_web"
    assert trace[-1]["intent"] == "football-world-cup-result"


def test_tokopedia_buy_request_recommends_then_asks_for_selection(monkeypatch):
    """Permintaan belanja Tokopedia harus memberi 3 kandidat dulu. Browser
    baru dibuka setelah user memilih nomor dan approval diberikan."""
    from app.turns import marketplace_turns

    monkeypatch.setattr(
        marketplace_turns,
        "_fetch_tokopedia_candidates",
        lambda query: [
            {"name": "Apple iPhone 17 256GB", "url": "https://www.tokopedia.com/toko/iphone-17-1", "rating": 5.0, "price": "Rp17.399.000", "shop": "Toko A", "soldText": "1rb+ terjual"},
            {"name": "Apple iPhone 17 512GB", "url": "https://www.tokopedia.com/toko/iphone-17-2", "rating": 4.9, "price": "Rp19.399.000", "shop": "Toko B", "soldText": "500+ terjual"},
            {"name": "Apple iPhone 17 Pro", "url": "https://www.tokopedia.com/toko/iphone-17-3", "rating": 4.8, "price": "Rp22.399.000", "shop": "Toko C", "soldText": "100+ terjual"},
        ],
    )
    session_id = "test-marketplace-route"
    response = post_chat({"message": "belikan saya iPhone 17 di Tokopedia", "sessionId": session_id})
    assert response.status_code == 200
    data = response.json()
    assert data["agent"] == "Marketplace Agent"
    assert data["actionType"] is None
    assert "1. Apple iPhone 17 256GB" in data["resultText"]
    assert "Which number should I open" in data["resultText"]

    selection = post_chat({"message": "nomor 1", "sessionId": session_id})
    assert selection.status_code == 200
    selected = selection.json()
    assert selected["actionType"] == "open_marketplace"
    assert selected["actionPayload"]["marketplace"] == "tokopedia"
    assert selected["actionPayload"]["url"] == "https://www.tokopedia.com/toko/iphone-17-1"
    assert "approval" in selected["resultText"].lower()


def test_tokopedia_motor_listrik_filters_accessories():
    """Motor listrik harus berarti kendaraan, bukan aksesori/alat listrik."""
    from app.turns.marketplace_turns import _is_relevant_marketplace_candidate, _marketplace_query_from_message

    query = _marketplace_query_from_message("beliin saya motor listrik di tokopedia")
    assert query == "sepeda motor listrik"
    assert _is_relevant_marketplace_candidate(
        query,
        {"name": "Polytron Fox 350 - Battery as Service - Electric Sepeda Motor Listrik", "price": "Rp17.000.000"},
    )
    assert not _is_relevant_marketplace_candidate(
        query,
        {"name": "Cat Semprot Premium Motor Mobil Sepeda Listrik Motor Listrik", "price": "Rp44.370"},
    )
    assert not _is_relevant_marketplace_candidate(
        query,
        {"name": "SELIS - Kabel Baterai Sepeda Motor listrik Universal", "price": "Rp10.500"},
    )


def test_tokopedia_query_uses_latest_shopping_intent_from_noisy_voice_text():
    from app.turns.marketplace_turns import _marketplace_query_from_message

    noisy_text = (
        "sepeda motor listrik Buka nomor satu. Muy bien Cariin orang mau bekerja terakhir. "
        "Ada di dalam kan? Haiin gitu Beliin saya sepatu Adidas. Пожалуйста, спасибо "
        "Ini saya sepatu Adidas"
    )

    assert _marketplace_query_from_message(noisy_text) == "sepatu Adidas"


def test_noisy_voice_calendar_request_overrides_old_marketplace_text(monkeypatch):
    from app.routing import dispatcher

    def fake_calendar_turn(message):
        assert message == "Agenda saya hari ini apa"
        return {
            "capability": "Scheduling",
            "department": "operations",
            "agent": "Calendar Agent",
            "objectives": ["Membaca agenda hari ini"],
            "tasks": ["Ambil Google Calendar"],
            "actionType": None,
            "resultText": "Jadwal Google Calendar Anda untuk hari ini:\n1. Meeting test - 09:00",
            "memoryProposal": None,
            "aiSource": "calendar-test",
        }

    monkeypatch.setattr(dispatcher, "_calendar_task_turn", fake_calendar_turn)
    noisy_text = (
        "sepeda motor listrik Buka nomor satu. Muy bien Cariin orang mau bekerja terakhir. "
        "Ada di dalam kan? Haiin gitu Beliin saya sepatu Adidas. Пожалуйста, спасибо "
        "Ini saya sepatu Adidas Agenda saya hari ini apa"
    )

    response = post_chat({"message": noisy_text, "sessionId": "test-noisy-calendar-overrides-marketplace"})
    assert response.status_code == 200
    data = response.json()
    assert data["agent"] == "Calendar Agent"
    assert data["aiSource"] == "calendar-test"
    assert "Tokopedia" not in data["resultText"]


def test_calendar_read_understands_agenda_saya_hari_ini(monkeypatch):
    from app.turns import calendar_turns

    monkeypatch.setattr(calendar_turns, "calendar_settings_status", lambda: {"credentials_present": True, "token_present": True})
    monkeypatch.setattr(
        calendar_turns,
        "list_events_between",
        lambda start, end, max_results=30: [{"summary": "Meeting test", "start": "2026-07-18T09:00:00+07:00"}],
    )

    result = calendar_turns._calendar_task_turn("Agenda saya hari ini apa")

    assert result["agent"] == "Calendar Agent"
    assert result["aiSource"] == "calendar"
    assert "Jadwal Google Calendar Anda untuk hari ini" in result["resultText"]


def test_calendar_read_dedupes_duplicate_events():
    from app.turns.calendar_turns import _calendar_events_text

    text = _calendar_events_text(
        [
            {"summary": "Agenda Selasa", "start": "2026-07-21T09:00:00+07:00", "location": "TBC"},
            {"summary": "Agenda Selasa", "start": "2026-07-21T09:00:00+07:00", "location": "TBC"},
        ],
        "selasa",
    )

    assert text.count("Agenda Selasa") == 1


def test_long_kbko_agenda_uses_local_batch_parser_before_vscode(monkeypatch):
    from app.turns import calendar_turns

    def fail_agent_chat(prompt):
        pytest.fail("structured KBKO agenda should be parsed locally before VS Code Agent")

    monkeypatch.setattr(calendar_turns, "agent_chat", fail_agent_chat)
    message = """masukan agenda ini Agenda KBKO Week III Juli:

Jumat, 17 Juli 2026:
*1. Sharing Session CX Transformation PT Pelabuhan Indonesia (Persero) oleh SD Chief Marketing Officer Danantara Indonesia*
09:00 - 11:00
CMO Danantara
Phinisi Function Hall, Gedung Pelindo Tower Lt.5
_(dihadiri GH KBKO)_

*2. Rapat WFA KBKO*
16:20 - 17:00
GH KBKO
Zoom Meeting
https://zoom.us/j/96874115125?pwd=45v0E7u1SVtlJjbQQShzLjwbqtL3xO.1
Meeting ID: 968 7411 5125
Passcode: Pelindo

*3. Audiensi dengan Bapak Fajri*
17:00 - selesai
GH KBKO
Plaza Kalibaru
_(didampingi Tim TJSL)_

Senin, 20 Juli 2026:
*1. Rapat Pembahasan Program TJSL Pengelolaan Limbah Kerang*
14:00 - 15:00
GH KBKO
Google Meet
https://meet.google.com/gio-xzrp-jat

*2. Sosialisasi dan Refreshment SDMS untuk Subholding, Anper, dan Anper Non Kluster*
08:00 - 17:00
DH PSTY
Zoom Meeting

Selasa, 21 Juli 2026:
*1. Rapat Pembahasan Program Pengelolaan Sampah Terpadu di Panglipuran*
09:00 - 11:00
GH KBKO
TBC

*2. Sosialisasi dan Refreshment SDMS untuk Subholding, Anper, dan Anper Non Kluster*
08:00 - 17:00
DH PSTY
Zoom Meeting

Rabu, 22 Juli 2026:
*1. Rapat Pembahasan Program Terumbu Karang Sumbawa dan Evaluasi Website Terumbu Karang*
10:00 - 12:00
GH KBKO
TBC

*2. Rapat Koordinasi Tindak Lanjut Program TJSL Branding Jalan Tol bersama Regional 2*
14:00 - 12:00
GH KBKO
TBC"""

    result = calendar_turns._calendar_task_turn(message)
    events = result["actionPayload"]["events"]

    assert result["actionType"] == "create_calendar_event"
    assert len(events) == 9
    assert events[1]["location"] == "Zoom Meeting"
    assert "Meeting ID: 968 7411 5125" in events[1]["description"]
    assert events[2]["location"] == "Plaza Kalibaru"
    assert "didampingi Tim TJSL" in events[2]["description"]
    assert events[8]["start"] == "2026-07-22T14:00:00+07:00"
    assert events[8]["end"] == "2026-07-22T15:00:00+07:00"


def test_marketplace_context_does_not_capture_calendar_followup():
    from app.memory.conversation_store import update_working_context
    from app.turns.marketplace_turns import _is_marketplace_followup_message

    session_id = "test-marketplace-context-calendar-followup"
    update_working_context(session_id, {"lastMarketplace": {"query": "sepatu Adidas"}})

    assert not _is_marketplace_followup_message("Agenda saya hari ini apa", session_id)


def test_marketplace_context_does_not_capture_new_fresh_buy_request():
    from app.memory.conversation_store import update_working_context
    from app.turns.marketplace_turns import _marketplace_followup_query, _marketplace_query_from_message

    session_id = "test-marketplace-context-fresh-buy-request"
    update_working_context(session_id, {"lastMarketplace": {"query": "sepeda motor listrik"}})

    message = "Belikan saya roti"
    assert _marketplace_followup_query(message, session_id) is None
    assert _marketplace_query_from_message(message) == "roti"


def test_marketplace_context_does_not_capture_english_get_me_request():
    from app.memory.conversation_store import update_working_context
    from app.turns.marketplace_turns import _marketplace_followup_query, _marketplace_query_from_message

    session_id = "test-marketplace-context-english-get-me-request"
    update_working_context(session_id, {"lastMarketplace": {"query": "sendal ukuran 42 buatkan dengan cat GP3"}})

    message = "Please get me coca-cola"

    assert _marketplace_followup_query(message, session_id) is None
    assert _marketplace_query_from_message(message) == "coca-cola"


def test_marketplace_context_does_not_capture_english_i_want_to_buy_with_leading_number():
    from app.memory.conversation_store import update_working_context
    from app.turns.marketplace_turns import _marketplace_followup_query, _marketplace_query_from_message

    session_id = "test-marketplace-context-english-i-want-buy-leading-number"
    update_working_context(session_id, {"lastMarketplace": {"query": "mobil Agya Alia"}})

    message = "1 want to buy iphone 16"

    assert _marketplace_followup_query(message, session_id) is None
    assert _marketplace_query_from_message(message) == "iphone 16 garansi resmi"


def test_tokopedia_buy_request_with_partial_candidates_still_allows_selection(monkeypatch):
    from app.turns import marketplace_turns

    monkeypatch.setattr(
        marketplace_turns,
        "_fetch_tokopedia_candidates",
        lambda query: [
            {
                "name": "Apple iPhone 16 256GB",
                "url": "https://www.tokopedia.com/toko/iphone-16-1",
                "rating": 4.9,
                "price": "Rp16.999.000",
                "shop": "Toko A",
                "soldText": "1rb+ terjual",
            },
            {
                "name": "Apple iPhone 16 128GB",
                "url": "https://www.tokopedia.com/toko/iphone-16-2",
                "rating": 4.8,
                "price": "Rp15.999.000",
                "shop": "Toko B",
                "soldText": "500+ terjual",
            },
        ],
    )

    session_id = "test-marketplace-partial-candidates"
    response = post_chat({"message": "I want to buy iphone 16", "sessionId": session_id})
    assert response.status_code == 200
    data = response.json()

    assert data["agent"] == "Marketplace Agent"
    assert data["actionType"] is None
    assert "I found 2 Tokopedia candidates" in data["resultText"]
    assert "1. Apple iPhone 16 256GB" in data["resultText"]

    selection = post_chat({"message": "number 1", "sessionId": session_id})
    assert selection.status_code == 200
    selected = selection.json()
    assert selected["actionType"] == "open_marketplace"
    assert selected["actionPayload"]["url"] == "https://www.tokopedia.com/toko/iphone-16-1"


def test_marketplace_rejection_number_one_keeps_same_candidate_list(monkeypatch):
    from app.memory.conversation_store import update_working_context
    from app.models.chat import ChatRequest
    from app.routing import dispatcher

    session_id = "test-marketplace-reject-number-one"
    update_working_context(
        session_id,
        {
            "lastMarketplace": {
                "query": "sepatu Adidas",
                "candidates": [
                    {"name": "A", "url": "https://www.tokopedia.com/a", "rating": 5.0},
                    {"name": "B", "url": "https://www.tokopedia.com/b", "rating": 4.9},
                    {"name": "C", "url": "https://www.tokopedia.com/c", "rating": 4.8},
                ],
            }
        },
    )

    result, trace = dispatcher._policy_route_turn(
        ChatRequest(message="Bukan nomor satu.", sessionId=session_id),
        session_id,
    )

    assert result["agent"] == "Marketplace Agent"
    assert result["actionType"] is None
    assert "number 2 or 3" in result["resultText"]
    assert "Tokopedia dengan rating tertinggi" not in result["resultText"]
    selected = next(item for item in trace if item["selected"])
    assert selected["lane"] == "backend_app"


def test_marketplace_selection_accepts_word_number_satu():
    from app.memory.conversation_store import update_working_context
    from app.turns.marketplace_turns import _marketplace_selection_turn

    session_id = "test-marketplace-word-number-satu"
    update_working_context(
        session_id,
        {
            "lastMarketplace": {
                "query": "sepatu Adidas",
                "candidates": [
                    {"name": "Sepatu 1", "url": "https://www.tokopedia.com/a", "rating": 5.0},
                    {"name": "Sepatu 2", "url": "https://www.tokopedia.com/b", "rating": 4.9},
                    {"name": "Sepatu 3", "url": "https://www.tokopedia.com/c", "rating": 4.8},
                ],
            }
        },
    )

    result = _marketplace_selection_turn("saya mau beli nomor satu", session_id)

    assert result is not None
    assert result["actionType"] == "open_marketplace"
    assert result["actionPayload"]["url"] == "https://www.tokopedia.com/a"


def test_marketplace_context_does_not_capture_agendanya_followup(monkeypatch):
    from app.memory.conversation_store import update_working_context
    from app.models.chat import ChatRequest
    from app.routing import dispatcher
    from app.turns import calendar_turns

    session_id = "test-marketplace-context-agendanya-followup"
    update_working_context(session_id, {"lastMarketplace": {"query": "sepeda motor listrik Beliin sepatu Adidas"}})
    monkeypatch.setattr(calendar_turns, "calendar_settings_status", lambda: {"credentials_present": True, "token_present": True})
    monkeypatch.setattr(
        calendar_turns,
        "list_events_between",
        lambda start, end, max_results=30: [{"summary": "Agenda Selasa", "start": "2026-07-21T09:00:00+07:00"}],
    )

    result, trace = dispatcher._policy_route_turn(
        ChatRequest(message="Hari Selasa besok agendanya apa ya?", sessionId=session_id),
        session_id,
    )

    assert result["agent"] == "Calendar Agent"
    assert result["aiSource"] == "calendar"
    assert "Jadwal Google Calendar Anda untuk selasa" in result["resultText"]
    assert "Tokopedia" not in result["resultText"]
    selected = next(item for item in trace if item["selected"])
    assert selected["lane"] == "backend_app"


def test_gpt_intent_classifier_routes_calendar_before_regex(monkeypatch):
    from app.memory.conversation_store import update_working_context
    from app.models.chat import ChatRequest
    from app.routing import dispatcher
    from app.turns import calendar_turns

    session_id = "test-gpt-intent-calendar"
    update_working_context(session_id, {"lastMarketplace": {"query": "sepatu Adidas"}})
    monkeypatch.setattr(
        dispatcher,
        "classify_intent_openai",
        lambda message, context=None: {"intent": "calendar.read", "confidence": 0.94, "reason": "agenda question"},
    )
    monkeypatch.setattr(calendar_turns, "calendar_settings_status", lambda: {"credentials_present": True, "token_present": True})
    monkeypatch.setattr(
        calendar_turns,
        "list_events_between",
        lambda start, end, max_results=30: [{"summary": "Agenda Selasa", "start": "2026-07-21T09:00:00+07:00"}],
    )

    result, trace = dispatcher._policy_route_turn(
        ChatRequest(message="Hari Selasa besok agendanya apa ya?", sessionId=session_id),
        session_id,
    )

    assert trace[0]["lane"] == "intent_classifier"
    assert trace[0]["selected"] is True
    assert result["agent"] == "Calendar Agent"
    assert "Tokopedia" not in result["resultText"]


def test_noisy_flyer_transcript_does_not_fall_back_to_marketplace(monkeypatch):
    from app.memory.conversation_store import update_working_context
    from app.models.chat import ChatRequest
    from app.routing import dispatcher

    session_id = "test-noisy-flyer-not-marketplace"
    update_working_context(session_id, {"lastMarketplace": {"query": "Anna"}})

    monkeypatch.setattr(
        dispatcher,
        "_openai_image_generation_turn",
        lambda message, session_id="default": {
            "capability": "Automation",
            "department": "platform",
            "agent": "OpenAI Images Agent",
            "objectives": ["Membuat gambar langsung dari prompt"],
            "tasks": ["Panggil OpenAI Images API"],
            "actionType": None,
            "resultText": "Sudah saya buat gambar langsung di generated/noisy-flyer.jpg.",
            "memoryProposal": None,
            "aiSource": "openai-images",
        },
    )

    noisy_text = "nomor 1 Anna 因为。 É 다음날 아침 Sık sık Buatkan saya flyer untuk mengajak vaga, bom na privat No, no, con el con el Wakkan Теркай"
    result, trace = dispatcher._policy_route_turn(ChatRequest(message=noisy_text, sessionId=session_id), session_id)

    assert result["aiSource"] == "openai-images"
    assert "Tokopedia" not in result["resultText"]
    assert any(item["selected"] and item["lane"] in {"intent_classifier", "backend_app", "vscode"} for item in trace)


def test_chat_function_has_no_duplicate_dead_regex_block():
    """Guard statis: pastikan tidak ada lagi pengecekan regex yang identik
    dengan yang sudah dilakukan oleh _policy_route_turn's lanes, diulang lagi
    di body chat() pada payload.message yang sama tanpa perubahan state.

    Ini bukan test perilaku, tapi penjaga struktural supaya kelas bug yang
    sama (kode mati yang membuat request lambat/dobel LLM call) tidak
    diam-diam masuk lagi ke chat().
    """
    # chat() dipindah ke app/routers/chat.py sebagai bagian modularisasi
    # backend (endpoint tipis, logic domain ada di app/turns/* dan
    # app/routing/dispatcher.py) -- guard ini ikut pindah mengikuti kode.
    chat_router_source = (BACKEND_ROOT / "app" / "routers" / "chat.py").read_text(encoding="utf-8")
    tree = ast.parse(chat_router_source)

    chat_func = None
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == "chat":
            chat_func = node
            break
    assert chat_func is not None, "fungsi chat() tidak ditemukan di app/routers/chat.py"

    chat_body_source = ast.get_source_segment(chat_router_source, chat_func)
    # Regex-regex yang SEHARUSNYA hanya muncul di dalam lane functions
    # (_backend_app_lane / _vscode_lane / _web_lane), bukan lagi di chat().
    lane_only_patterns = [
        "PRESENTATION_CREATION_RE.search(payload.message",
        "EMAIL_STATUS_DIRECT_RE.search(payload.message",
        "EMAIL_UNREPLIED_DIRECT_RE.search(payload.message",
        "EMAIL_LATEST_DIRECT_RE.search(payload.message",
        "FOOTBALL_WORLD_CUP_SCHEDULE_RE.search(payload.message",
        "OPEN_LOCAL_FOLDER_IN_VSCODE_RE.search(payload.message",
        "LOCAL_INSPECT_FOLDER_RE.search(payload.message",
        "LOCAL_CONTENT_READ_RE.search(payload.message",
        "LOCAL_SEARCH_RE.search(payload.message",
    ]
    offenders = [p for p in lane_only_patterns if p in chat_body_source]
    assert not offenders, (
        "Ditemukan pengecekan regex yang seharusnya sudah cukup di lane, "
        f"tapi diulang lagi (dead code) di chat(): {offenders}"
    )

    # chat() semestinya jadi fungsi pendek sekarang (fast path + policy route
    # + satu fallback ke _vscode_agent_turn), bukan ratusan baris lagi.
    line_count = chat_body_source.count("\n") + 1
    assert line_count < 40, f"chat() punya {line_count} baris -- dead code mungkin sudah masuk lagi"


def test_typo_financial_html_request_routes_to_quick_mockup(monkeypatch):
    from app.models.chat import ChatRequest
    from app.routing import dispatcher

    captured = {"called": False, "session_id": None}

    def fake_quick_financial_mockup_turn(session_id="default"):
        captured["called"] = True
        captured["session_id"] = session_id
        return {
            "capability": "Automation",
            "department": "platform",
            "agent": "VS Code Agent",
            "objectives": ["Membuat mockup HTML dashboard kinerja keuangan"],
            "tasks": ["Generate HTML statis", "Simpan file", "Kembalikan link file"],
            "actionType": None,
            "resultText": "I created the financial performance dashboard HTML mockup at generated/dashboard-kinerja-keuangan.html.",
            "memoryProposal": None,
            "aiSource": "vscode",
        }

    monkeypatch.setattr(dispatcher, "_quick_financial_mockup_turn", fake_quick_financial_mockup_turn)

    message = "please great HTM file for financial monitoring performance"
    session_id = "test-typo-financial-html"
    result, trace = dispatcher._policy_route_turn(ChatRequest(message=message, sessionId=session_id), session_id)

    selected = next(item for item in trace if item["selected"])
    assert selected["lane"] in {"intent_classifier", "vscode", "backend_app"}
    assert captured["called"] is True
    assert captured["session_id"] == session_id
    assert "generated/dashboard-kinerja-keuangan.html" in result["resultText"]


def test_quick_financial_mockup_turn_writes_html_file():
    from app.turns.mockup_turns import _quick_financial_mockup_turn

    session_id = "test-financial-mockup-write"
    result = _quick_financial_mockup_turn(session_id)

    assert result["aiSource"] == "vscode"
    assert "generated/dashboard-kinerja-keuangan.html" in result["resultText"]


def test_gemini_fallback_wired_into_vscode_agent_turn():
    """Guard statis: _vscode_agent_turn harus punya jalur fallback ke
    chief_agent_reason (Gemini) saat VSCodeBridgeError, bukan langsung
    menyerah seperti sebelumnya."""
    # _vscode_agent_turn dipindah ke app/turns/vscode_turns.py sebagai bagian
    # modularisasi backend -- guard ini ikut pindah mengikuti kode.
    vscode_turns_source = (BACKEND_ROOT / "app" / "turns" / "vscode_turns.py").read_text(encoding="utf-8")
    tree = ast.parse(vscode_turns_source)

    func = None
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == "_vscode_agent_turn":
            func = node
            break
    assert func is not None

    body_source = ast.get_source_segment(vscode_turns_source, func)
    assert "chief_agent_reason(" in body_source, (
        "_vscode_agent_turn tidak lagi memanggil chief_agent_reason sebagai fallback "
        "-- VS Code Bridge kembali jadi single point of failure untuk chat umum."
    )
