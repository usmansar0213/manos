"""
WhatsApp Business Cloud API integration for ManOs.

Cloud API does not expose old WhatsApp chat history. ManOs can read messages
that arrive after the Meta webhook is connected, then stores a small local inbox
for local development.
"""

import json
import os
import time
import re
import urllib.error
import urllib.request
from pathlib import Path
from typing import Optional

from .config import settings

GRAPH_API_BASE = "https://graph.facebook.com"

DATA_DIR = Path(os.getenv("MANOS_DATA_DIR") or Path(__file__).resolve().parents[1] / "data")
MESSAGES_FILE = DATA_DIR / "whatsapp_messages.json"


class WhatsAppIntegrationError(Exception):
    pass


def _extract_meta_error_info(payload: dict) -> tuple[str | None, int | None, int | None, bool]:
    error = payload.get("error") if isinstance(payload, dict) else {}
    if not isinstance(error, dict):
        error = {}
    message = error.get("message")
    code = error.get("code")
    subcode = error.get("error_subcode")
    lowered = str(message or "").lower()
    token_expired = "access token" in lowered and "expired" in lowered
    return message, code if isinstance(code, int) else None, subcode if isinstance(subcode, int) else None, token_expired


def _extract_expiry_time(message: str | None) -> str | None:
    if not message:
        return None
    match = re.search(r"Session has expired on (.+?)\. The current time is", message)
    if not match:
        return None
    return match.group(1).strip()


def whatsapp_settings_status() -> dict:
    messages = list_messages(limit=1000)
    latest_message = messages[0] if messages else None
    return {
        "configured": settings.whatsapp_configured,
        "phone_number_id_present": bool(settings.whatsapp_phone_number_id),
        "business_account_id_present": bool(settings.whatsapp_business_account_id),
        "access_token_present": bool(settings.whatsapp_access_token),
        "verify_token_present": bool(settings.whatsapp_verify_token),
        "api_version": settings.whatsapp_api_version,
        "local_messages_file": str(MESSAGES_FILE),
        "local_messages_count": len(messages),
        "latest_message": latest_message,
        "can_fetch_remote_history": False,
        "refresh_mode": "webhook_local_cache",
        "refresh_note": (
            "WhatsApp Cloud API tidak menyediakan endpoint inbox/history seperti Gmail. "
            "ManOs menyimpan dan memuat ulang pesan yang masuk melalui webhook."
        ),
    }


def check_api_connection() -> dict:
    """Verifikasi token WhatsApp valid dengan memanggil Graph API phone number endpoint.

    Returns dict berisi:
      - ok (bool): True jika API merespons sukses
      - display_phone_number (str|None): nomor telepon yang terdaftar
      - verified_name (str|None): nama bisnis yang terverifikasi
    - error (str|None): pesan error jika gagal
    - token_expired (bool): True bila token Meta terdeteksi kedaluwarsa
    - token_expiry_time (str|None): waktu kedaluwarsa token jika tersedia dari Meta
    - meta_error_code (int|None): Graph API error code
    - meta_error_subcode (int|None): Graph API error subcode
    """
    phone_id = settings.whatsapp_phone_number_id
    token = settings.whatsapp_access_token
    api_version = settings.whatsapp_api_version or "v20.0"

    if not phone_id or not token:
        return {
            "ok": False,
            "error": "WHATSAPP_PHONE_NUMBER_ID atau WHATSAPP_ACCESS_TOKEN belum diisi di .env",
            "token_expired": False,
            "token_expiry_time": None,
            "meta_error_code": None,
            "meta_error_subcode": None,
        }

    url = f"{GRAPH_API_BASE}/{api_version}/{phone_id}?fields=display_phone_number,verified_name,quality_rating"
    try:
        req = urllib.request.Request(
            url,
            headers={
                "User-Agent": "ManOs/1.0",
                "Authorization": f"Bearer {token}",
            },
        )
        with urllib.request.urlopen(req, timeout=8) as resp:
            data = json.loads(resp.read().decode())
        return {
            "ok": True,
            "display_phone_number": data.get("display_phone_number"),
            "verified_name": data.get("verified_name"),
            "quality_rating": data.get("quality_rating"),
            "error": None,
            "token_expired": False,
            "token_expiry_time": None,
            "meta_error_code": None,
            "meta_error_subcode": None,
        }
    except urllib.error.HTTPError as exc:
        try:
            body = json.loads(exc.read().decode())
            msg, code, subcode, token_expired = _extract_meta_error_info(body)
            msg = msg or str(exc)
            token_expiry_time = _extract_expiry_time(msg)
        except Exception:
            msg = str(exc)
            code = None
            subcode = None
            token_expired = False
            token_expiry_time = None
        return {
            "ok": False,
            "error": f"Meta API error: {msg}",
            "token_expired": token_expired,
            "token_expiry_time": token_expiry_time,
            "meta_error_code": code,
            "meta_error_subcode": subcode,
        }
    except Exception as exc:
        return {
            "ok": False,
            "error": f"Koneksi ke Meta API gagal: {exc}",
            "token_expired": False,
            "token_expiry_time": None,
            "meta_error_code": None,
            "meta_error_subcode": None,
        }


