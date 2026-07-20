"""Realtime web-info lookups: football schedules (World Cup + local clubs via
ESPN), weather, FX rates, stock quotes, and news -- all deterministic (no
LLM reasoning), reached only after `_web_info_intent` classifies the message.
"""

import json
import re
from datetime import datetime, timedelta, timezone
from urllib.error import URLError
from urllib.parse import quote
from urllib.request import Request as UrlRequest, urlopen
import xml.etree.ElementTree as ET

from ..core.patterns import WHITESPACE_RE
from ..core.text_utils import _extract_simple_hint
from ..core.turn_helpers import _deterministic_turn


def _fetch_espn_world_cup_events(date_code: str) -> list[dict]:
    url = f"https://site.api.espn.com/apis/site/v2/sports/soccer/fifa.world/scoreboard?dates={date_code}"
    request = UrlRequest(url, headers={"User-Agent": "ManOs/0.1 local schedule lookup"})
    try:
        with urlopen(request, timeout=25) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except (OSError, URLError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"Failed to fetch ESPN schedule: {exc}") from exc
    return payload.get("events") or []

def _event_local_datetime(event: dict) -> datetime | None:
    raw_date = event.get("date")
    if not raw_date:
        return None
    try:
        event_utc = datetime.fromisoformat(raw_date.replace("Z", "+00:00"))
    except ValueError:
        return None
    return event_utc.astimezone(timezone(timedelta(hours=7), "WIB"))

def _event_match_name(event: dict) -> str:
    competitions = event.get("competitions") or []
    competitors = (competitions[0].get("competitors") if competitions else []) or []
    teams = []
    for competitor in sorted(competitors, key=lambda item: 0 if item.get("homeAway") == "away" else 1):
        team = competitor.get("team") or {}
        teams.append(team.get("displayName") or team.get("shortDisplayName") or team.get("name"))
    teams = [team for team in teams if team]
    return " vs ".join(teams) if len(teams) >= 2 else (event.get("name") or "Match")

def _event_venue_text(event: dict) -> str:
    competitions = event.get("competitions") or []
    venue = (competitions[0].get("venue") if competitions else {}) or {}
    parts = [venue.get("fullName"), (venue.get("address") or {}).get("city")]
    return ", ".join(part for part in parts if part)

def _event_competitors(event: dict) -> list[dict]:
    competitions = event.get("competitions") or []
    return (competitions[0].get("competitors") if competitions else []) or []

def _event_score_line(event: dict) -> str:
    competitors = sorted(_event_competitors(event), key=lambda item: 0 if item.get("homeAway") == "away" else 1)
    parts = []
    winner = None
    for competitor in competitors:
        team = competitor.get("team") or {}
        name = team.get("shortDisplayName") or team.get("displayName") or team.get("name") or "Tim"
        score = competitor.get("score")
        parts.append(f"{name} {score if score is not None else '-'}")
        if competitor.get("winner"):
            winner = name
    score_text = " - ".join(parts) if parts else _event_match_name(event)
    return f"{score_text}; winner: {winner}" if winner else f"{score_text}; no final winner yet"

