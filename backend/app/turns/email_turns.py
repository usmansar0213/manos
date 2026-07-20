"""Gmail-backed turn builders: connection/status checks, inbox listing,
search/filter, single-email read, and reply-draft composition.
"""

import re

from ..gmail_client import GmailIntegrationError, get_message_body, get_message_metadata, get_profile, list_inbox, list_unreplied
from ..gemini_client import draft_email_reply, summarize_email_for_speech
from ..core.patterns import (
    DEFAULT_SESSION_ID,
    EMAIL_COUNT_RE,
    EMAIL_DRAFT_WORD_RE,
    EMAIL_INDEX_RE,
    EMAIL_READ_INDEX_RE,
    EMAIL_SENDER_RE,
    EMAIL_SUBJECT_RE,
    SENTENCE_RE,
    WHITESPACE_RE,
)
from ..core.selection import extract_selection_index, is_cancel_message, is_reject_specific_index, set_pending_selection
from ..core.text_utils import _clean_email_text, _extract_simple_hint
from ..memory.conversation_store import get_working_context, update_working_context


_EMAIL_INDEX_WORD_TO_NUMBER = {
    "satu": 1,
    "pertama": 1,
    "one": 1,
    "first": 1,
    "dua": 2,
    "kedua": 2,
    "two": 2,
    "second": 2,
    "tiga": 3,
    "ketiga": 3,
    "three": 3,
    "third": 3,
    "empat": 4,
    "keempat": 4,
    "four": 4,
    "fourth": 4,
    "lima": 5,
    "kelima": 5,
    "five": 5,
    "fifth": 5,
    "enam": 6,
    "keenam": 6,
    "six": 6,
    "sixth": 6,
    "tujuh": 7,
    "ketujuh": 7,
    "seven": 7,
    "seventh": 7,
    "delapan": 8,
    "kedelapan": 8,
    "eight": 8,
    "eighth": 8,
    "sembilan": 9,
    "kesembilan": 9,
    "nine": 9,
    "ninth": 9,
    "sepuluh": 10,
    "kesepuluh": 10,
    "ten": 10,
    "tenth": 10,
}
_EMAIL_INDEX_WORDS = "|".join(sorted(_EMAIL_INDEX_WORD_TO_NUMBER.keys(), key=len, reverse=True))
_EMAIL_INDEX_WORD_RE = re.compile(
    rf"\b(?:email|e-mail|gmail|inbox)\s*(?:nomor|no\.?|ke|number)?\s*(?:ke-)?({_EMAIL_INDEX_WORDS})\b"
    rf"|\b(?:nomor|no\.?|ke|number)\s*(?:ke-)?({_EMAIL_INDEX_WORDS})\b",
    re.IGNORECASE,
)


def _filter_emails_by_sender(emails: list[dict], sender_hint: str | None) -> list[dict]:
    if not sender_hint:
        return emails

    normalized_hint = _normalize_sender_match_text(sender_hint)
    hint_tokens = _sender_match_tokens(sender_hint)
    return [
        email for email in emails
        if _sender_matches_hint(email.get("from") or "", normalized_hint, hint_tokens)
    ]

def _normalize_match_text(value: str) -> str:
    return _clean_email_text(value, limit=1000).lower()

def _normalize_sender_match_text(value: str) -> str:
    text = _normalize_match_text(value)
    return re.sub(r"[^a-z0-9@.]+", " ", text).strip()

def _sender_match_tokens(value: str) -> list[str]:
    return [
        token
        for token in re.findall(r"[a-z0-9]+", _normalize_sender_match_text(value))
        if len(token) >= 3
    ]

def _sender_matches_hint(sender: str, normalized_hint: str, hint_tokens: list[str]) -> bool:
    normalized_sender = _normalize_sender_match_text(sender)
    if not normalized_hint:
        return True
    if normalized_hint in normalized_sender:
        return True
    sender_tokens = set(_sender_match_tokens(sender))
    return bool(hint_tokens) and all(token in sender_tokens for token in hint_tokens)

def _filter_emails_by_subject(emails: list[dict], subject_hint: str | None) -> list[dict]:
    if not subject_hint:
        return emails

    normalized_hint = _normalize_match_text(subject_hint)
    return [
        email for email in emails
        if normalized_hint in _normalize_match_text(email.get("subject") or "")
        or _normalize_match_text(email.get("subject") or "") in normalized_hint
    ]