def _load_messages() -> list[dict]:
    if not MESSAGES_FILE.exists():
        return []
    try:
        with open(MESSAGES_FILE, "r", encoding="utf-8") as file:
            data = json.load(file)
            return data if isinstance(data, list) else []
    except (OSError, json.JSONDecodeError):
        return []


def _save_messages(messages: list[dict]) -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    with open(MESSAGES_FILE, "w", encoding="utf-8") as file:
        json.dump(messages[-500:], file, ensure_ascii=False, indent=2)


def refresh_local_inbox() -> dict:
    """Prepare and report the persisted webhook inbox after process restart.

    Gmail can pull the latest server-side inbox on demand. Meta's WhatsApp
    Cloud API does not expose an equivalent inbox/history endpoint, so refresh
    here means reloading the durable webhook cache and ensuring the cache file
    exists for future webhook writes.
    """
    messages = list_messages(limit=1000)
    if not MESSAGES_FILE.exists():
        _save_messages(messages)
    return {
        "source": "whatsapp",
        "mode": "webhook_local_cache",
        "messages": messages,
        "latest_message": messages[0] if messages else None,
        "count": len(messages),
        "can_fetch_remote_history": False,
    }


def list_messages(limit: int = 10) -> list[dict]:
    messages = sorted(_load_messages(), key=lambda item: item.get("timestamp", ""), reverse=True)
    return messages[:limit]


def store_webhook_payload(payload: dict) -> list[dict]:
    existing = _load_messages()
    existing_ids = {message.get("id") for message in existing}
    new_messages = []

    for entry in payload.get("entry", []) or []:
        for change in entry.get("changes", []) or []:
            value = change.get("value", {}) or {}
            contacts = value.get("contacts", []) or []
            profile_by_wa_id = {
                contact.get("wa_id"): (contact.get("profile", {}) or {}).get("name")
                for contact in contacts
            }
            for message in value.get("messages", []) or []:
                message_id = message.get("id")
                if not message_id or message_id in existing_ids:
                    continue

                message_type = message.get("type", "unknown")
                text = ""
                if message_type == "text":
                    text = (message.get("text", {}) or {}).get("body", "")
                elif message_type:
                    text = f"[{message_type}]"

                sender = message.get("from") or "unknown"
                item = {
                    "id": message_id,
                    "from": sender,
                    "profileName": profile_by_wa_id.get(sender),
                    "type": message_type,
                    "text": text,
                    "timestamp": message.get("timestamp") or str(int(time.time())),
                    "source": "whatsapp",
                }
                existing.append(item)
                existing_ids.add(message_id)
                new_messages.append(item)

    if new_messages:
        _save_messages(existing)
    return new_messages


def send_text_message(to: str, text: str) -> dict:
    if not settings.whatsapp_configured:
        raise WhatsAppIntegrationError("WhatsApp belum dikonfigurasi di backend/.env.")

    url = (
        f"https://graph.facebook.com/{settings.whatsapp_api_version}/"
        f"{settings.whatsapp_phone_number_id}/messages"
    )
    payload = {
        "messaging_product": "whatsapp",
        "to": to,
        "type": "text",
        "text": {"body": text},
    }
    request = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {settings.whatsapp_access_token}",
            "Content-Type": "application/json",
        },
        method="POST",
    )

    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        raise WhatsAppIntegrationError(f"Gagal mengirim WhatsApp: {body}") from exc
    except urllib.error.URLError as exc:
        raise WhatsAppIntegrationError(f"Gagal menghubungi WhatsApp Cloud API: {exc}") from exc