def _football_world_cup_schedule_turn(message: str) -> dict:
    jakarta = timezone(timedelta(hours=7), "WIB")
    now = datetime.now(jakarta)
    text = message or ""
    wants_tonight = bool(re.search(r"\b(?:nanti\s+malam|malam\s+ini|tonight)\b", text, re.IGNORECASE))

    if wants_tonight:
        window_start = now.replace(hour=18, minute=0, second=0, microsecond=0)
        window_end = (window_start + timedelta(hours=12))
        label = "nanti malam sampai dini hari WIB"
    else:
        window_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
        window_end = window_start + timedelta(days=2)
        label = "terdekat dalam 48 jam WIB"

    date_codes = sorted({
        window_start.strftime("%Y%m%d"),
        window_end.strftime("%Y%m%d"),
        now.strftime("%Y%m%d"),
        (now + timedelta(days=1)).strftime("%Y%m%d"),
    })

    events = []
    errors = []
    for date_code in date_codes:
        try:
            events.extend(_fetch_espn_world_cup_events(date_code))
        except RuntimeError as exc:
            errors.append(str(exc))

    unique_events = {}
    for event in events:
        event_id = event.get("id") or f"{event.get('date')}:{event.get('name')}"
        unique_events[event_id] = event

    scheduled_events = []
    for event in unique_events.values():
        local_dt = _event_local_datetime(event)
        if not local_dt or not (window_start <= local_dt <= window_end):
            continue
        scheduled_events.append((local_dt, event))
    scheduled_events.sort(key=lambda item: item[0])

    if scheduled_events:
        lines = []
        for index, (local_dt, event) in enumerate(scheduled_events[:5], start=1):
            venue = _event_venue_text(event)
            venue_text = f" - {venue}" if venue else ""
            status = ((event.get("status") or {}).get("type") or {}).get("description") or "Scheduled"
            lines.append(
                f"{index}. {_event_match_name(event)} - {local_dt.strftime('%A, %d %B %Y %H:%M')} WIB ({status}){venue_text}"
            )
        result_text = f"2026 World Cup schedule {label} based on ESPN:\n" + "\n".join(lines)
    elif errors and len(errors) == len(date_codes):
        result_text = "I could not fetch the World Cup schedule from ESPN right now: " + errors[0]
    else:
        result_text = f"I could not find 2026 World Cup matches {label} on the ESPN scoreboard."

    return {
        "capability": "Research",
        "department": "research",
        "agent": "World Cup Schedule Tool",
        "objectives": ["Mengecek jadwal pertandingan Piala Dunia 2026", "Mengubah jam pertandingan ke WIB"],
        "tasks": ["Ambil scoreboard ESPN", "Filter waktu sesuai permintaan", "Tampilkan jadwal terstruktur"],
        "actionType": None,
        "resultText": result_text,
        "memoryProposal": None,
        "aiSource": "espn",
    }

def _football_world_cup_result_window(message: str) -> tuple[datetime, datetime, str]:
    jakarta = timezone(timedelta(hours=7), "WIB")
    now = datetime.now(jakarta)
    text = message or ""
    if re.search(r"\b(?:tadi\s+malam|semalam|last\s+night)\b", text, re.IGNORECASE):
        start = (now - timedelta(days=1)).replace(hour=18, minute=0, second=0, microsecond=0)
        end = now.replace(hour=6, minute=0, second=0, microsecond=0)
        if now.hour < 6:
            start = now.replace(hour=18, minute=0, second=0, microsecond=0) - timedelta(days=1)
            end = now.replace(hour=6, minute=0, second=0, microsecond=0)
        return start, end, "tadi malam sampai dini hari WIB"
    if re.search(r"\b(?:hari\s+ini|today)\b", text, re.IGNORECASE):
        start = now.replace(hour=0, minute=0, second=0, microsecond=0)
        return start, start + timedelta(days=1), "hari ini WIB"
    start = now - timedelta(days=2)
    return start, now, "48 jam terakhir WIB"

