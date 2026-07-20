"""Media playback intent handling: query extraction/normalisation from the
message and session context, local music/video file lookup, and YouTube/
Spotify URL resolution."""

import logging
import os
import re
import time
from pathlib import Path
from urllib.parse import quote, unquote_plus
from urllib.request import Request as UrlRequest, urlopen

from ..memory.conversation_store import get_working_context, recent_turns, update_working_context
from ..core.patterns import MUSIC_EXTENSIONS, VIDEO_EXTENSIONS, WHITESPACE_RE


def _media_query_from_message(message: str) -> str:
    cleaned = re.sub(
        r"\b(?:tolong|dong|ya|putar(?:kan)?|mainkan|play|buka|nyalakan|setel|cari(?:kan)?|temukan|musik|lagu|video|youtube|spotify|mp3|mp4|media|di|dan|dengan|berjudul|judul(?:nya)?|lagi)\b",
        " ",
        message or "",
        flags=re.IGNORECASE,
    )
    query = WHITESPACE_RE.sub(" ", cleaned).strip(" :'\".,!?;()[]{}")
    return _normalize_media_query(query)

def _normalize_media_query(query: str) -> str:
    normalized = WHITESPACE_RE.sub(" ", query or "").strip(" :'\".,!?;()[]{}")
    normalized = re.sub(r"\bcara\s+muda\b", "Darah Muda", normalized, flags=re.IGNORECASE)
    return WHITESPACE_RE.sub(" ", normalized).strip(" :'\".,!?;()[]{}")

def _last_media_query_from_history(session_id: str) -> str | None:
    working_context = get_working_context(session_id)
    last_media = working_context.get("lastMedia") or {}
    last_query = _normalize_media_query(str(last_media.get("query") or ""))
    if last_query:
        return last_query

    for turn in reversed(recent_turns(session_id, limit=10)):
        if turn.get("actionType") != "open_media" and turn.get("aiSource") != "media-router":
            continue
        content = str(turn.get("content") or "")
        match = re.search(r"YouTube search:\s*(.+?)(?:\.\s+I need|$)", content, re.IGNORECASE)
        if match:
            return _normalize_media_query(match.group(1))
    return None

def _has_recent_media_context(session_id: str) -> bool:
    if _last_media_query_from_history(session_id):
        return True
    return any(turn.get("actionType") == "open_media" or turn.get("aiSource") == "media-router" for turn in recent_turns(session_id, limit=8))

def _media_query_with_context(message: str, session_id: str | None = None) -> str:
    query = _media_query_from_message(message)
    if not session_id:
        return query

    last_query = _last_media_query_from_history(session_id)
    if not last_query:
        return query
    if not query:
        return last_query
    if "rhoma irama" in last_query.lower() and "rhoma irama" not in query.lower():
        return f"Rhoma Irama {query}"
    return query

def _remember_media_context(session_id: str, result: dict) -> None:
    payload = result.get("actionPayload") or {}
    url = str(payload.get("url") or "")
    query = _normalize_media_query(str(payload.get("query") or ""))
    if "search_query=" in url:
        query = _normalize_media_query(unquote_plus(url.split("search_query=", 1)[1]))
    update_working_context(session_id, {"lastMedia": {"query": query, "mediaType": payload.get("mediaType"), "url": url or None}})

def _youtube_watch_url_for_query(query: str) -> str | None:
    if not query:
        return None
    search_url = f"https://www.youtube.com/results?search_query={quote(query)}"
    try:
        request = UrlRequest(
            search_url,
            headers={
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/126 Safari/537.36",
                "Accept-Language": "id-ID,id;q=0.9,en-US;q=0.8,en;q=0.7",
            },
        )
        with urlopen(request, timeout=6) as response:
            html_text = response.read(2_000_000).decode("utf-8", errors="ignore")
    except Exception as exc:  # noqa: BLE001 - media router falls back to search page
        logging.info("YouTube video resolve failed for %r: %s", query, exc)
        return None

    seen = set()
    for video_id in re.findall(r'"videoId"\s*:\s*"([A-Za-z0-9_-]{11})"', html_text):
        if video_id in seen:
            continue
        seen.add(video_id)
        return f"https://www.youtube.com/watch?v={video_id}&autoplay=1"
    return None