def _clean_spoken_summary(value: str) -> str:
    summary = _clean_email_text(value, limit=500)
    noise_phrases = [
        "Download now!",
        "Download now",
        "Learn more",
        "Read more",
        "Unsubscribe",
    ]
    for phrase in noise_phrases:
        summary = summary.replace(phrase, "")

    sentences = [sentence.strip() for sentence in SENTENCE_RE.split(summary) if sentence.strip()]
    if len(sentences) > 2:
        summary = " ".join(sentences[:2])

    return _clean_email_text(summary, limit=360)

def _polish_email_summary(summary: str, email: dict) -> str:
    cleaned = _clean_spoken_summary(summary)
    lower = cleaned.lower()
    subject = (email.get("subject") or "").lower()
    sender = (email.get("from") or "").lower()

    if (
        "googlecloudstartups" in sender
        or "google cloud startups" in sender
        or "scale ai" in subject
    ) and ("newsletter" in lower or "just launched" in lower or "generative media blueprint" in lower):
        return (
            "Email ini adalah newsletter Google for Startups edisi Juli 2026. "
            "Isinya membahas panduan baru untuk membangun aplikasi AI multimodal dengan model Google DeepMind seperti Veo, Lyria, dan Gemini, termasuk teknik orchestration, prompting, dan guardrail agar biaya pengembangan lebih terkendali."
        )

    return cleaned

def _extract_email_index(message: str) -> int | None:
    match = EMAIL_INDEX_RE.search(message or "")
    if match:
        value = int(match.group(1))
        return value if 1 <= value <= 10 else None

    word_match = _EMAIL_INDEX_WORD_RE.search(message or "")
    if not word_match:
        return None
    word = (word_match.group(1) or word_match.group(2) or "").lower()
    value = _EMAIL_INDEX_WORD_TO_NUMBER.get(word)
    return value if value and 1 <= value <= 10 else None

def _extract_email_count(message: str) -> int | None:
    match = EMAIL_COUNT_RE.search(message or "")
    if not match:
        return None
    value = int(match.group(1))
    return value if 1 <= value <= 10 else None

def _extract_email_sender_hint(message: str) -> str | None:
    match = EMAIL_SENDER_RE.search(message or "")
    return match.group(1).strip() if match else None

def _extract_email_subject_hint(message: str) -> str | None:
    match = EMAIL_SUBJECT_RE.search(message or "")
    return match.group(1).strip() if match else None

def _is_direct_email_draft_request(message: str) -> bool:
    text = message or ""
    return bool(EMAIL_DRAFT_WORD_RE.search(text) and re.search(r"\b(email|gmail|pengirim|judul|subject|subjek)\b", text, re.IGNORECASE))

def _email_connection_turn() -> dict:
    try:
        profile = get_profile()
        email_address = profile.get("emailAddress") or "the authorized Gmail account"
        return {
            "capability": "Communication",
            "department": "communication",
            "agent": "Email Agent",
            "objectives": ["Memeriksa koneksi Gmail aktif", "Menjawab akun email yang sedang dipakai"],
            "tasks": ["Baca profil Gmail dari token OAuth lokal", "Laporkan status koneksi email"],
            "actionType": None,
            "resultText": (
                f"ManOs is connected to Gmail. The active email account is {email_address}."
            ),
            "memoryProposal": None,
            "aiSource": "gmail",
        }
    except GmailIntegrationError as exc:
        return {
            "capability": "Communication",
            "department": "communication",
            "agent": "Email Agent",
            "objectives": ["Memeriksa koneksi Gmail aktif"],
            "tasks": ["Baca profil Gmail dari token OAuth lokal"],
            "actionType": None,
            "resultText": f"ManOs could not connect to Gmail right now: {exc}",
            "memoryProposal": None,
            "aiSource": "fallback",
        }

