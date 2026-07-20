"""Low-level, dependency-free text/formatting helpers shared by the turn
builders in app/turns/*.py. Nothing here talks to Gemini, Gmail, VS Code
Bridge, or the memory store -- keeping this module free of those imports is
what lets every other module import from here without circular deps.
"""

import html
import json
import re

from .patterns import (
    ATTACHMENT_TEXT_EXTENSIONS,
    BULLET_RE,
    MAX_ATTACHMENT_TEXT_CHARS,
    MOJIBAKE_REPLACEMENTS,
    URL_RE,
    WHITESPACE_RE,
    ZERO_WIDTH_RE,
)


def _public_html_storage_path(file_path: str) -> str:
    normalized = (file_path or "").replace("\\", "/").lstrip("/")
    if normalized.startswith("public/"):
        return normalized
    if normalized.startswith("generated/"):
        return f"public/{normalized}"
    return normalized

def _public_html_url_path(file_path: str) -> str:
    normalized = (file_path or "").replace("\\", "/").lstrip("/")
    if normalized.startswith("public/"):
        normalized = normalized[len("public/"):]
    return normalized

def _repair_mojibake(value: str) -> str:
    if not value or not any("\u0080" <= char <= "\u009f" or char == "â" for char in value):
        return value
    try:
        return value.encode("latin-1").decode("utf-8")
    except UnicodeError:
        return value

def _clean_email_text(value: str, limit: int = 180) -> str:
    text = _repair_mojibake(html.unescape(value or ""))
    for broken, replacement in MOJIBAKE_REPLACEMENTS.items():
        text = text.replace(broken, replacement)
    text = URL_RE.sub(" ", text)
    text = ZERO_WIDTH_RE.sub(" ", text)
    text = BULLET_RE.sub("-", text)
    text = WHITESPACE_RE.sub(" ", text).strip()
    if len(text) <= limit:
        return text
    return text[:limit].rsplit(" ", 1)[0] + "..."

def _safe_filename(value: str) -> str:
    filename = (value or "attachment").replace("\\", "/").split("/")[-1].strip()
    filename = re.sub(r"[^A-Za-z0-9._ -]+", "_", filename)
    return filename or "attachment"

def _slug_filename(value: str, fallback: str = "generated-html") -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", (value or "").lower()).strip("-")
    return slug or fallback

def _infer_generated_html_filename(message: str, html_content: str = "") -> str:
    explicit = re.search(r"([A-Za-z0-9._-]+\.html)\b", message or "", flags=re.IGNORECASE)
    if explicit:
        return explicit.group(1)

    text = re.sub(
        r"\b(?:buat(?:kan)?|bikin(?:kan)?|create|generate|tolong|dong|file|html|website|page|halaman|form|formulir|pendaftaran|pendapftaran|ppdb|registrasi|registration)\b",
        " ",
        message or "",
        flags=re.IGNORECASE,
    )
    text = WHITESPACE_RE.sub(" ", text).strip()
    if text:
        return f"{_slug_filename(text)}.html"

    title = re.search(r"<title[^>]*>(.*?)</title>", html_content or "", flags=re.IGNORECASE | re.DOTALL)
    if title:
        return f"{_slug_filename(_strip_html_to_text(title.group(1), limit=120))}.html"
    return "generated-html.html"

def _strip_manos_command_frame(message: str) -> str:
    match = re.match(r"^\s*(?:manos|manus)\b[\s,.:;-]*(.*?)[\s,.:;-]*\b(?:ya|ok|go|gass|yo)\b[\s.!?]*$", message or "", flags=re.IGNORECASE)
    if not match:
        return message or ""
    command = re.sub(r"^[\s,.:;-]+|[\s,.:;-]+$", "", match.group(1)).strip()
    return command or (message or "")

def _is_english_message(message: str) -> bool:
    text = WHITESPACE_RE.sub(" ", message or "").strip().lower()
    if not text:
        return False
    english_hits = re.findall(
        r"\b(?:what|who|where|when|why|how|is|are|am|can|could|would|should|do|does|did|"
        r"your|you|my|me|name|schedule|email|message|please|thanks|thank|hello|hi)\b",
        text,
        flags=re.IGNORECASE,
    )
    indonesian_hits = re.findall(
        r"\b(?:apa|siapa|dimana|di mana|kapan|kenapa|bagaimana|bisa|kamu|anda|saya|aku|"
        r"nama|jadwal|email|pesan|tolong|terima|kasih|halo)\b",
        text,
        flags=re.IGNORECASE,
    )
    return len(english_hits) >= max(1, len(indonesian_hits) + 1)

def _extract_json_object(value: str) -> dict | None:
    text = (value or "").strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text, flags=re.IGNORECASE).strip()
        text = re.sub(r"\s*```$", "", text).strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", text, flags=re.DOTALL)
        if not match:
            return None
        try:
            return json.loads(match.group(0))
        except json.JSONDecodeError:
            return None

def _strip_html_to_text(value: str, limit: int = 800) -> str:
    text = re.sub(r"<script\b[^>]*>.*?</script>", " ", value or "", flags=re.IGNORECASE | re.DOTALL)
    text = re.sub(r"<style\b[^>]*>.*?</style>", " ", text, flags=re.IGNORECASE | re.DOTALL)
    text = re.sub(r"<[^>]+>", " ", text)
    text = _repair_mojibake(WHITESPACE_RE.sub(" ", html.unescape(text)).strip())
    if len(text) <= limit:
        return text
    return text[:limit].rsplit(" ", 1)[0] + "..."

def _extract_simple_hint(message: str, keywords: tuple[str, ...]) -> str | None:
    pattern = r"\b(?:" + "|".join(re.escape(item) for item in keywords) + r")\b\s*[:\-]?\s*(.+)$"
    match = re.search(pattern, message or "", re.IGNORECASE)
    if not match:
        return None
    hint = re.sub(r"\b(?:email|e-mail|gmail|inbox|surat|terbaru|terakhir|tolong|dong|ya)\b", " ", match.group(1), flags=re.IGNORECASE)
    hint = re.sub(
        r"\b(?:nomor|no\.?|number|ke)\s*(?:ke-)?(?:\d{1,2}|satu|pertama|one|first|dua|kedua|two|second|tiga|ketiga|three|third|empat|keempat|four|fourth|lima|kelima|five|fifth|enam|keenam|six|sixth|tujuh|ketujuh|seven|seventh|delapan|kedelapan|eight|eighth|sembilan|kesembilan|nine|ninth|sepuluh|kesepuluh|ten|tenth)\b.*$",
        " ",
        hint,
        flags=re.IGNORECASE,
    )
    return WHITESPACE_RE.sub(" ", hint).strip(" :'\"") or None
