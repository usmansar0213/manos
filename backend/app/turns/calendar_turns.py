"""Google Calendar turn builders: combined read/create intent+field
extraction via LLM, the read/create turns themselves, and connector-setup
status reporting."""

import re
from datetime import datetime, timedelta, timezone

from ..calendar_client import CalendarIntegrationError, calendar_settings_status, list_events_between, list_upcoming_events
from ..vscode_bridge_client import VSCodeBridgeError, agent_chat
from ..memory.conversation_store import recent_turns
from ..core.patterns import LONG_INPUT_STRUCTURE_RE, LONG_INPUT_VSCODE_MIN_CHARS, LONG_INPUT_VSCODE_MIN_LINES
from ..core.text_utils import _extract_json_object
from ..core.turn_helpers import _deterministic_turn


CALENDAR_READ_FALLBACK_RE = re.compile(
    r"\b(?:lihat|cek|tampilkan|baca)\b.*\b(?:jadwal\s+(?:saya|ku)|kalender|calendar|agenda(?:nya)?)\b|"
    r"\b(?:kalender|calendar|agenda(?:nya)?)\b.*\b(?:lihat|cek|tampilkan|baca|jadwal|apa|ada)\b|"
    r"\b(?:agenda(?:nya)?|jadwal(?:nya)?)\s+(?:saya|ku|aku|gue|gua)?\b.*\b(?:hari\s+ini|today|besok|apa|ada|senin|selasa|rabu|kamis|jumat|jum'at|sabtu|minggu)\b",
    re.IGNORECASE,
)
CALENDAR_CREATE_FALLBACK_RE = re.compile(
    r"\b(?:masukkan|masukan|input|tambahkan|tambah|simpan|buat|jadwalkan)\b.*\b(?:agenda|jadwal|kalender|calendar)\b|\bagenda\b.*\b(?:\d{1,2}[:.]\d{2})\b",
    re.IGNORECASE | re.DOTALL,
)
CALENDAR_EXISTS_CHECK_RE = re.compile(
    r"\b(?:cek|periksa|lihat)\b.*\bjadwal\s+ini\b.*\b(?:sudah|udah|masuk|ada)\b|\b(?:sudah|udah)\s+masuk\s+belum\b",
    re.IGNORECASE | re.DOTALL,
)
MONTHS_ID = {
    "januari": 1,
    "februari": 2,
    "maret": 3,
    "april": 4,
    "mei": 5,
    "juni": 6,
    "juli": 7,
    "agustus": 8,
    "september": 9,
    "oktober": 10,
    "november": 11,
    "desember": 12,
}
WEEKDAYS_ID = {
    "senin": 0,
    "selasa": 1,
    "rabu": 2,
    "kamis": 3,
    "jumat": 4,
    "jum'at": 4,
    "sabtu": 5,
    "minggu": 6,
}


def _calendar_read_fallback(message: str) -> dict | None:
    if CALENDAR_READ_FALLBACK_RE.search(message or ""):
        return {
            "intent": "read",
            "confidence": 0.7,
            "summary": None,
            "start": None,
            "end": None,
            "description": None,
            "location": None,
        }
    return None


def _agenda_titles_from_message(message: str) -> list[str]:
    titles = []
    for match in re.finditer(r"\*\s*\d*\.?\s*([^*\n]+?)\s*\*", message or ""):
        title = match.group(1).strip()
        if title:
            titles.append(title)
    return titles


def _is_calendar_exists_check(message: str) -> bool:
    return bool(CALENDAR_EXISTS_CHECK_RE.search(message or "") and _agenda_titles_from_message(message))


def _calendar_exists_check_turn(message: str) -> dict:
    titles = _agenda_titles_from_message(message)
    return _calendar_exists_check_events([{"summary": title} for title in titles])