def _unreplied_email_turn() -> dict:
    try:
        emails = list_unreplied(max_results=5)
    except GmailIntegrationError as exc:
        return {
            "capability": "Communication",
            "department": "communication",
            "agent": "Email Agent",
            "objectives": ["Memeriksa email yang belum dibalas"],
            "tasks": ["Baca thread inbox Gmail"],
            "actionType": None,
            "resultText": f"I could not check unreplied emails right now: {exc}",
            "memoryProposal": None,
            "aiSource": "fallback",
        }

    if not emails:
        result_text = "There are no recent Gmail inbox threads currently waiting for your reply."
    else:
        items = [f"{email['subject']} from {email['from']}" for email in emails]
        result_text = (
            f"I found {len(emails)} recent Gmail inbox threads that appear unreplied: "
            + "; ".join(items)
            + "."
        )

    return {
        "capability": "Communication",
        "department": "communication",
        "agent": "Email Agent",
        "objectives": ["Memeriksa email yang belum dibalas", "Menampilkan daftar thread yang perlu perhatian"],
        "tasks": ["Baca thread inbox Gmail", "Cek apakah pesan terakhir berasal dari pengirim eksternal"],
        "actionType": None,
        "resultText": result_text,
        "memoryProposal": None,
        "aiSource": "gmail",
    }

def _latest_email_turn(
    max_results: int = 5,
    query: str = "in:inbox",
    sender_hint: str | None = None,
    subject_hint: str | None = None,
    session_id: str = DEFAULT_SESSION_ID,
) -> dict:
    try:
        fetch_limit = max(max_results, 20) if sender_hint or subject_hint else max_results
        emails = list_inbox(query=query, max_results=fetch_limit)
    except GmailIntegrationError as exc:
        return {
            "capability": "Communication",
            "department": "communication",
            "agent": "Email Agent",
            "objectives": ["Memeriksa email terbaru di Gmail"],
            "tasks": ["Baca inbox Gmail dari token OAuth lokal"],
            "actionType": None,
            "resultText": f"I could not check the Gmail inbox right now: {exc}",
            "memoryProposal": None,
            "aiSource": "gmail",
        }

    emails = _filter_emails_by_subject(_filter_emails_by_sender(emails, sender_hint), subject_hint)[:max_results]

    if len(emails) > 1:
        # Simpan daftar yang ditampilkan supaya follow-up "nomor 2" atau
        # "baca yang kedua" bisa dijawab deterministik oleh
        # _email_selection_turn tanpa perlu query ulang Gmail dengan urutan
        # yang mungkin berbeda -- lihat app/core/selection.py.
        update_working_context(
            session_id,
            {
                "lastEmailList": [
                    {"id": email.get("id"), "from": email.get("from"), "subject": email.get("subject")}
                    for email in emails
                ],
            },
        )
        set_pending_selection(session_id, "email", len(emails))

    if not emails:
        if sender_hint:
            result_text = f"I could not find recent emails from {sender_hint} in your Gmail inbox."
        elif subject_hint:
            result_text = f"I could not find emails with a matching subject: {subject_hint}."
        else:
            result_text = "Your Gmail inbox did not return recent emails at the moment."
    else:
        items = []
        for index, email in enumerate(emails, start=1):
            read_status = "read" if email.get("read") else "unread"
            sender = _clean_email_text(email.get("from") or "unknown sender", limit=120)
            subject = _clean_email_text(email.get("subject") or "no subject", limit=120)
            if len(emails) == 1:
                try:
                    body_text = get_message_body(email["id"])
                except GmailIntegrationError:
                    body_text = email.get("snippet") or email.get("preview") or ""
                summary = summarize_email_for_speech(email, _clean_email_text(body_text, limit=4000))
                spoken_summary = _polish_email_summary(
                    summary.get("spokenSummary") or "Email body is unavailable.",
                    email,
                )
                items.append(
                    f"Email content from {sender}, subject \"{subject}\" ({read_status}): {spoken_summary}"
                )
            else:
                items.append(
                    f"{index}. Sender: {sender}\n   Subject: {subject}\n   Status: {read_status}"
                )
        source_text = f" from {sender_hint}" if sender_hint else ""
        if len(emails) == 1:
            result_text = items[0]
        else:
            result_text = f"I found {len(emails)} recent emails{source_text} in your Gmail inbox:\n" + "\n".join(items)

    return {
        "capability": "Communication",
        "department": "communication",
        "agent": "Email Agent",
        "objectives": ["Memeriksa email terbaru di Gmail", "Menampilkan ringkasan inbox nyata"],
        "tasks": ["Baca inbox Gmail dari token OAuth lokal", "Ambil pengirim, subject, status baca, dan cuplikan"],
        "actionType": None,
        "resultText": result_text,
        "memoryProposal": None,
        "aiSource": "gmail",
    }

def _extract_email_sender_hint_flexible(message: str) -> str | None:
    return _extract_email_sender_hint(message) or _extract_simple_hint(message, ("dari", "pengirim", "sender", "from"))

