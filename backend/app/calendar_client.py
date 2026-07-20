"""
Google Calendar integration for ManOs.

Memakai pola OAuth yang sama dengan gmail_client.py: OAuth client desktop
(credentials.json) yang sama dengan yang dipakai Email Assistant/Gmail bisa
dipakai ulang di sini, tapi tokennya disimpan terpisah (calendar_token.json)
karena scope-nya beda dari Gmail. Kalau credentials.json yang ada belum
pernah di-consent untuk scope Calendar, run_local_server() di bawah akan
membuka browser sekali untuk minta izin tambahan saat pertama kali dipakai.
"""

import datetime as dt
from pathlib import Path

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError

from .gmail_client import DEFAULT_CREDENTIALS_FILE, EMAIL_ASSISTANT_DIR, _load_email_assistant_config

SCOPES = ["https://www.googleapis.com/auth/calendar"]

DEFAULT_TOKEN_FILE = EMAIL_ASSISTANT_DIR / "calendar_token.json"


class CalendarIntegrationError(Exception):
    pass


def _paths() -> tuple[Path, Path]:
    config = _load_email_assistant_config()
    token_path = Path(config.get("calendar_token_path") or DEFAULT_TOKEN_FILE)
    credentials_path = Path(config.get("credentials_path") or DEFAULT_CREDENTIALS_FILE)
    return token_path, credentials_path


def calendar_settings_status() -> dict:
    token_path, credentials_path = _paths()
    return {
        "email_assistant_dir": str(EMAIL_ASSISTANT_DIR),
        "token_present": token_path.exists(),
        "credentials_present": credentials_path.exists(),
    }


def _friendly_http_error(exc: HttpError, action: str) -> CalendarIntegrationError:
    content = ""
    try:
        content = exc.content.decode("utf-8", errors="ignore") if isinstance(exc.content, bytes) else str(exc.content)
    except Exception:  # noqa: BLE001 - best-effort user-facing message
        content = ""

    details = str(exc)
    combined = f"{details}\n{content}"
    if "accessNotConfigured" in combined or "calendar-json.googleapis.com" in combined:
        return CalendarIntegrationError(
            f"Gagal {action}: Google Calendar API belum diaktifkan untuk project 471214570958. "
            "Buka https://console.developers.google.com/apis/api/calendar-json.googleapis.com/overview?project=471214570958 "
            "lalu klik Enable/Aktifkan. Setelah aktif, tunggu beberapa menit lalu setujui ulang aksi kalender."
        )

    return CalendarIntegrationError(f"Gagal {action}: {exc}")


def _run_oauth_flow(token_path: Path, credentials_path: Path) -> Credentials:
    if not credentials_path.exists():
        raise CalendarIntegrationError(
            f"File credentials Google tidak ditemukan di {credentials_path}. "
            "Pakai credentials.json yang sama dengan yang dipakai Gmail/Email Assistant, "
            "atau siapkan OAuth client baru dulu di Google Cloud Console."
        )
    try:
        flow = InstalledAppFlow.from_client_secrets_file(str(credentials_path), SCOPES)
        creds = flow.run_local_server(port=0)
        token_path.parent.mkdir(parents=True, exist_ok=True)
        with open(token_path, "w", encoding="utf-8") as file:
            file.write(creds.to_json())
        return creds
    except Exception as exc:  # noqa: BLE001 - converted to user-facing backend status
        raise CalendarIntegrationError(f"Login/otorisasi Google Calendar gagal: {exc}") from exc


def _service():
    token_path, credentials_path = _paths()

    if not token_path.exists():
        creds = _run_oauth_flow(token_path, credentials_path)
    else:
        try:
            creds = Credentials.from_authorized_user_file(str(token_path), SCOPES)
        except Exception as exc:  # noqa: BLE001
            raise CalendarIntegrationError(f"Token Calendar tidak bisa dibaca: {exc}") from exc

        if not creds.valid:
            if creds.expired and creds.refresh_token:
                try:
                    creds.refresh(Request())
                    with open(token_path, "w", encoding="utf-8") as file:
                        file.write(creds.to_json())
                except Exception:  # noqa: BLE001
                    creds = _run_oauth_flow(token_path, credentials_path)
            else:
                creds = _run_oauth_flow(token_path, credentials_path)

    return build("calendar", "v3", credentials=creds, cache_discovery=False)


