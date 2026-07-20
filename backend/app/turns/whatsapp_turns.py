"""WhatsApp Cloud API status + latest-messages turn builders."""

import re

from ..whatsapp_client import list_messages, whatsapp_settings_status, check_api_connection
from ..core.patterns import DEFAULT_SESSION_ID, WHATSAPP_COUNT_RE, WHATSAPP_READ_INDEX_RE, WHITESPACE_RE
from ..core.selection import (
    extract_selection_index,
    is_cancel_message,
    is_reject_specific_index,
    set_pending_selection,
)
from ..memory.conversation_store import update_working_context

COUNT_WORDS = {
    "satu": 1,
    "dua": 2,
    "tiga": 3,
    "empat": 4,
    "lima": 5,
    "enam": 6,
    "tujuh": 7,
    "delapan": 8,
    "sembilan": 9,
    "sepuluh": 10,
}


def _extract_whatsapp_count(message: str) -> int | None:
    match = WHATSAPP_COUNT_RE.search(message or "")
    if not match:
        return None
    if match.group(1):
        value = int(match.group(1))
        return value if 1 <= value <= 10 else None
    text = match.group(0).lower()
    for word, value in COUNT_WORDS.items():
        if re.search(rf"\b(?:ke)?{word}\b", text):
            return value
    return None


def _extract_whatsapp_read_index(message: str) -> int | None:
    match = WHATSAPP_READ_INDEX_RE.search(message or "")
    if not match:
        return None
    value = int(next(group for group in match.groups() if group))
    return value if 1 <= value <= 10 else None


def _message_sender(message: dict) -> str:
    return message.get("profileName") or message.get("from") or "unknown sender"


def _message_text(message: dict, limit: int | None = None) -> str:
    text = WHITESPACE_RE.sub(" ", message.get("text") or "[non-text message]").strip()
    if limit and len(text) > limit:
        text = text[:limit].rsplit(" ", 1)[0] + "..."
    return text


def _whatsapp_status_turn() -> dict:
    status = whatsapp_settings_status()
    configured_text = "is configured" if status["configured"] else "is not fully configured"
    message_count = status["local_messages_count"]
    result_text = (
        f"WhatsApp Business Cloud API {configured_text}. "
        f"The local inbox currently stores {message_count} messages received via webhook."
    )
    if not status["configured"]:
        result_text += " Fill WHATSAPP_ACCESS_TOKEN and WHATSAPP_PHONE_NUMBER_ID in backend/.env, then restart the backend."

    return {
        "capability": "Communication",
        "department": "communication",
        "agent": "WhatsApp Agent",
        "objectives": ["Memeriksa konfigurasi WhatsApp Business Cloud API"],
        "tasks": ["Cek env WhatsApp", "Cek jumlah pesan webhook lokal"],
        "actionType": None,
        "resultText": result_text,
        "memoryProposal": None,
        "aiSource": "whatsapp",
    }