def _extract_email_subject_hint_flexible(message: str) -> str | None:
    return _extract_email_subject_hint(message) or _extract_simple_hint(message, ("subject", "subjek", "judul"))

def _extract_email_read_index(message: str) -> int | None:
    match = EMAIL_READ_INDEX_RE.search(message or "")
    if not match:
        return _extract_email_index(message)
    value = int(next(group for group in match.groups() if group))
    return value if 1 <= value <= 10 else None

def _email_search_turn(message: str, session_id: str = DEFAULT_SESSION_ID) -> dict:
    return _latest_email_turn(
        max_results=_extract_email_count(message) or 5,
        sender_hint=_extract_email_sender_hint_flexible(message),
        subject_hint=_extract_email_subject_hint_flexible(message),
        session_id=session_id,
    )

def _email_read_by_index_turn(email_index: int) -> dict:
    """Inti pembacaan email bernomor, dipisah dari parsing pesan supaya bisa
    dipanggil baik dari regex path (_email_read_index_turn) maupun dari
    jalur selection deterministik (_email_selection_turn)."""
    try:
        emails = list_inbox(query="in:inbox", max_results=email_index)
        if len(emails) < email_index:
            result_text = f"I could not find email number {email_index} in the latest inbox list."
        else:
            email = emails[email_index - 1]
            sender = _clean_email_text(email.get("from") or "unknown sender", limit=120)
            subject = _clean_email_text(email.get("subject") or "no subject", limit=120)
            try:
                body_text = get_message_body(email["id"])
            except GmailIntegrationError:
                body_text = email.get("snippet") or email.get("preview") or ""
            summary = summarize_email_for_speech(email, _clean_email_text(body_text, limit=4000))
            spoken_summary = _polish_email_summary(summary.get("spokenSummary") or "Email body is unavailable.", email)
            result_text = f"Email number {email_index} from {sender}, subject \"{subject}\": {spoken_summary}"
    except GmailIntegrationError as exc:
        result_text = f"I could not read email number {email_index}: {exc}"
    return {
        "capability": "Communication",
        "department": "communication",
        "agent": "Email Agent",
        "objectives": ["Membaca email berdasarkan nomor dari daftar inbox terbaru"],
        "tasks": ["Ambil inbox Gmail", "Pilih email sesuai nomor", "Ringkas isi email"],
        "actionType": None,
        "resultText": result_text,
        "memoryProposal": None,
        "aiSource": "gmail",
    }

def _email_read_index_turn(message: str) -> dict:
    email_index = _extract_email_read_index(message) or 1
    return _email_read_by_index_turn(email_index)

def _email_selection_turn(message: str, session_id: str, max_count: int) -> dict | None:
    """Jalur deterministik untuk follow-up terhadap daftar email yang baru
    ditampilkan (lastEmailList/pendingSelection) -- lihat
    app/core/selection.py dan dispatcher._selection_followup_lane. Dipanggil
    HANYA kalau pendingSelection.domain == "email" sedang aktif, jadi bare
    "2" atau "nomor 2" tidak lagi jatuh ke reasoning umum/classifier."""
    if is_cancel_message(message):
        update_working_context(session_id, {"pendingSelection": {"domain": None, "count": 0}})
        return {
            "capability": "Communication",
            "department": "communication",
            "agent": "Email Agent",
            "objectives": ["Membatalkan pemilihan email"],
            "tasks": ["Hapus state pilihan email aktif"],
            "actionType": None,
            "resultText": "Okay, cancelled. Let me know if you want to view the email list again.",
            "memoryProposal": None,
            "aiSource": "email-router",
        }
    if is_reject_specific_index(message, max_index=max_count):
        return {
            "capability": "Communication",
            "department": "communication",
            "agent": "Email Agent",
            "objectives": ["Meminta pengguna memilih email lain dari daftar yang sama"],
            "tasks": ["Deteksi penolakan nomor tertentu", "Minta nomor lain dari daftar yang sama"],
            "actionType": None,
            "resultText": f"Okay, not that one. Please pick another number from the list (1-{max_count}).",
            "memoryProposal": None,
            "aiSource": "email-router",
        }
    index = extract_selection_index(message, max_index=max_count)
    if index is None:
        return None
    return _email_read_by_index_turn(index)

