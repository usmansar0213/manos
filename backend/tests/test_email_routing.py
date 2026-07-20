"""
Regression test untuk bug: "email apa yang dipakai saat ini" (pertanyaan
akun/status Gmail yang sedang tersambung) salah ditangkap oleh
EMAIL_LATEST_DIRECT_RE (jalur "tampilkan email terbaru") karena kata "apa"
di regex itu terlalu umum, lalu EMAIL_STATUS_DIRECT_RE belum mengenali kata
"dipakai/digunakan/pakai" sebagai sinonim dari "akun/status/tersambung".

Ditulis setelah ditemukan lewat pemakaian nyata: user tanya "email apa yang
dipakai saat ini" tapi ManOs malah membacakan 5 email terbaru di inbox,
bukan menjawab akun Gmail mana yang sedang tersambung.
"""

import sys
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_ROOT))

import pytest  # noqa: E402

from app.core.patterns import EMAIL_LATEST_DIRECT_RE, EMAIL_STATUS_DIRECT_RE  # noqa: E402
from app.routing.dispatcher import _backend_app_lane  # noqa: E402
from app.models.chat import ChatRequest  # noqa: E402
from app.turns.email_turns import (  # noqa: E402
    _email_reply_draft_turn,
    _extract_email_index,
    _extract_email_sender_hint_flexible,
    _filter_emails_by_sender,
)
from app.memory.conversation_store import update_working_context  # noqa: E402


@pytest.mark.parametrize(
    "message",
    [
        "email apa yang dipakai saat ini",
        "akun email apa yang dipakai",
        "email apa yang digunakan sekarang",
    ],
)
def test_which_account_question_matches_status_not_latest(message):
    """Pertanyaan tentang akun yang sedang dipakai harus dikenali sebagai
    EMAIL_STATUS_DIRECT_RE, dan karena lane backend_app mengecek status
    duluan, EMAIL_LATEST_DIRECT_RE tidak boleh yang menang."""
    assert EMAIL_STATUS_DIRECT_RE.search(message), (
        f"{message!r} seharusnya cocok dengan EMAIL_STATUS_DIRECT_RE (pertanyaan akun/status), "
        "bukan jatuh ke EMAIL_LATEST_DIRECT_RE (daftar email terbaru)."
    )


@pytest.mark.parametrize(
    "message",
    [
        "cek email terbaru",
        "ada email apa aja hari ini",
        "tampilkan email masuk",
    ],
)
def test_inbox_list_questions_still_go_to_latest(message):
    """Guard supaya perbaikan EMAIL_STATUS_DIRECT_RE tidak menelan balik
    pertanyaan yang memang seharusnya menampilkan daftar email terbaru."""
    assert not EMAIL_STATUS_DIRECT_RE.search(message), (
        f"{message!r} salah tertangkap sebagai pertanyaan status akun -- "
        "seharusnya tetap jatuh ke EMAIL_LATEST_DIRECT_RE."
    )
    assert EMAIL_LATEST_DIRECT_RE.search(message)


def test_backend_app_lane_routes_which_account_question_to_connection_turn(monkeypatch):
    """Test perilaku end-to-end lewat lane yang sesungguhnya dipakai
    /api/chat: pesan 'email apa yang dipakai saat ini' harus menghasilkan
    turn dari _email_connection_turn (aiSource gmail/fallback dengan teks
    soal koneksi akun), bukan _latest_email_turn (daftar 5 email)."""
    def fake_email_connection_turn():
        return {
            "capability": "Communication",
            "department": "communication",
            "agent": "Email Agent",
            "objectives": ["Memeriksa koneksi Gmail aktif", "Menjawab akun email yang sedang dipakai"],
            "tasks": ["Baca profil Gmail dari token OAuth lokal", "Laporkan status koneksi email"],
            "actionType": None,
            "resultText": "Ya, ManOs sudah tersambung ke Gmail.",
            "memoryProposal": None,
            "aiSource": "gmail",
        }

    monkeypatch.setattr("app.routing.dispatcher._email_connection_turn", fake_email_connection_turn)

    payload = ChatRequest(message="email apa yang dipakai saat ini", sessionId="test-email-status", tone="formal")
    result = _backend_app_lane(payload, "test-email-status")
    assert result is not None
    assert result["agent"] == "Email Agent"
    # _email_connection_turn() punya objectives spesifik soal "koneksi Gmail
    # aktif" -- _latest_email_turn() punya objectives soal "email terbaru".
    assert any("koneksi" in obj.lower() for obj in result["objectives"]), (
        f"Lane backend_app tidak lagi merutekan ke _email_connection_turn, objectives={result['objectives']}"
    )


def test_extract_email_index_supports_english_number_words():
    assert _extract_email_index("please reply email number one") == 1
    assert _extract_email_index("reply to email number ten") == 10


def test_sender_hint_ignores_trailing_email_number_phrase():
    message = "please reply email from Nabila Athaya email number one"
    assert _extract_email_sender_hint_flexible(message) == "Nabila Athaya"


def test_filter_email_sender_matches_name_tokens_in_any_order():
    emails = [
        {"from": "Athaya, Nabila <nabila@example.com>", "subject": "A"},
        {"from": "Someone Else <else@example.com>", "subject": "B"},
    ]

    matches = _filter_emails_by_sender(emails, "Nabila Athaya")

    assert matches == [emails[0]]


def test_reply_draft_uses_last_email_list_for_numbered_reference(monkeypatch):
    session_id = "test-email-reply-last-list"
    update_working_context(
        session_id,
        {
            "lastEmailList": [
                {"id": "msg-1", "from": "Nabila Athaya <nabila@example.com>", "subject": "Meeting"}
            ]
        },
    )

    def fake_get_message_metadata(message_id):
        assert message_id == "msg-1"
        return {
            "id": "msg-1",
            "threadId": "thread-1",
            "from": "Nabila Athaya <nabila@example.com>",
            "subject": "Meeting",
            "messageIdHeader": "<msg-1@example.com>",
        }

    def fail_list_inbox(*args, **kwargs):
        raise AssertionError("reply draft should use lastEmailList before querying inbox")

    monkeypatch.setattr("app.turns.email_turns.get_message_metadata", fake_get_message_metadata)
    monkeypatch.setattr("app.turns.email_turns.get_message_body", lambda message_id: "Please confirm the meeting.")
    monkeypatch.setattr("app.turns.email_turns.list_inbox", fail_list_inbox)
    monkeypatch.setattr(
        "app.turns.email_turns.draft_email_reply",
        lambda email, body, user_text, tone: {"subject": "Re: Meeting", "body": "Confirmed."},
    )

    result = _email_reply_draft_turn(
        "please reply email from Nabila Athaya email number one",
        "formal",
        email_index=1,
        sender_hint="Nabila Athaya",
        session_id=session_id,
    )

    assert result["actionType"] == "send_email"
    assert result["actionPayload"]["threadId"] == "thread-1"