def list_upcoming_events(max_results: int = 10, calendar_id: str = "primary") -> list[dict]:
    try:
        service = _service()
        now = dt.datetime.utcnow().isoformat() + "Z"
        response = (
            service.events()
            .list(
                calendarId=calendar_id,
                timeMin=now,
                maxResults=max_results,
                singleEvents=True,
                orderBy="startTime",
            )
            .execute()
        )
    except HttpError as exc:
        raise _friendly_http_error(exc, "mengambil daftar event kalender") from exc

    events = []
    for item in response.get("items", []):
        start = item.get("start", {}).get("dateTime") or item.get("start", {}).get("date")
        end = item.get("end", {}).get("dateTime") or item.get("end", {}).get("date")
        events.append(
            {
                "id": item.get("id"),
                "summary": item.get("summary") or "(tanpa judul)",
                "description": item.get("description", ""),
                "location": item.get("location", ""),
                "start": start,
                "end": end,
                "htmlLink": item.get("htmlLink"),
            }
        )
    return events


def list_events_between(start: dt.datetime, end: dt.datetime, max_results: int = 50, calendar_id: str = "primary") -> list[dict]:
    try:
        response = (
            _service()
            .events()
            .list(
                calendarId=calendar_id,
                timeMin=start.isoformat(),
                timeMax=end.isoformat(),
                maxResults=max_results,
                singleEvents=True,
                orderBy="startTime",
            )
            .execute()
        )
    except HttpError as exc:
        raise _friendly_http_error(exc, "mengambil daftar event kalender") from exc

    events = []
    for item in response.get("items", []):
        start_value = item.get("start", {}).get("dateTime") or item.get("start", {}).get("date")
        end_value = item.get("end", {}).get("dateTime") or item.get("end", {}).get("date")
        events.append(
            {
                "id": item.get("id"),
                "summary": item.get("summary") or "(tanpa judul)",
                "description": item.get("description", ""),
                "location": item.get("location", ""),
                "start": start_value,
                "end": end_value,
                "htmlLink": item.get("htmlLink"),
            }
        )
    return events


def create_event(
    summary: str,
    start: str,
    end: str,
    description: str | None = None,
    location: str | None = None,
    calendar_id: str = "primary",
    timezone: str = "Asia/Jakarta",
) -> dict:
    if not summary.strip():
        raise CalendarIntegrationError("Judul event kosong.")
    if not start or not end:
        raise CalendarIntegrationError("Waktu mulai/selesai event belum lengkap.")

    body = {
        "summary": summary.strip(),
        "start": {"dateTime": start, "timeZone": timezone},
        "end": {"dateTime": end, "timeZone": timezone},
    }
    if description:
        body["description"] = description
    if location:
        body["location"] = location

    try:
        created = _service().events().insert(calendarId=calendar_id, body=body).execute()
    except HttpError as exc:
        raise _friendly_http_error(exc, "membuat event kalender") from exc

    return {
        "id": created.get("id"),
        "summary": created.get("summary"),
        "start": created.get("start", {}).get("dateTime"),
        "end": created.get("end", {}).get("dateTime"),
        "htmlLink": created.get("htmlLink"),
    }


def update_event(
    event_id: str,
    summary: str | None = None,
    start: str | None = None,
    end: str | None = None,
    description: str | None = None,
    location: str | None = None,
    calendar_id: str = "primary",
    timezone: str = "Asia/Jakarta",
) -> dict:
    if not event_id:
        raise CalendarIntegrationError("Event ID belum ditentukan untuk diubah.")

    try:
        service = _service()
        existing = service.events().get(calendarId=calendar_id, eventId=event_id).execute()
    except HttpError as exc:
        raise _friendly_http_error(exc, "membaca event kalender yang mau diubah") from exc

    if summary:
        existing["summary"] = summary.strip()
    if start:
        existing["start"] = {"dateTime": start, "timeZone": timezone}
    if end:
        existing["end"] = {"dateTime": end, "timeZone": timezone}
    if description is not None:
        existing["description"] = description
    if location is not None:
        existing["location"] = location

    try:
        updated = service.events().update(calendarId=calendar_id, eventId=event_id, body=existing).execute()
    except HttpError as exc:
        raise _friendly_http_error(exc, "menyimpan perubahan event kalender") from exc

    return {
        "id": updated.get("id"),
        "summary": updated.get("summary"),
        "start": updated.get("start", {}).get("dateTime"),
        "end": updated.get("end", {}).get("dateTime"),
        "htmlLink": updated.get("htmlLink"),
    }