def _calendar_exists_check_events(events_to_check: list[dict], ai_source: str = "calendar") -> dict:
    titles = [(event.get("summary") or "").strip() for event in events_to_check]
    titles = [title for title in titles if title]
    now = datetime.now(timezone(timedelta(hours=7)))
    week_start = (now - timedelta(days=now.weekday())).replace(hour=0, minute=0, second=0, microsecond=0)
    week_end = week_start + timedelta(days=7)
    try:
        events = list_events_between(week_start, week_end, max_results=80)
    except CalendarIntegrationError as exc:
        return _deterministic_turn(
            f"I could not check Google Calendar right now: {exc}",
            capability="Scheduling",
            department="operations",
            agent="Calendar Agent",
            ai_source=ai_source,
        )

    existing_by_title = {(event.get("summary") or "").strip().lower(): event for event in events}
    lines = []
    found_count = 0
    for index, title in enumerate(titles, start=1):
        event = existing_by_title.get(title.lower())
        if event:
            found_count += 1
            location_text = f" @ {event.get('location')}" if event.get("location") else ""
            lines.append(f"{index}. Found - {title} ({event.get('start')}){location_text}")
        else:
            lines.append(f"{index}. Not found - {title}")

    return _deterministic_turn(
        f"I checked Google Calendar this week: {found_count} out of {len(titles)} agenda items are already recorded.\n" + "\n".join(lines),
        capability="Scheduling",
        department="operations",
        agent="Calendar Agent",
        ai_source=ai_source,
    )


def _is_long_structured_input(message: str) -> bool:
    text = (message or "").strip()
    if not text:
        return False
    return (
        len(text) >= LONG_INPUT_VSCODE_MIN_CHARS
        or text.count("\n") + 1 >= LONG_INPUT_VSCODE_MIN_LINES
    ) and bool(LONG_INPUT_STRUCTURE_RE.search(text))


def _clean_agenda_line(line: str) -> str:
    cleaned = re.sub(r"^[^\w@]+", "", line or "")
    cleaned = re.sub(r"^_+|_+$", "", cleaned.strip())
    return cleaned.strip()


def _parse_time_range(line: str, year: int, month: int, day: int) -> tuple[str, str] | None:
    time_match = re.search(r"\b(\d{1,2})[:.](\d{2})\s*(?:-|sampai|sd|s/d)\s*(?:(\d{1,2})[:.](\d{2})|selesai)\b", line, re.IGNORECASE)
    if not time_match:
        return None
    start_hour = int(time_match.group(1))
    start_minute = int(time_match.group(2))
    if time_match.group(3) and time_match.group(4):
        end_hour = int(time_match.group(3))
        end_minute = int(time_match.group(4))
    else:
        start_datetime = datetime(year, month, day, start_hour, start_minute)
        end_datetime = start_datetime + timedelta(hours=1)
        return (
            start_datetime.isoformat(timespec="seconds") + "+07:00",
            end_datetime.isoformat(timespec="seconds") + "+07:00",
        )
    start_datetime = datetime(year, month, day, start_hour, start_minute)
    end_datetime = datetime(year, month, day, end_hour, end_minute)
    if end_datetime <= start_datetime:
        end_datetime = start_datetime + timedelta(hours=1)
    return (
        start_datetime.isoformat(timespec="seconds") + "+07:00",
        end_datetime.isoformat(timespec="seconds") + "+07:00",
    )