def _football_world_cup_result_turn(message: str) -> dict:
    window_start, window_end, label = _football_world_cup_result_window(message)
    date_codes = sorted({
        window_start.strftime("%Y%m%d"),
        window_end.strftime("%Y%m%d"),
        (window_start + timedelta(days=1)).strftime("%Y%m%d"),
    })

    events = []
    errors = []
    for date_code in date_codes:
        try:
            events.extend(_fetch_espn_world_cup_events(date_code))
        except RuntimeError as exc:
            errors.append(str(exc))

    unique_events = {}
    for event in events:
        event_id = event.get("id") or f"{event.get('date')}:{event.get('name')}"
        unique_events[event_id] = event

    result_events = []
    for event in unique_events.values():
        local_dt = _event_local_datetime(event)
        if not local_dt or not (window_start <= local_dt <= window_end):
            continue
        status_type = ((event.get("status") or {}).get("type") or {})
        if status_type.get("completed") or str(status_type.get("state") or "").lower() in {"post", "in"}:
            result_events.append((local_dt, event))
    result_events.sort(key=lambda item: item[0])

    if result_events:
        lines = []
        for index, (local_dt, event) in enumerate(result_events[:6], start=1):
            status = ((event.get("status") or {}).get("type") or {}).get("description") or "Result"
            lines.append(
                f"{index}. {_event_match_name(event)} - {local_dt.strftime('%d %B %Y %H:%M')} WIB ({status}): {_event_score_line(event)}"
            )
        result_text = f"World Cup match results {label} based on ESPN:\n" + "\n".join(lines)
    elif errors and len(errors) == len(date_codes):
        result_text = "I could not fetch World Cup results from ESPN right now: " + errors[0]
    else:
        result_text = f"I could not find World Cup match results {label} on the ESPN scoreboard."

    return _deterministic_turn(
        result_text,
        capability="Research",
        department="research",
        agent="World Cup Result Tool",
        ai_source="espn",
    )

