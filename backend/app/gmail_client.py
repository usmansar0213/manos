"""
Gmail integration for ManOs.

Uses the same local OAuth storage as the existing Email Assistant project:
%USERPROFILE%/.email_assistant/config.json and gmail_token.json.
"""

import json
import base64
from email.message import EmailMessage
from email.utils import parseaddr
from html import unescape
import re
from pathlib import Path

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError

SCOPES = [
    "https://www.googleapis.com/auth/gmail.modify",
    "https://www.googleapis.com/auth/gmail.send",
    "https://www.googleapis.com/auth/gmail.readonly",
    "https://www.googleapis.com/auth/gmail.labels",
]

EMAIL_ASSISTANT_DIR = Path.home() / ".email_assistant"
CONFIG_FILE = EMAIL_ASSISTANT_DIR / "config.json"
DEFAULT_TOKEN_FILE = EMAIL_ASSISTANT_DIR / "gmail_token.json"
DEFAULT_CREDENTIALS_FILE = EMAIL_ASSISTANT_DIR / "credentials.json"


class GmailIntegrationError(Exception):
    pass


TAG_RE = re.compile(r"<[^>]+>")
WHITESPACE_RE = re.compile(r"\s+")


def _load_email_assistant_config() -> dict:
    if not CONFIG_FILE.exists():
        return {}
    try:
        with open(CONFIG_FILE, "r", encoding="utf-8") as file:
            return json.load(file)
    except (OSError, json.JSONDecodeError):
        return {}


def _paths() -> tuple[Path, Path]:
    config = _load_email_assistant_config()
    token_path = Path(config.get("token_path") or DEFAULT_TOKEN_FILE)
    credentials_path = Path(config.get("credentials_path") or DEFAULT_CREDENTIALS_FILE)
    return token_path, credentials_path


def gmail_settings_status() -> dict:
    token_path, credentials_path = _paths()
    return {
        "email_assistant_dir": str(EMAIL_ASSISTANT_DIR),
        "config_present": CONFIG_FILE.exists(),
        "token_present": token_path.exists(),
        "credentials_present": credentials_path.exists(),
    }


def _service():
    token_path, _credentials_path = _paths()
    if not token_path.exists():
        raise GmailIntegrationError(
            f"Token Gmail tidak ditemukan di {token_path}. Jalankan Email Assistant dan Connect Gmail dulu."
        )

    try:
        creds = Credentials.from_authorized_user_file(str(token_path), SCOPES)
    except Exception as exc:  # noqa: BLE001 - converted to user-facing backend status
        raise GmailIntegrationError(f"Token Gmail tidak bisa dibaca: {exc}") from exc

    if not creds.valid:
        if creds.expired and creds.refresh_token:
            try:
                creds.refresh(Request())
                with open(token_path, "w", encoding="utf-8") as file:
                    file.write(creds.to_json())
            except Exception:  # noqa: BLE001
                creds = _run_oauth_flow(token_path)
        else:
            creds = _run_oauth_flow(token_path)

    return build("gmail", "v1", credentials=creds, cache_discovery=False)


def _run_oauth_flow(token_path: Path) -> Credentials:
    _token_path, credentials_path = _paths()
    if not credentials_path.exists():
        raise GmailIntegrationError(
            f"File credentials Gmail tidak ditemukan di {credentials_path}. "
            "Pilih credentials.json lewat Email Assistant dulu."
        )
    try:
        flow = InstalledAppFlow.from_client_secrets_file(str(credentials_path), SCOPES)
        creds = flow.run_local_server(port=0)
        with open(token_path, "w", encoding="utf-8") as file:
            file.write(creds.to_json())
        return creds
    except Exception as exc:  # noqa: BLE001
        raise GmailIntegrationError(f"Login ulang Gmail gagal: {exc}") from exc


def _header(headers: list[dict], name: str) -> str:
    for header in headers:
        if header.get("name", "").lower() == name.lower():
            return header.get("value", "")
    return ""