def _parse_agenda_events(text: str) -> list[dict]:
    events = []
    current_date = None
    current_event = None

    def finish_current_event():
        if current_event and current_event.get("summary") and current_event.get("start") and current_event.get("end"):
            description_parts = ["Agenda dibuat dari ManOs."]
            if current_event.get("person"):
                description_parts.append(f"PIC/undangan: {current_event['person']}")
            description_parts.extend(current_event.get("notes") or [])
            events.append(
                {
                    "summary": current_event["summary"],
                    "start": current_event["start"],
                    "end": current_event["end"],
                    "description": "\n".join(description_parts),
                    "location": current_event.get("location"),
                    "timezone": "Asia/Jakarta",
                }
            )

    for raw_line in text.splitlines():
        line = _clean_agenda_line(raw_line)
        if not line:
            continue

        date_match = re.search(
            r"\b(?:senin|selasa|rabu|kamis|jumat|jum'at|sabtu|minggu)?\s*,?\s*(\d{1,2})\s+"
            r"(januari|februari|maret|april|mei|juni|juli|agustus|september|oktober|november|desember)\s+(\d{4})\b",
            line,
            re.IGNORECASE,
        )
        if date_match:
            finish_current_event()
            current_event = None
            current_date = (
                int(date_match.group(3)),
                MONTHS_ID[date_match.group(2).lower()],
                int(date_match.group(1)),
            )
            continue

        title_match = re.search(r"\*\s*\d*\.?\s*([^*\n]+?)\s*\*", raw_line) or re.search(r"^\d+\.\s*([^*\n]+?)\s*\*?$", line)
        if title_match:
            finish_current_event()
            current_event = {"summary": title_match.group(1).strip(), "notes": []}
            continue

        if not current_event or not current_date:
            continue

        parsed_time = _parse_time_range(line, *current_date)
        if parsed_time:
            current_event["start"], current_event["end"] = parsed_time
            continue

        lowered = line.lower()
        if re.search(r"https?://|meeting\s+id|passcode", lowered):
            current_event.setdefault("notes", []).append(line)
            continue
        if not current_event.get("location") and re.search(
            r"\b(?:ruang|room|phinisi|function\s+hall|gedung|lt\.?|plaza|zoom\s+meeting|google\s+meet|tbc)\b",
            lowered,
        ):
            current_event["location"] = line
            continue
        if not current_event.get("person") and re.search(r"\b(?:direktur|manager|manajer|kepala|pic|penanggung\s*jawab|gh|dh|cmo|fasilitator)\b", lowered):
            current_event["person"] = line
            continue
        if "dihadiri" in lowered or "peserta" in lowered or "didampingi" in lowered:
            current_event.setdefault("notes", []).append(line.strip("()"))

    finish_current_event()
    return events


def _calendar_create_fallback(message: str) -> dict | None:
    text = message or ""
    if not CALENDAR_CREATE_FALLBACK_RE.search(text):
        return None

    events = _parse_agenda_events(text)
    if events:
        if len(events) == 1:
            return {
                "intent": "create",
                "confidence": 0.75,
                **events[0],
            }
        return {
            "intent": "create",
            "confidence": 0.75,
            "events": events,
            "_extractionSource": "local-fallback",
        }

    date_match = re.search(
        r"\b(?:senin|selasa|rabu|kamis|jumat|jum'at|sabtu|minggu)?\s*,?\s*(\d{1,2})\s+"
        r"(januari|februari|maret|april|mei|juni|juli|agustus|september|oktober|november|desember)\s+(\d{4})\b",
        text,
        re.IGNORECASE,
    )
    time_match = re.search(r"\b(\d{1,2})[:.](\d{2})\s*(?:-|sampai|sd|s/d)\s*(\d{1,2})[:.](\d{2})\b", text, re.IGNORECASE)
    if not date_match or not time_match:
        return None

    day = int(date_match.group(1))
    month = MONTHS_ID[date_match.group(2).lower()]
    year = int(date_match.group(3))
    start_hour, start_minute, end_hour, end_minute = (int(value) for value in time_match.groups())
    start = datetime(year, month, day, start_hour, start_minute).isoformat(timespec="seconds") + "+07:00"
    end = datetime(year, month, day, end_hour, end_minute).isoformat(timespec="seconds") + "+07:00"

    title_match = re.search(r"\*\s*\d*\.?\s*([^*\n]+?)\s*\*", text)
    summary = title_match.group(1).strip() if title_match else "Agenda baru"

    lines = [_clean_agenda_line(line) for line in text.splitlines()]
    lines = [line for line in lines if line]
    location = None
    person = None
    notes = []
    for line in lines:
        lowered = line.lower()
        if not location and re.search(r"\b(?:ruang|room|lantai|lt\.?)\b", lowered):
            location = line
            continue
        if not person and re.search(r"\b(?:direktur|manager|manajer|kepala|pic|penanggung\s*jawab)\b", lowered):
            person = line
            continue
        if "dihadiri" in lowered or "peserta" in lowered:
            notes.append(line.strip("()"))

    description_parts = ["Agenda dibuat dari ManOs."]
    if person:
        description_parts.append(f"PIC/undangan: {person}")
    description_parts.extend(notes)

    return {
        "intent": "create",
        "confidence": 0.75,
        "summary": summary,
        "start": start,
        "end": end,
        "description": "\n".join(description_parts),
        "location": location,
        "_extractionSource": "local-fallback",
    }


