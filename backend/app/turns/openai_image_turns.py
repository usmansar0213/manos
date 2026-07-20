"""OpenAI Images-backed visual asset generation turns."""

import re
import time
from pathlib import Path

from ..config import settings
from ..core.patterns import DEFAULT_SESSION_ID, WHITESPACE_RE
from ..core.text_utils import _public_html_url_path, _slug_filename
from ..memory.conversation_store import update_working_context
from ..openai_client import generate_image_openai

PROJECT_ROOT = Path(__file__).resolve().parents[3]
PUBLIC_GENERATED_DIR = PROJECT_ROOT / "public" / "generated"


def _image_output_format(message: str) -> tuple[str, str]:
    lower = (message or "").lower()
    if re.search(r"\b(?:png|transparan|transparent)\b", lower):
        return "png", "png"
    if re.search(r"\bwebp\b", lower):
        return "webp", "webp"
    return "jpeg", "jpg"


def _image_size(message: str) -> str:
    lower = (message or "").lower()
    if re.search(r"\b(?:banner|landscape|horizontal|youtube|slide)\b", lower):
        return "1536x1024"
    if re.search(r"\b(?:square|kotak|instagram post|feed)\b", lower):
        return "1024x1024"
    return "1024x1536"


def _image_filename(message: str, extension: str) -> str:
    explicit = re.search(r"([A-Za-z0-9._-]+\.(?:jpg|jpeg|png|webp))\b", message or "", flags=re.IGNORECASE)
    if explicit:
        name = explicit.group(1)
        return re.sub(r"\.jpeg$", ".jpg", name, flags=re.IGNORECASE)

    cleaned = re.sub(
        r"\b(?:buat(?:kan)?|bikin(?:kan)?|create|generate|tolong|dong|file|gambar|image|jpg|jpeg|png|webp|openai|images?|langsung)\b",
        " ",
        message or "",
        flags=re.IGNORECASE,
    )
    cleaned = WHITESPACE_RE.sub(" ", cleaned).strip()
    slug = _slug_filename(cleaned, fallback=f"openai-image-{int(time.time())}")
    return f"{slug}.{extension}"


def _image_prompt(message: str) -> str:
    return (
        "Create a finished, ready-to-share Indonesian visual design as a single image. "
        "If the request is for a flyer, fliyer, poster, banner, or public invitation, make it look like a real modern poster with a strong central illustration or photo-like scene, balanced typography, clear hierarchy, and polished composition. "
        "Use the user's requested theme and Indonesian context. Keep any text concise, large, and readable; avoid tiny paragraphs. "
        "No watermark, no mockup frame, no browser UI, no placeholder text. "
        f"User request: {message}"
    )


def _openai_image_generation_turn(message: str, session_id: str = DEFAULT_SESSION_ID) -> dict:
    output_format, extension = _image_output_format(message)
    size = _image_size(message)
    filename = _image_filename(message, extension)
    storage_path = PUBLIC_GENERATED_DIR / filename
    storage_file = f"public/generated/{filename}"
    public_file = _public_html_url_path(storage_file)

    try:
        image_bytes = generate_image_openai(
            _image_prompt(message),
            size=size,
            output_format=output_format,
            quality="medium",
        )
        storage_path.parent.mkdir(parents=True, exist_ok=True)
        storage_path.write_bytes(image_bytes)
        update_working_context(
            session_id,
            {
                "lastCreatedFile": public_file,
                "lastImageFile": public_file,
                "lastImageStorageFile": storage_file,
                "lastSkill": "openai-image-generation",
            },
        )
        result_text = (
            f"I generated the image directly with OpenAI Images at {public_file}. "
            f"Format: {extension.upper()}, size: {size}, model: {settings.openai_image_model}."
        )
    except RuntimeError as exc:
        result_text = f"I could not generate the image via OpenAI Images right now: {exc}"

    return {
        "capability": "Automation",
        "department": "platform",
        "agent": "OpenAI Images Agent",
        "objectives": ["Membuat gambar langsung dari prompt"],
        "tasks": ["Panggil OpenAI Images API", "Simpan file ke public/generated", "Kembalikan link gambar"],
        "actionType": None,
        "resultText": result_text,
        "memoryProposal": None,
        "aiSource": "openai-images",
    }