def _email_from_header(value: str) -> str:
    return parseaddr(value or "")[1].lower()


def _decode_body_data(data: str) -> str:
    if not data:
        return ""
    padded = data + "=" * (-len(data) % 4)
    try:
        return base64.urlsafe_b64decode(padded.encode("ascii")).decode("utf-8", errors="replace")
    except Exception:  # noqa: BLE001 - malformed email part, skip body gracefully
        return ""


def _html_to_text(value: str) -> str:
    text = re.sub(r"(?is)<(script|style).*?>.*?</\1>", " ", value or "")
    text = re.sub(r"(?i)<br\s*/?>", "\n", text)
    text = re.sub(r"(?i)</p>", "\n", text)
    text = TAG_RE.sub(" ", text)
    text = unescape(text)
    return WHITESPACE_RE.sub(" ", text).strip()


def _walk_parts(payload: dict):
    yield payload
    for part in payload.get("parts", []) or []:
        yield from _walk_parts(part)


def _extract_body_text(payload: dict) -> str:
    plain_candidates = []
    html_candidates = []

    for part in _walk_parts(payload):
        mime_type = part.get("mimeType")
        data = part.get("body", {}).get("data", "")
        if not data:
            continue

        decoded = _decode_body_data(data)
        if not decoded:
            continue

        if mime_type == "text/plain":
            plain_candidates.append(decoded)
        elif mime_type == "text/html":
            html_candidates.append(_html_to_text(decoded))

    text = "\n".join(plain_candidates).strip() or "\n".join(html_candidates).strip()
    return WHITESPACE_RE.sub(" ", text).strip()


def get_profile() -> dict:
    try:
        service = _service()
        profile = service.users().getProfile(userId="me").execute()
        return {
            "emailAddress": profile.get("emailAddress"),
            "messagesTotal": profile.get("messagesTotal"),
            "threadsTotal": profile.get("threadsTotal"),
        }
    except HttpError as exc:
        raise GmailIntegrationError(f"Gagal membaca profil Gmail: {exc}") from exc


def list_unreplied(max_results: int = 10) -> list[dict]:
    try:
        service = _service()
        profile = service.users().getProfile(userId="me").execute()
        account_email = (profile.get("emailAddress") or "").lower()
        response = (
            service.users()
            .messages()
            .list(userId="me", q="in:inbox", maxResults=max_results * 3)
            .execute()
        )
    except HttpError as exc:
        raise GmailIntegrationError(f"Gagal mengambil inbox Gmail: {exc}") from exc

    seen_threads = set()
    results = []
    for item in response.get("messages", []):
        thread_id = item.get("threadId")
        if not thread_id or thread_id in seen_threads:
            continue
        seen_threads.add(thread_id)

        try:
            thread = (
                service.users()
                .threads()
                .get(
                    userId="me",
                    id=thread_id,
                    format="metadata",
                    metadataHeaders=["From", "To", "Subject", "Date"],
                )
                .execute()
            )
        except HttpError:
            continue

        messages = thread.get("messages", [])
        if not messages:
            continue

        latest = messages[-1]
        headers = latest.get("payload", {}).get("headers", [])
        latest_from = _header(headers, "From")
        latest_from_email = _email_from_header(latest_from)
        if account_email and latest_from_email == account_email:
            continue

        results.append(
            {
                "id": latest.get("id"),
                "threadId": thread_id,
                "from": latest_from,
                "to": _header(headers, "To"),
                "subject": _header(headers, "Subject") or "(tanpa subject)",
                "receivedAt": _header(headers, "Date"),
                "preview": latest.get("snippet", ""),
                "snippet": latest.get("snippet", ""),
                "read": "UNREAD" not in latest.get("labelIds", []),
                "labelIds": latest.get("labelIds", []),
                "source": "gmail",
            }
        )
        if len(results) >= max_results:
            break

    return results