def _calendar_batch_override(message: str, parsed: dict | None) -> dict | None:
    if not parsed or str(parsed.get("intent") or "").strip() != "create":
        return None
    if isinstance(parsed.get("events"), list) and len(parsed.get("events") or []) > 1:
        return None
    if len(re.findall(r"\*\s*\d+\.", message or "")) < 2:
        return None
    fallback = _calendar_create_fallback(message)
    if fallback and isinstance(fallback.get("events"), list) and len(fallback["events"]) > 1:
        return fallback
    return None


def _calendar_read_window(message: str) -> tuple[datetime, datetime, str] | None:
    text = message or ""
    now = datetime.now(timezone(timedelta(hours=7)))
    if re.search(r"\b(?:hari\s+ini|today)\b", text, re.IGNORECASE):
        start = now.replace(hour=0, minute=0, second=0, microsecond=0)
        return start, start + timedelta(days=1), "hari ini"
    weekday_match = re.search(r"\b(senin|selasa|rabu|kamis|jumat|jum'at|sabtu|minggu)\b", text, re.IGNORECASE)
    if weekday_match:
        weekday_text = weekday_match.group(1).lower()
        target_weekday = WEEKDAYS_ID[weekday_text]
        delta_days = (target_weekday - now.weekday()) % 7
        if delta_days == 0 and not re.search(r"\b(?:hari\s+ini|today)\b", text, re.IGNORECASE):
            delta_days = 7
        start = (now + timedelta(days=delta_days)).replace(hour=0, minute=0, second=0, microsecond=0)
        return start, start + timedelta(days=1), weekday_text
    if re.search(r"\b(?:besok|tomorrow)\b", text, re.IGNORECASE):
        start = (now + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
        return start, start + timedelta(days=1), "besok"
    if re.search(r"\b(?:minggu\s+ini|pekan\s+ini|week\s+ini|this\s+week)\b", text, re.IGNORECASE):
        start = (now - timedelta(days=now.weekday())).replace(hour=0, minute=0, second=0, microsecond=0)
        return start, start + timedelta(days=7), "minggu ini"
    return None


def _dedupe_calendar_events(events: list[dict]) -> list[dict]:
    unique = []
    seen = set()
    for event in events:
        key = (
            (event.get("summary") or "").strip().lower(),
            str(event.get("start") or "").strip(),
            (event.get("location") or "").strip().lower(),
        )
        if key in seen:
            continue
        seen.add(key)
        unique.append(event)
    return unique


def _calendar_events_text(events: list[dict], label: str) -> str:
    events = _dedupe_calendar_events(events)
    if not events:
        return f"There are no events in your Google Calendar for {label}."
    lines = []
    for index, event in enumerate(events, start=1):
        location_text = f" @ {event['location']}" if event.get("location") else ""
        lines.append(f"{index}. {event['summary']} - {event['start']}{location_text}")
    return f"Jadwal Google Calendar Anda untuk {label}:\n" + "\n".join(lines)


def _calendar_intent_and_fields(message: str) -> dict | None:
    """Satu panggilan LLM: tentukan apakah pesan kalender ini permintaan
    BACA jadwal atau BUAT event baru, dan kalau BUAT, ekstrak field-nya
    (judul, waktu mulai/selesai ISO 8601, deskripsi, lokasi). Untuk input
    panjang berisi banyak agenda, extractor boleh mengembalikan events[]. Waktu relatif
    ("besok", "jam 3 sore") diselesaikan LLM berdasarkan waktu sekarang yang
    dikirim eksplisit di prompt -- regex tidak bisa melakukan ini dengan
    aman, jadi bagian ini sengaja tidak dibuat jadi regex lagi.
    """
    now_text = datetime.now().strftime("%A, %d %B %Y %H:%M")
    use_vscode_for_long_input = _is_long_structured_input(message)
    local_fallback = _calendar_create_fallback(message) if use_vscode_for_long_input else None
    if local_fallback and isinstance(local_fallback.get("events"), list) and local_fallback["events"]:
        return local_fallback
    long_input_policy = (
        "\nAturan sistem: input panjang/terstruktur wajib diproses oleh VS Code Agent untuk ekstraksi semantik. "
        "Jangan mengerucutkan daftar agenda panjang menjadi satu event; kembalikan seluruh item di events[]. "
        "Jika user bertanya apakah jadwal/agenda sudah masuk, set intent ke exists dan isi events[] dengan item yang perlu dicek.\n"
        if use_vscode_for_long_input
        else ""
    )
    prompt = (
        "Anda adalah router+extractor intent kalender ManOs. Jawab hanya JSON valid tanpa markdown.\n"
        f"Waktu sekarang: {now_text} (WIB, Asia/Jakarta).\n\n"
        f"{long_input_policy}"
        "Tentukan intent:\n"
        "- read: user minta LIHAT jadwal/acara yang sudah ada.\n"
        "- create: user minta BUAT event/reminder baru dengan waktu yang cukup jelas.\n"
        "- exists: user menempel daftar agenda dan bertanya apakah agenda/jadwal itu sudah masuk/ada di kalender.\n"
        "- none: bukan permintaan baca/buat kalender yang jelas.\n\n"
        "Kalau intent == create dan hanya ada satu event, isi field event (start/end WAJIB format ISO 8601 dengan offset "
        "+07:00, hitung dari waktu sekarang di atas kalau user sebut waktu relatif seperti 'besok' atau 'jam 3 sore'; "
        "kalau waktu tidak cukup jelas untuk dihitung, set intent ke none). "
        "Kalau input berisi banyak agenda, isi events sebagai array event; untuk waktu berakhiran 'selesai', pakai durasi default 1 jam. "
        "Kalau intent == exists, events boleh berisi minimal summary saja, tetapi isi start/end juga jika tersedia.\n"
        "Skema jawaban: {\"intent\":\"read|create|exists|none\",\"confidence\":0.0,"
        "\"summary\":\"string atau null\",\"start\":\"ISO8601 atau null\",\"end\":\"ISO8601 atau null\","
        "\"description\":\"string atau null\",\"location\":\"string atau null\","
        "\"events\":[{\"summary\":\"string\",\"start\":\"ISO8601\",\"end\":\"ISO8601\",\"description\":\"string atau null\",\"location\":\"string atau null\",\"timezone\":\"Asia/Jakarta\"}] atau null}\n\n"
        f"User message:\n{message}"
    )
    try:
        payload = agent_chat(prompt)
    except VSCodeBridgeError:
        if local_fallback:
            return local_fallback
        if use_vscode_for_long_input:
            return {
                "intent": "blocked",
                "confidence": 1,
                "error": "Long/structured input must be processed by VS Code Agent, but VS Code Bridge is not active at http://127.0.0.1:8787.",
            }
        return _calendar_create_fallback(message) or _calendar_read_fallback(message)
    parsed = _extract_json_object(payload.get("text") or "") if payload.get("ok") else None
    if not parsed:
        if local_fallback:
            return local_fallback
        if use_vscode_for_long_input:
            return {
                "intent": "blocked",
                "confidence": 1,
                "error": "VS Code Agent has not returned a valid extraction JSON for this long input yet.",
            }
        return _calendar_create_fallback(message) or _calendar_read_fallback(message)
    try:
        confidence = float(parsed.get("confidence", 0))
    except (TypeError, ValueError):
        confidence = 0
    intent = str(parsed.get("intent") or "none").strip()
    if intent not in {"read", "create", "exists"} or confidence < 0.55:
        if local_fallback:
            return local_fallback
        if use_vscode_for_long_input:
            return {
                "intent": "blocked",
                "confidence": 1,
                "error": "VS Code Agent is not confident yet in extracting this long input into a valid calendar intent.",
            }
        return _calendar_create_fallback(message) or _calendar_read_fallback(message)
    if use_vscode_for_long_input:
        parsed["_extractionSource"] = "vscode-long-input"
        if intent in {"create", "exists"}:
            parsed_events = parsed.get("events")
            marker_count = len(re.findall(r"\*\s*\d+\.", message or ""))
            if not isinstance(parsed_events, list) or not parsed_events or (marker_count > 1 and len(parsed_events) < marker_count):
                if local_fallback:
                    return local_fallback
                return {
                    "intent": "blocked",
                    "confidence": 1,
                    "error": "VS Code Agent has not successfully extracted all agenda items from this long input yet.",
                }
    else:
        batch_override = _calendar_batch_override(message, parsed)
        if batch_override:
            return batch_override
    return parsed

def _calendar_task_turn(message: str) -> dict:
    long_input = _is_long_structured_input(message)
    if not long_input and _is_calendar_exists_check(message):
        return _calendar_exists_check_turn(message)

    parsed = _calendar_intent_and_fields(message)
    if not parsed:
        return _deterministic_turn(
            "This request mentions calendar, but I am not sure whether you want to view schedule or create a new event with a clear time. "
            "Please be more specific, for example: \"show my schedule this week\" or \"schedule a meeting tomorrow from 2 PM to 3 PM\".",
            capability="Scheduling",
            department="operations",
            agent="Calendar Agent",
            ai_source="calendar",
        )

    if parsed.get("intent") == "blocked":
        return _deterministic_turn(
            parsed.get("error") or "Input panjang ini wajib diproses oleh VS Code Agent, tetapi ekstraksinya belum tersedia.",
            capability="Scheduling",
            department="operations",
            agent="Calendar Agent",
            ai_source="calendar-vscode-required",
        )

    status = calendar_settings_status()
    credentials_present = bool(status.get("credentials_present"))
    token_present = bool(status.get("token_present"))

    if parsed["intent"] == "exists":
        extraction_source = parsed.get("_extractionSource")
        return _calendar_exists_check_events(
            parsed.get("events") or [],
            ai_source="calendar-vscode" if extraction_source == "vscode-long-input" else "calendar",
        )

    if parsed["intent"] == "read":
        if not credentials_present:
            return _deterministic_turn(
                "ManOs could not find Google credentials for Calendar. Ask me to \"enable calendar\" to see the exact setup steps.",
                capability="Scheduling",
                department="operations",
                agent="Calendar Agent",
                ai_source="calendar",
            )
        try:
            read_window = _calendar_read_window(message)
            if read_window:
                start, end, label = read_window
                events = list_events_between(start, end, max_results=30)
                result_text = _calendar_events_text(events, label)
            else:
                events = list_upcoming_events(max_results=10)
                result_text = _calendar_events_text(events, "mendatang")
        except CalendarIntegrationError as exc:
            return _deterministic_turn(
                f"I could not read Google Calendar right now: {exc}",
                capability="Scheduling",
                department="operations",
                agent="Calendar Agent",
                ai_source="calendar",
            )
        return _deterministic_turn(
            result_text,
            capability="Scheduling",
            department="operations",
            agent="Calendar Agent",
            ai_source="calendar",
        )

    # intent == "create"
    extraction_source = parsed.get("_extractionSource")
    ai_source = "calendar-vscode" if extraction_source == "vscode-long-input" else "calendar"
    parsed_events = parsed.get("events")
    if isinstance(parsed_events, list) and parsed_events:
        lines = []
        for index, event in enumerate(parsed_events, start=1):
            location_suffix = f" at {event.get('location')}" if event.get("location") else ""
            lines.append(f"{index}. {event.get('summary')} from {event.get('start')} to {event.get('end')}{location_suffix}")
        return {
            "capability": "Scheduling",
            "department": "operations",
            "agent": "Calendar Agent",
            "objectives": ["Membuat beberapa event baru di Google Calendar", "Menunggu persetujuan sebelum menyimpan"],
            "tasks": ["Pahami daftar agenda dari pesan user", "Susun draf batch event"],
            "actionType": "create_calendar_event",
            "resultText": f"I prepared {len(parsed_events)} calendar events and they are waiting for your approval:\n" + "\n".join(lines),
            "actionPayload": {"events": parsed_events},
            "memoryProposal": None,
            "aiSource": ai_source,
        }

    summary = parsed.get("summary") or "New event"
    start = parsed.get("start")
    end = parsed.get("end")
    if not start or not end:
        return _deterministic_turn(
            f"I understand you want to create an event \"{summary}\", but the start/end time is still unclear. "
            "Please provide a more specific time, for example: \"tomorrow from 2 PM to 3 PM\".",
            capability="Scheduling",
            department="operations",
            agent="Calendar Agent",
            ai_source="calendar",
        )

    location_suffix = f" at {parsed.get('location')}" if parsed.get("location") else ""
    connector_note = " The first approval may open Google Calendar login in your browser." if credentials_present and not token_present else ""
    if not credentials_present:
        connector_note = " Google Calendar credentials are not found yet, so approval cannot save events until the connector is enabled."
    return {
        "capability": "Scheduling",
        "department": "operations",
        "agent": "Calendar Agent",
        "objectives": ["Membuat event baru di Google Calendar", "Menunggu persetujuan sebelum menyimpan"],
        "tasks": ["Pahami waktu dari pesan user", "Susun draf event"],
        "actionType": "create_calendar_event",
        "resultText": (
            f"I prepared event \"{summary}\" from {start} to {end}{location_suffix}. "
            f"The event has not been saved yet and is waiting for your approval.{connector_note}"
        ),
        "actionPayload": {
            "summary": summary,
            "start": start,
            "end": end,
            "description": parsed.get("description"),
            "location": parsed.get("location"),
        },
        "memoryProposal": None,
        "aiSource": "calendar",
    }

def _is_calendar_connector_followup(message: str, session_id: str) -> bool:
    if not re.search(r"\b(?:ya|oke|ok|lanjut|aktifkan|sambungkan|hubungkan|buat|implementasikan|setuju)\b", message or "", re.IGNORECASE):
        return False

    history_text = " ".join(str(turn.get("content") or "") for turn in recent_turns(session_id, limit=6)).lower()
    return "kalender" in history_text and any(
        marker in history_text
        for marker in (
            "connector kalender",
            "konektor kalender",
            "belum tersambung ke kalender",
            "belum diaktifkan di backend",
            "google calendar",
        )
    )

def _calendar_connector_setup_turn(message: str, session_id: str) -> dict:
    # Catatan: sebelumnya turn ini mengirim prompt "tolong buatkan scaffold-nya"
    # ke VS Code Agent lewat actionType run_new_automation. Itu tidak pernah
    # benar-benar bisa berhasil -- agent_chat() cuma memanggil VS Code
    # Language Model API (chat completion teks biasa), tanpa akses tulis
    # file sama sekali, jadi hasilnya cuma teks rencana yang tidak pernah
    # diterapkan. Sekarang connector-nya sudah benar-benar ada di kode
    # (calendar_client.py + CalendarSkill), jadi turn ini melapor status
    # yang sebenarnya, bukan menjanjikan "self-modification" yang tidak
    # pernah nyata.
    status = calendar_settings_status()
    configured = bool(status.get("token_present") and status.get("credentials_present"))
    credentials_dir = status.get("email_assistant_dir", "")

    if configured:
        result_text = (
            "Google Calendar is already connected in ManOs. Try asking \"show my schedule\" or "
            "\"schedule a meeting tomorrow from 2 PM to 3 PM\"."
        )
    elif status.get("credentials_present"):
        result_text = (
            "Google OAuth credentials are already available (shared with Gmail), but Calendar access has not been granted yet. "
            "Try asking me \"show my schedule\" - ManOs will open a browser window once to request Calendar access, then connect automatically."
        )
    else:
        result_text = (
            "The connector code is ready, but there are no usable Google OAuth credentials yet. "
            f"What you need: create an OAuth client (Desktop app type) in Google Cloud Console with Calendar API enabled, "
            f"then save credentials.json to {credentials_dir} "
            "(the same folder used by Gmail/Email Assistant). After that, ask me \"show my schedule\" - "
            "ManOs will open a browser once to request access and then connect."
        )

    return _deterministic_turn(
        result_text,
        capability="Scheduling",
        department="operations",
        agent="Calendar Agent",
        ai_source="calendar",
        objectives=["Melaporkan status koneksi Google Calendar yang sebenarnya"],
        tasks=["Cek keberadaan credentials.json dan token Calendar"],
    )