def _fetch_json_url(url: str, timeout: int = 12) -> dict:
    request = UrlRequest(url, headers={"User-Agent": "ManOs/0.1 realtime lookup"})
    with urlopen(request, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8"))

def _weather_turn(message: str) -> dict:
    location = _extract_simple_hint(message, ("di", "kota", "untuk")) or "Jakarta"
    try:
        payload = _fetch_json_url(f"https://wttr.in/{quote(location)}?format=j1")
        current = (payload.get("current_condition") or [{}])[0]
        result_text = f"Weather in {location}: {current.get('temp_C')}°C, {((current.get('weatherDesc') or [{}])[0].get('value') or 'condition unavailable')}, humidity {current.get('humidity')}%, wind {current.get('windspeedKmph')} km/h."
        source = "wttr.in"
    except Exception as exc:  # noqa: BLE001
        result_text = f"I could not fetch realtime weather right now: {exc}"
        source = "web-fallback"
    return _deterministic_turn(result_text, capability="Research", department="research", agent="Weather Tool", ai_source=source)

def _prayer_location_from_message(message: str) -> str:
    location = _extract_simple_hint(message, ("di", "kota", "untuk"))
    if not location:
        return "Jakarta"
    cleaned = re.sub(r"\b(?:hari\s+ini|today|besok|jadwal|waktu|jam|sholat|shalat|salat|prayer)\b", " ", location, flags=re.IGNORECASE)
    return WHITESPACE_RE.sub(" ", cleaned).strip(" ,.-") or "Jakarta"

def _prayer_schedule_turn(message: str) -> dict:
    location = _prayer_location_from_message(message)
    today_wib = datetime.now(timezone(timedelta(hours=7))).date()
    date_text = today_wib.strftime("%d-%m-%Y")
    try:
        payload = _fetch_json_url(
            f"https://api.aladhan.com/v1/timingsByCity/{date_text}?city={quote(location)}&country=Indonesia&method=20",
            timeout=12,
        )
        timings = ((payload.get("data") or {}).get("timings") or {})
        wanted = [
            ("Subuh", "Fajr"),
            ("Dzuhur", "Dhuhr"),
            ("Ashar", "Asr"),
            ("Maghrib", "Maghrib"),
            ("Isya", "Isha"),
        ]
        lines = [f"- {label}: {timings.get(key, '-')}" for label, key in wanted]
        result_text = f"Prayer schedule for {location} today ({today_wib.strftime('%d %B %Y')}) based on Aladhan:\n" + "\n".join(lines)
        source = "aladhan"
    except Exception as exc:  # noqa: BLE001
        result_text = f"I could not fetch realtime prayer schedule right now: {exc}"
        source = "web-fallback"
    return _deterministic_turn(result_text, capability="Research", department="research", agent="Prayer Schedule Tool", ai_source=source)

def _fx_turn(message: str) -> dict:
    upper = (message or "").upper()
    base = "USD" if "USD" in upper or "DOLLAR" in upper or "DOLAR" in upper else "EUR" if "EUR" in upper else "USD"
    target = "IDR" if "IDR" in upper or "RUPIAH" in upper or base != "IDR" else "USD"
    try:
        payload = _fetch_json_url(f"https://api.frankfurter.app/latest?from={base}&to={target}")
        rate = payload.get("rates", {}).get(target)
        result_text = f"Exchange rate {base} to {target} based on Frankfurter: 1 {base} = {rate} {target} (date {payload.get('date')})."
        source = "frankfurter"
    except Exception as exc:  # noqa: BLE001
        result_text = f"I could not fetch realtime exchange rate right now: {exc}"
        source = "web-fallback"
    return _deterministic_turn(result_text, capability="Research", department="research", agent="FX Rate Tool", ai_source=source)

def _stock_symbol_from_message(message: str) -> str:
    upper = (message or "").upper()
    for symbol in ("BBCA", "BBRI", "TLKM", "ASII", "TSLA", "AAPL", "GOOGL", "MSFT", "NVDA"):
        if symbol in upper:
            return f"{symbol}.JK" if symbol in {"BBCA", "BBRI", "TLKM", "ASII"} else symbol
    return "^JKSE" if "IHSG" in upper else "^JKSE"

def _stock_turn(message: str) -> dict:
    symbol = _stock_symbol_from_message(message)
    try:
        payload = _fetch_json_url(f"https://query1.finance.yahoo.com/v8/finance/chart/{quote(symbol)}?range=1d&interval=1d")
        result = (payload.get("chart", {}).get("result") or [{}])[0]
        meta = result.get("meta", {})
        price = meta.get("regularMarketPrice") or meta.get("previousClose")
        currency = meta.get("currency") or ""
        result_text = f"Market price for {symbol}: {price} {currency} based on Yahoo Finance."
        source = "yahoo-finance"
    except Exception as exc:  # noqa: BLE001
        result_text = f"I could not fetch realtime stock data right now: {exc}"
        source = "web-fallback"
    return _deterministic_turn(result_text, capability="Research", department="research", agent="Stock Quote Tool", ai_source=source)

def _football_club_query(message: str) -> str:
    known_clubs = (
        "persib", "persija", "persebaya", "arema", "bali united", "psm", "pss",
        "borneo fc", "madura united",
    )
    lowered = WHITESPACE_RE.sub(" ", (message or "").lower())
    for club in known_clubs:
        if club in lowered:
            return club
    cleaned = re.sub(r"\b(?:kapan|jadwal|main|bermain|tanding|pertandingan|lawan|cek|tolong|dong)\b", " ", lowered, flags=re.IGNORECASE)
    return WHITESPACE_RE.sub(" ", cleaned).strip() or "liga 1 indonesia"

def _parse_espn_date(date_text: str | None) -> datetime | None:
    if not date_text:
        return None
    normalized = date_text.replace("Z", "+00:00")
    try:
        return datetime.fromisoformat(normalized).astimezone(timezone(timedelta(hours=7)))
    except ValueError:
        return None

def _football_club_schedule_turn(message: str) -> dict:
    query = _football_club_query(message)
    try:
        search_payload = _fetch_json_url(f"https://site.web.api.espn.com/apis/search/v2?query={quote(query)}&limit=10")
        teams = []
        for section in search_payload.get("sections", []) or []:
            for item in section.get("contents", []) or []:
                if item.get("type") == "team" or "team" in str(item.get("link", "")).lower():
                    teams.append(item)
        if not teams:
            raise ValueError(f"team '{query}' not found on ESPN")

        team = teams[0]
        team_id = team.get("id") or team.get("uid", "").split(":")[-1]
        sport = team.get("sport") or "soccer"
        league = team.get("league") or team.get("leagueAbbrev") or "idn.1"
        display_name = team.get("displayName") or team.get("name") or query.title()
        schedule_payload = _fetch_json_url(f"https://site.api.espn.com/apis/site/v2/sports/{sport}/{league}/teams/{team_id}/schedule")
        events = schedule_payload.get("events", []) or []
        now_wib = datetime.now(timezone(timedelta(hours=7)))
        upcoming = []
        for event in events:
            event_time = _parse_espn_date(event.get("date"))
            if event_time and event_time >= now_wib:
                upcoming.append((event_time, event))
        upcoming.sort(key=lambda item: item[0])
        if upcoming:
            lines = []
            for index, (event_time, event) in enumerate(upcoming[:3], start=1):
                lines.append(f"{index}. {event.get('name') or event.get('shortName') or 'Match'} - {event_time.strftime('%d %B %Y %H:%M')} WIB")
            result_text = f"Upcoming schedule for {display_name} based on ESPN:\n" + "\n".join(lines)
        elif events:
            dated_events = [(_parse_espn_date(event.get("date")), event) for event in events]
            dated_events = [(event_time, event) for event_time, event in dated_events if event_time]
            dated_events.sort(key=lambda item: item[0], reverse=True)
            if dated_events:
                event_time, event = dated_events[0]
                result_text = f"I could not find the next schedule for {display_name} on ESPN. Last recorded event: {event.get('name') or event.get('shortName')} at {event_time.strftime('%d %B %Y %H:%M')} WIB."
            else:
                result_text = f"I found {display_name}, but ESPN has not provided readable schedule dates yet."
        else:
            result_text = f"I found {display_name}, but there is no available match schedule from ESPN yet."
        source = "espn-club-schedule"
    except Exception as exc:  # noqa: BLE001
        try:
            request = UrlRequest(
                f"https://news.google.com/rss/search?q={quote('jadwal ' + query + ' pertandingan berikutnya')}&hl=id&gl=ID&ceid=ID:id",
                headers={"User-Agent": "ManOs/0.1 football schedule lookup"},
            )
            with urlopen(request, timeout=12) as response:
                root = ET.fromstring(response.read())
            items = root.findall("./channel/item")[:5]
            if not items:
                raise ValueError("no Google News RSS results")
            lines = [f"{index}. {item.findtext('title') or 'Untitled'}" for index, item in enumerate(items, start=1)]
            result_text = (
                f"I could not find official schedule for {query.title()} from ESPN ({exc}). "
                "Here are the latest web results you can check:\n" + "\n".join(lines)
            )
            source = "google-news-rss"
        except Exception as rss_exc:  # noqa: BLE001
            result_text = f"I could not fetch club schedule from the web right now: {exc}; RSS fallback also failed: {rss_exc}"
            source = "web-fallback"
    return _deterministic_turn(result_text, capability="Research", department="research", agent="Football Schedule Tool", ai_source=source)

def _news_turn(message: str) -> dict:
    query = _extract_simple_hint(message, ("tentang", "news", "berita")) or "Indonesia"
    try:
        request = UrlRequest(f"https://news.google.com/rss/search?q={quote(query)}&hl=id&gl=ID&ceid=ID:id", headers={"User-Agent": "ManOs/0.1 news lookup"})
        with urlopen(request, timeout=12) as response:
            root = ET.fromstring(response.read())
        items = root.findall("./channel/item")[:5]
        lines = [f"{index}. {item.findtext('title') or 'Untitled'}" for index, item in enumerate(items, start=1)]
        result_text = f"Latest news about {query} from Google News RSS:\n" + ("\n".join(lines) if lines else "No news items found yet.")
        source = "google-news-rss"
    except Exception as exc:  # noqa: BLE001
        result_text = f"I could not fetch realtime news right now: {exc}"
        source = "web-fallback"
    return _deterministic_turn(result_text, capability="Research", department="research", agent="News Tool", ai_source=source)