def list_inbox(query: str = "in:inbox", max_results: int = 10) -> list[dict]:
    try:
        service = _service()
        response = (
            service.users()
            .messages()
            .list(userId="me", q=query, maxResults=max_results)
            .execute()
        )
    except HttpError as exc:
        raise GmailIntegrationError(f"Gagal mengambil inbox Gmail: {exc}") from exc

    results = []
    for item in response.get("messages", []):
        try:
            message = (
                service.users()
                .messages()
                .get(
                    userId="me",
                    id=item["id"],
                    format="metadata",
                    metadataHeaders=["From", "To", "Subject", "Date", "Message-ID"],
                )
                .execute()
            )
        except HttpError:
            continue

        headers = message.get("payload", {}).get("headers", [])
        results.append(
            {
                "id": message.get("id"),
                "threadId": message.get("threadId"),
                "from": _header(headers, "From"),
                "to": _header(headers, "To"),
                "subject": _header(headers, "Subject") or "(tanpa subject)",
                "messageIdHeader": _header(headers, "Message-ID"),
                "receivedAt": _header(headers, "Date"),
                "preview": message.get("snippet", ""),
                "snippet": message.get("snippet", ""),
                "read": "UNREAD" not in message.get("labelIds", []),
                "labelIds": message.get("labelIds", []),
                "source": "gmail",
            }
        )
    return results


def get_message_metadata(message_id: str) -> dict:
    try:
        message = (
            _service()
            .users()
            .messages()
            .get(
                userId="me",
                id=message_id,
                format="metadata",
                metadataHeaders=["From", "To", "Subject", "Date", "Message-ID"],
            )
            .execute()
        )
    except HttpError as exc:
        raise GmailIntegrationError(f"Gagal membaca metadata email Gmail: {exc}") from exc

    headers = message.get("payload", {}).get("headers", [])
    return {
        "id": message.get("id"),
        "threadId": message.get("threadId"),
        "from": _header(headers, "From"),
        "to": _header(headers, "To"),
        "subject": _header(headers, "Subject") or "(tanpa subject)",
        "messageIdHeader": _header(headers, "Message-ID"),
        "receivedAt": _header(headers, "Date"),
        "preview": message.get("snippet", ""),
        "snippet": message.get("snippet", ""),
        "read": "UNREAD" not in message.get("labelIds", []),
        "labelIds": message.get("labelIds", []),
        "source": "gmail",
    }


def get_message_body(message_id: str) -> str:
    try:
        service = _service()
        message = (
            service.users()
            .messages()
            .get(userId="me", id=message_id, format="full")
            .execute()
        )
    except HttpError as exc:
        raise GmailIntegrationError(f"Gagal membaca isi email Gmail: {exc}") from exc

    return _extract_body_text(message.get("payload", {}))


def send_reply_email(
    to: str,
    subject: str,
    body: str,
    thread_id: str | None = None,
    in_reply_to: str | None = None,
) -> dict:
    recipient = parseaddr(to or "")[1]
    if not recipient:
        raise GmailIntegrationError("Alamat penerima email tidak valid.")
    if not subject.strip():
        raise GmailIntegrationError("Subject email kosong.")
    if not body.strip():
        raise GmailIntegrationError("Isi email kosong.")

    message = EmailMessage()
    message["To"] = recipient
    message["Subject"] = subject.strip()
    if in_reply_to:
        message["In-Reply-To"] = in_reply_to
        message["References"] = in_reply_to
    message.set_content(body.strip())

    raw = base64.urlsafe_b64encode(message.as_bytes()).decode("ascii")
    payload = {"raw": raw}
    if thread_id:
        payload["threadId"] = thread_id

    try:
        sent = _service().users().messages().send(userId="me", body=payload).execute()
        return {
            "id": sent.get("id"),
            "threadId": sent.get("threadId"),
            "to": recipient,
            "subject": subject.strip(),
        }
    except HttpError as exc:
        raise GmailIntegrationError(f"Gagal mengirim email Gmail: {exc}") from exc