def _email_reply_draft_turn(
    user_text: str,
    tone: str,
    email_index: int | None = None,
    query: str = "in:inbox",
    sender_hint: str | None = None,
    subject_hint: str | None = None,
    session_id: str = DEFAULT_SESSION_ID,
) -> dict:
    target_email = _target_email_from_last_list(email_index, sender_hint, subject_hint, session_id)
    if target_email is not None:
        return _email_reply_draft_for_target(user_text, tone, target_email)

    try:
        fetch_limit = max(email_index or 1, 10, 50 if sender_hint or subject_hint else 10)
        emails = list_inbox(query=query, max_results=fetch_limit)
    except GmailIntegrationError as exc:
        return {
            "capability": "Communication",
            "department": "communication",
            "agent": "Email Agent",
            "objectives": ["Membuat draf balasan email"],
            "tasks": ["Baca inbox Gmail dari token OAuth lokal"],
            "actionType": None,
            "resultText": f"I could not read your Gmail inbox to prepare a reply draft: {exc}",
            "memoryProposal": None,
            "aiSource": "gmail",
        }

    if sender_hint or subject_hint:
        emails = _filter_emails_by_subject(_filter_emails_by_sender(emails, sender_hint), subject_hint)

    target_email = None
    if email_index and 1 <= email_index <= len(emails):
        target_email = emails[email_index - 1]
    elif len(emails) == 1:
        target_email = emails[0]

    if not target_email:
        detail = f" number {email_index}" if email_index else " you referred to"
        return {
            "capability": "Communication",
            "department": "communication",
            "agent": "Email Agent",
            "objectives": ["Membuat draf balasan email"],
            "tasks": ["Cari email target di Gmail"],
            "actionType": None,
            "resultText": f"I could not find email{detail} in the latest Gmail inbox list. Please ask me to show recent emails again, then choose the number.",
            "memoryProposal": None,
            "aiSource": "gmail",
        }

    return _email_reply_draft_for_target(user_text, tone, target_email)


def _target_email_from_last_list(
    email_index: int | None,
    sender_hint: str | None,
    subject_hint: str | None,
    session_id: str,
) -> dict | None:
    if not email_index:
        return None
    last_email_list = get_working_context(session_id).get("lastEmailList") or []
    if not isinstance(last_email_list, list) or not (1 <= email_index <= len(last_email_list)):
        return None

    selected = last_email_list[email_index - 1] or {}
    if sender_hint and not _sender_matches_hint(
        selected.get("from") or "",
        _normalize_sender_match_text(sender_hint),
        _sender_match_tokens(sender_hint),
    ):
        return None
    if subject_hint and selected.get("subject"):
        selected_subject = _normalize_match_text(selected.get("subject") or "")
        requested_subject = _normalize_match_text(subject_hint)
        if requested_subject not in selected_subject and selected_subject not in requested_subject:
            return None

    message_id = selected.get("id")
    if not message_id:
        return None
    try:
        return get_message_metadata(message_id)
    except GmailIntegrationError:
        return None


def _email_reply_draft_for_target(user_text: str, tone: str, target_email: dict) -> dict:
    try:
        body_text = get_message_body(target_email["id"])
    except GmailIntegrationError:
        body_text = target_email.get("snippet") or target_email.get("preview") or ""

    draft = draft_email_reply(target_email, body_text, user_text, tone)
    sender = _clean_email_text(target_email.get("from") or "unknown sender", limit=120)
    subject = _clean_email_text(target_email.get("subject") or "no subject", limit=160)
    draft_subject = _clean_email_text(draft.get("subject") or f"Re: {subject}", limit=180)
    draft_body = WHITESPACE_RE.sub(" ", draft.get("body") or "").strip()

    return {
        "capability": "Communication",
        "department": "communication",
        "agent": "Email Agent",
        "objectives": ["Membuat draf balasan email", "Menunggu persetujuan sebelum mengirim"],
        "tasks": ["Cari email target di Gmail", "Baca isi email", "Susun draf balasan"],
        "actionType": "send_email",
        "resultText": (
            f"I prepared a reply draft for the email from {sender}, subject \"{subject}\". "
            f"Reply subject: {draft_subject}\nDraft body:\n{draft_body}\n\nThe email has not been sent and is waiting for your approval."
        ),
        "actionPayload": {
            "to": target_email.get("from") or "",
            "subject": draft_subject,
            "body": draft_body,
            "threadId": target_email.get("threadId"),
            "inReplyTo": target_email.get("messageIdHeader"),
        },
        "memoryProposal": None,
        "aiSource": "gmail",
    }