def _latest_whatsapp_turn(max_results: int = 5, session_id: str = DEFAULT_SESSION_ID) -> dict:
    messages = list_messages(limit=max_results)
    if len(messages) > 1:
        update_working_context(
            session_id,
            {
                "lastWhatsAppList": [
                    {
                        "id": message.get("id"),
                        "from": message.get("from"),
                        "profileName": message.get("profileName"),
                        "timestamp": message.get("timestamp"),
                    }
                    for message in messages
                ],
            },
        )
        set_pending_selection(session_id, "whatsapp", len(messages))

    if not messages:
        conn = check_api_connection()
        from ..config import settings as _settings
        webhook_url = f"{_settings.backend_url}/api/whatsapp/webhook"

        if not conn["ok"]:
            if conn.get("token_expired"):
                expiry_time = conn.get("token_expiry_time")
                expiry_suffix = f" Token terakhir kedaluwarsa pada {expiry_time}." if expiry_time else ""
                result_text = (
                    f"The WhatsApp inbox is empty and access to the Meta API is denied because the token expired.\n"
                    f"Error: {conn['error']}\n"
                    f"Fix: create a new token in Meta Developer, update WHATSAPP_ACCESS_TOKEN in backend/.env, then restart the backend.{expiry_suffix}"
                )
            else:
                result_text = (
                    f"The WhatsApp inbox is empty and the connection to the Meta API failed.\n"
                    f"Error: {conn['error']}\n"
                    f"Make sure WHATSAPP_ACCESS_TOKEN in backend/.env is valid and not expired."
                )
        else:
            phone = conn.get("display_phone_number") or "unknown"
            name = conn.get("verified_name") or ""
            name_text = f" ({name})" if name else ""
            result_text = (
                f"WhatsApp token is valid - registered number: {phone}{name_text}. "
                f"However, the local inbox is still empty because the Meta webhook has not received any messages yet.\n\n"
                f"Main cause: the ManOs backend is running on localhost, so Meta cannot "
                f"send webhooks to a local URL.\n\n"
                f"How to fix it:\n"
                f"1. Expose the backend to the internet with ngrok or Cloudflare Tunnel:\n"
                f"   ngrok http 8001\n"
                f"2. Register the public URL as a webhook in Meta for Developers:\n"
                f"   Callback URL: https://<url-publik-anda>/api/whatsapp/webhook\n"
                f"   Verify Token: {_settings.whatsapp_verify_token}\n"
                f"   Subscribe events: messages\n"
                f"3. After the webhook is registered, new incoming messages will be stored automatically."
            )
    elif len(messages) == 1:
        message = messages[0]
        sender = _message_sender(message)
        text = _message_text(message)
        result_text = f"Latest WhatsApp message from {sender}: {text}"
    else:
        items = []
        for index, message in enumerate(messages, start=1):
            sender = _message_sender(message)
            text = _message_text(message, limit=120)
            items.append(f"{index}. From {sender}: {text}")
        result_text = f"I found {len(messages)} recent WhatsApp messages: " + " ".join(items)

    return {
        "capability": "Communication",
        "department": "communication",
        "agent": "WhatsApp Agent",
        "objectives": ["Membaca pesan WhatsApp terbaru dari webhook lokal"],
        "tasks": ["Baca inbox WhatsApp lokal", "Ringkas pesan terbaru"],
        "actionType": None,
        "resultText": result_text,
        "memoryProposal": None,
        "aiSource": "whatsapp",
    }


def _whatsapp_read_by_index_turn(whatsapp_index: int) -> dict:
    messages = list_messages(limit=whatsapp_index)
    if len(messages) < whatsapp_index:
        result_text = f"I could not find WhatsApp message number {whatsapp_index} in the latest local inbox list."
    else:
        message = messages[whatsapp_index - 1]
        sender = _message_sender(message)
        text = _message_text(message)
        timestamp = message.get("timestamp")
        time_text = f" Timestamp: {timestamp}." if timestamp else ""
        result_text = f"WhatsApp message number {whatsapp_index} from {sender}: {text}{time_text}"

    return {
        "capability": "Communication",
        "department": "communication",
        "agent": "WhatsApp Agent",
        "objectives": ["Membaca pesan WhatsApp berdasarkan nomor dari daftar terbaru"],
        "tasks": ["Ambil inbox WhatsApp lokal", "Pilih pesan sesuai nomor", "Tampilkan isi pesan"],
        "actionType": None,
        "resultText": result_text,
        "memoryProposal": None,
        "aiSource": "whatsapp",
    }


def _whatsapp_read_index_turn(message: str) -> dict:
    whatsapp_index = _extract_whatsapp_read_index(message) or 1
    return _whatsapp_read_by_index_turn(whatsapp_index)


def _whatsapp_selection_turn(message: str, session_id: str, max_count: int) -> dict | None:
    if is_cancel_message(message):
        update_working_context(session_id, {"pendingSelection": {"domain": None, "count": 0}})
        return {
            "capability": "Communication",
            "department": "communication",
            "agent": "WhatsApp Agent",
            "objectives": ["Membatalkan pemilihan pesan WhatsApp"],
            "tasks": ["Hapus state pilihan WhatsApp aktif"],
            "actionType": None,
            "resultText": "Okay, cancelled. Let me know if you want to view the WhatsApp list again.",
            "memoryProposal": None,
            "aiSource": "whatsapp-router",
        }
    if is_reject_specific_index(message, max_index=max_count):
        return {
            "capability": "Communication",
            "department": "communication",
            "agent": "WhatsApp Agent",
            "objectives": ["Meminta pengguna memilih pesan WhatsApp lain dari daftar yang sama"],
            "tasks": ["Deteksi penolakan nomor tertentu", "Minta nomor lain dari daftar yang sama"],
            "actionType": None,
            "resultText": f"Okay, not that one. Please choose another number from the WhatsApp list (1-{max_count}).",
            "memoryProposal": None,
            "aiSource": "whatsapp-router",
        }
    index = extract_selection_index(message, max_index=max_count)
    if index is None:
        return None
    return _whatsapp_read_by_index_turn(index)