def _media_search_dirs(media_type: str) -> list[Path]:
    home = Path(os.environ.get("USERPROFILE") or str(Path.home()))
    candidates = [home / "Downloads"]
    if media_type == "video":
        candidates.insert(0, home / "Videos")
    else:
        candidates.insert(0, home / "Music")
    candidates.append(Path("C:/Manos/manos-app/workspace"))
    return [path for path in candidates if path.exists() and path.is_dir()]

def _latest_media_file(media_type: str) -> Path | None:
    extensions = VIDEO_EXTENSIONS if media_type == "video" else MUSIC_EXTENSIONS
    newest: tuple[float, Path] | None = None
    deadline = time.monotonic() + 5
    for folder in _media_search_dirs(media_type):
        try:
            for root, dirs, names in os.walk(folder):
                dirs[:] = [item for item in dirs if item not in {"node_modules", ".git", ".venv", "__pycache__"}]
                for name in names:
                    if time.monotonic() > deadline:
                        return newest[1] if newest else None
                    path = Path(root) / name
                    if path.suffix.lower() not in extensions:
                        continue
                    try:
                        mtime = path.stat().st_mtime
                    except OSError:
                        continue
                    if newest is None or mtime > newest[0]:
                        newest = (mtime, path)
        except OSError:
            continue
    return newest[1] if newest else None

def _media_play_turn(message: str, session_id: str | None = None) -> dict:
    lower = (message or "").lower()
    media_type = "video" if re.search(r"\b(?:video|mp4|mkv|webm|avi|youtube)\b", lower) else "music"
    query = _media_query_with_context(message, session_id)

    if "spotify" in lower:
        url = "https://open.spotify.com/search" + (f"/{quote(query)}" if query else "")
        target_text = f"Spotify search: {query}" if query else "Spotify"
    elif query and not re.search(r"\b(?:terbaru|terakhir|lokal|file|download|downloads|folder)\b", lower):
        url = _youtube_watch_url_for_query(query) or f"https://www.youtube.com/results?search_query={quote(query)}"
        target_text = f"YouTube video: {query}" if "watch?v=" in url else f"YouTube search: {query}"
    else:
        file_path = _latest_media_file(media_type)
        if not file_path:
            fallback_query = query or ("musik" if media_type == "music" else "video")
            url = _youtube_watch_url_for_query(fallback_query) or f"https://www.youtube.com/results?search_query={quote(fallback_query)}"
            target_text = f"YouTube video: {fallback_query}" if "watch?v=" in url else f"YouTube search: {fallback_query}"
        else:
            return {
                "capability": "Automation",
                "department": "platform",
                "agent": "Media Agent",
                "objectives": ["Membuka file media lokal setelah approval"],
                "tasks": ["Cari file media terbaru di folder umum", "Minta approval sebelum membuka aplikasi eksternal"],
                "actionType": "open_media",
                "resultText": f"I found the latest {media_type} file: {file_path}. I need your approval before opening it.",
                "actionPayload": {"mediaType": media_type, "path": str(file_path)},
                "memoryProposal": None,
                "aiSource": "media-router",
            }

    return {
        "capability": "Automation",
        "department": "platform",
        "agent": "Media Agent",
        "objectives": ["Membuka media web setelah approval"],
        "tasks": ["Buat URL media", "Minta approval sebelum membuka browser/aplikasi eksternal"],
        "actionType": "open_media",
        "resultText": f"I am ready to open {target_text}. I need your approval before opening an external browser/application.",
        "actionPayload": {"mediaType": media_type, "url": url, "query": query},
        "memoryProposal": None,
        "aiSource": "media-router",
    }

def _media_control_turn(message: str) -> dict:
    return _deterministic_turn(
        "Pause/resume/volume media controls are not enabled in this MVP yet. For now, I can open local music/video, YouTube, or Spotify after approval.",
        capability="Automation",
        department="platform",
        agent="Media Agent",
        ai_source="media-router",
    )
