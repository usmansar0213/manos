"""
Chief Agent reasoning layer -- memanggil GPT-5.6 lewat OpenAI API.

Mengikuti kontrak JSON yang PERSIS SAMA dengan gemini_client.chief_agent_reason()
(lihat SYSTEM_INSTRUCTION/CAPABILITIES/ACTION_TYPES yang diimpor dari sana),
supaya frontend ManOs (Goal -> Objective -> Task, Approval Engine) tidak perlu
tahu model mana yang sedang menjawab -- hanya field "aiSource" yang berbeda.

Kenapa GPT-5.6 jadi jalur reasoning utama ManOs (lihat pemanggilnya di
app/turns/vscode_turns.py::_vscode_agent_turn): dari tiga opsi reasoning yang
ManOs punya -- VS Code Bridge (butuh VS Code + extension lokal jalan), Gemini
via Vertex AI (butuh project GCP + kredensial ADC/service-account) -- GPT-5.6
adalah satu-satunya yang hanya butuh satu API key untuk langsung jalan. Itu
sengaja: ManOs harus bisa dites end-to-end oleh siapa pun yang punya
OPENAI_API_KEY, tanpa setup infrastruktur cloud tambahan.
"""

import json
import logging
import re
import uuid
import urllib.error
import urllib.request

from .config import settings
from .gemini_client import ACTION_TYPES, CAPABILITIES, SYSTEM_INSTRUCTION, _parse_model_json

logger = logging.getLogger("manos.openai_client")


def _configuration_error() -> str | None:
    if not settings.openai_api_key:
        return (
            "OPENAI_API_KEY belum diisi. Isi backend/.env dengan API key OpenAI Anda "
            "(dengan akses GPT-5.6) sebelum jalur reasoning ini bisa dipakai."
        )
    return None


def openai_configured() -> bool:
    return _configuration_error() is None


def _supports_custom_temperature(model: str) -> bool:
    # Current GPT-5.x Chat Completions models reject non-default temperature.
    return not model.startswith("gpt-5")


def _call_openai_chat(
    system_instruction: str,
    user_payload: dict,
    *,
    max_tokens: int = 1024,
    temperature: float | None = 0.2,
    model: str | None = None,
) -> str:
    error = _configuration_error()
    if error:
        raise RuntimeError(error)

    url = settings.openai_base_url.rstrip("/") + "/chat/completions"
    selected_model = model or settings.openai_model
    body = {
        "model": selected_model,
        "messages": [
            {"role": "system", "content": system_instruction},
            {"role": "user", "content": json.dumps(user_payload, ensure_ascii=False)},
        ],
        "max_completion_tokens": max_tokens,
        "response_format": {"type": "json_object"},
    }
    if temperature is not None and _supports_custom_temperature(selected_model):
        body["temperature"] = temperature
    request = urllib.request.Request(
        url,
        data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {settings.openai_api_key}",
            "Content-Type": "application/json",
        },
        method="POST",
    )

    try:
        with urllib.request.urlopen(request, timeout=settings.openai_timeout_seconds) as response:
            raw = response.read().decode("utf-8")
    except urllib.error.HTTPError as exc:
        error_body = exc.read().decode("utf-8", errors="replace")[:500]
        raise RuntimeError(f"OpenAI API HTTP {exc.code}: {error_body}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"OpenAI API tidak bisa dihubungi: {exc.reason}") from exc

    data = json.loads(raw)
    choices = data.get("choices") or []
    if not choices:
        raise RuntimeError("OpenAI API tidak mengembalikan choices")
    content = ((choices[0].get("message") or {}).get("content") or "").strip()
    if not content:
        raise RuntimeError("OpenAI API mengembalikan content kosong")
    return content


def _multipart_form_data(fields: dict[str, str], files: dict[str, tuple[str, bytes, str]]) -> tuple[bytes, str]:
    boundary = f"----manos-openai-{uuid.uuid4().hex}"
    chunks: list[bytes] = []

    for name, value in fields.items():
        chunks.extend(
            [
                f"--{boundary}\r\n".encode("utf-8"),
                f'Content-Disposition: form-data; name="{name}"\r\n\r\n'.encode("utf-8"),
                str(value).encode("utf-8"),
                b"\r\n",
            ]
        )

    for name, (filename, data, mime_type) in files.items():
        safe_filename = filename.replace('"', "")
        chunks.extend(
            [
                f"--{boundary}\r\n".encode("utf-8"),
                f'Content-Disposition: form-data; name="{name}"; filename="{safe_filename}"\r\n'.encode("utf-8"),
                f"Content-Type: {mime_type or 'application/octet-stream'}\r\n\r\n".encode("utf-8"),
                data,
                b"\r\n",
            ]
        )

    chunks.append(f"--{boundary}--\r\n".encode("utf-8"))
    return b"".join(chunks), f"multipart/form-data; boundary={boundary}"


def _audio_filename_for_mime_type(mime_type: str) -> str:
    normalized = (mime_type or "").split(";", 1)[0].strip().lower()
    if normalized in {"audio/wav", "audio/wave", "audio/x-wav"}:
        return "voice-query.wav"
    if normalized in {"audio/mpeg", "audio/mp3"}:
        return "voice-query.mp3"
    if normalized == "audio/mp4":
        return "voice-query.m4a"
    if normalized == "audio/ogg":
        return "voice-query.ogg"
    if normalized == "audio/webm":
        return "voice-query.webm"
    return "voice-query.webm"


def transcribe_audio_openai(audio_bytes: bytes, mime_type: str = "audio/webm") -> str:
    error = _configuration_error()
    if error:
        raise RuntimeError(error)
    if not audio_bytes:
        return ""

    body, content_type = _multipart_form_data(
        {
            "model": settings.openai_stt_model,
            "response_format": "json",
            "language": "id",
        },
        {
            "file": (_audio_filename_for_mime_type(mime_type), audio_bytes, mime_type or "audio/webm"),
        },
    )
    request = urllib.request.Request(
        settings.openai_base_url.rstrip("/") + "/audio/transcriptions",
        data=body,
        headers={
            "Authorization": f"Bearer {settings.openai_api_key}",
            "Content-Type": content_type,
        },
        method="POST",
    )

    try:
        with urllib.request.urlopen(request, timeout=settings.openai_timeout_seconds) as response:
            raw = response.read().decode("utf-8")
    except urllib.error.HTTPError as exc:
        error_body = exc.read().decode("utf-8", errors="replace")[:500]
        raise RuntimeError(f"OpenAI STT HTTP {exc.code}: {error_body}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"OpenAI STT tidak bisa dihubungi: {exc.reason}") from exc

    data = json.loads(raw)
    return (data.get("text") or "").strip()


def synthesize_speech_openai(text: str, *, lang: str = "id-ID") -> bytes:
    error = _configuration_error()
    if error:
        raise RuntimeError(error)
    cleaned_text = (text or "").strip()
    if not cleaned_text:
        raise RuntimeError("Teks TTS kosong.")

    is_english = (lang or "").lower().startswith("en")
    instructions = (
        "Speak in natural, clear American English with a calm personal-assistant tone."
        if is_english
        else "Speak in natural Indonesian with a calm personal-assistant tone."
    )
    body = {
        "model": settings.openai_tts_model,
        "voice": settings.openai_tts_voice,
        "input": cleaned_text,
        "response_format": "wav",
        "instructions": instructions,
    }
    request = urllib.request.Request(
        settings.openai_base_url.rstrip("/") + "/audio/speech",
        data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {settings.openai_api_key}",
            "Content-Type": "application/json",
        },
        method="POST",
    )

    try:
        with urllib.request.urlopen(request, timeout=settings.openai_timeout_seconds) as response:
            return response.read()
    except urllib.error.HTTPError as exc:
        error_body = exc.read().decode("utf-8", errors="replace")[:700]
        raise RuntimeError(f"OpenAI TTS HTTP {exc.code}: {error_body}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"OpenAI TTS tidak bisa dihubungi: {exc.reason}") from exc


def generate_image_openai(
    prompt: str,
    *,
    size: str = "1024x1536",
    output_format: str = "jpeg",
    quality: str = "medium",
) -> bytes:
    error = _configuration_error()
    if error:
        raise RuntimeError(error)
    cleaned_prompt = (prompt or "").strip()
    if not cleaned_prompt:
        raise RuntimeError("Prompt gambar kosong.")

    selected_format = (output_format or "jpeg").lower()
    if selected_format == "jpg":
        selected_format = "jpeg"
    body = {
        "model": settings.openai_image_model,
        "prompt": cleaned_prompt,
        "n": 1,
        "size": size,
        "quality": quality,
        "output_format": selected_format,
    }
    if selected_format in {"jpeg", "webp"}:
        body["output_compression"] = 90

    request = urllib.request.Request(
        settings.openai_base_url.rstrip("/") + "/images/generations",
        data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {settings.openai_api_key}",
            "Content-Type": "application/json",
        },
        method="POST",
    )

    try:
        with urllib.request.urlopen(request, timeout=max(settings.openai_timeout_seconds, 140)) as response:
            raw = response.read().decode("utf-8")
    except urllib.error.HTTPError as exc:
        error_body = exc.read().decode("utf-8", errors="replace")[:700]
        raise RuntimeError(f"OpenAI Images HTTP {exc.code}: {error_body}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"OpenAI Images tidak bisa dihubungi: {exc.reason}") from exc

    data = json.loads(raw)
    items = data.get("data") or []
    image_base64 = (items[0].get("b64_json") if items else "") or ""
    if not image_base64:
        raise RuntimeError("OpenAI Images tidak mengembalikan data gambar base64.")
    import base64

    return base64.b64decode(image_base64)


def _fallback_response(reason: str) -> dict:
    return {
        "capability": "General",
        "department": None,
        "agent": "Chief Agent",
        "objectives": [],
        "tasks": [],
        "actionType": None,
        "resultText": f"Sorry, I cannot reach GPT-5.6 right now ({reason}).",
        "memoryProposal": None,
        "aiSource": "openai-fallback",
    }


def _clean_response_text(text: str) -> str:
    """
    Sanitize response text: remove control chars, normalize whitespace,
    handle mixed charset/mojibake issues.
    """
    if not text:
        return ""
    # Remove control characters (keep newlines for now, will handle separately)
    text = re.sub(r"[\x00-\x08\x0B\x0C\x0E-\x1F\x7F]", " ", text)
    # Normalize multiple spaces/newlines to single newline
    text = re.sub(r"\n\s*\n", "\n", text)
    text = re.sub(r"[ \t]+", " ", text)
    # Trim each line
    text = "\n".join(line.strip() for line in text.split("\n"))
    return text.strip()


def chief_agent_reason_openai(user_text: str, tone: str, context: dict) -> dict:
    """
    Kontrak identik dengan gemini_client.chief_agent_reason(): kirim Goal
    pengguna + konteks runtime ke GPT-5.6, kembalikan hasil klasifikasi
    terstruktur (Goal -> Objective -> Task, actionType, memoryProposal).
    """
    prompt = {
        "user_message": user_text,
        "tone_preference": tone,
        "context": context,
    }

    try:
        raw_text = _call_openai_chat(SYSTEM_INSTRUCTION, prompt, max_tokens=1024, temperature=0.2)
        parsed = _parse_model_json(raw_text)

        if parsed.get("capability") not in CAPABILITIES:
            parsed["capability"] = "General"
        if parsed.get("actionType") not in ACTION_TYPES:
            parsed["actionType"] = None
        parsed.setdefault("objectives", [])
        parsed.setdefault("tasks", [])
        parsed.setdefault("memoryProposal", None)
        # Clean response text to remove control chars/mixed charset
        if isinstance(parsed.get("resultText"), str):
            parsed["resultText"] = _clean_response_text(parsed["resultText"])
        parsed["aiSource"] = "openai-gpt5.6"
        return parsed
    except json.JSONDecodeError as exc:
        logger.error("Gagal parse JSON dari GPT-5.6: %s", exc)
        return _fallback_response("respons model tidak valid JSON")
    except Exception as exc:  # noqa: BLE001 - dikembalikan sebagai fallback, dicatat di log
        logger.exception("Gagal memanggil OpenAI GPT-5.6")
        return _fallback_response(str(exc))


INTENT_CLASSIFIER_INSTRUCTION = """
Anda adalah intent router ManOs. Jawab hanya JSON valid tanpa markdown.
Klasifikasikan pesan user TERAKHIR, bukan konteks lama, ke satu intent.

Intent:
- calendar.read: tanya agenda/jadwal/kalender yang sudah ada.
- calendar.create: minta masukkan/tambah/buat/jadwalkan event kalender.
- calendar.setup: aktifkan/status/setup koneksi Google Calendar.
- email.latest: cek/baca email terbaru/inbox.
- email.status: status koneksi Gmail/email.
- email.unreplied: email belum dibalas.
- email.read_index: baca email nomor tertentu.
- email.search: cari email berdasarkan pengirim/subjek/kata kunci.
- email.reply: balas/buat draf reply email.
- whatsapp.latest: cek/baca pesan WhatsApp/WA terbaru yang tersimpan di inbox webhook lokal.
- whatsapp.status: status koneksi/konfigurasi WhatsApp Business Cloud API.
- whatsapp.read_index: baca pesan WhatsApp/WA nomor tertentu dari inbox lokal terbaru.
- marketplace.search: beli/belikan/carikan produk marketplace.
- marketplace.selection: pilih/buka nomor produk marketplace.
- media.play: putar/buka musik/video/media.
- media.control: pause/resume/stop/volume media.
- vscode.status: status VS Code/bridge.
- vscode.workspace: workspace/folder VS Code.
- vscode.diagnostics: diagnostics/problems/error VS Code.
- vscode.agent: permintaan coding/otomasi/analisis project lewat VS Code.
- system.status: status ManOs/koneksi/backend/frontend/skill.
- memory: simpan/lihat/hapus memory.
- voice.control: nyalakan/matikan suara/speaker/mic.
- prayer.schedule: jadwal sholat.
- web.info: cuaca/kurs/saham/berita/jadwal atau hasil bola realtime.
- attachment.study: pelajari/ringkas file lampiran.
- local_files: baca/cari/cek file/folder lokal.
- small_talk: sapaan/terima kasih ringan.
- general.identity: user bertanya nama/identitas/siapa ManOs.
- general.chat: percakapan umum yang tidak perlu skill khusus.
- none: intent benar-benar tidak jelas.

Aturan penting:
- Jika pesan mengandung agenda/agendanya/jadwal/jadwalnya/kalender/calendar, pilih calendar.*,
  bukan marketplace, walau konteks lama marketplace ada.
- Jika pesan terakhir bertanya "hari Selasa besok agendanya apa", pilih calendar.read.
- Jika user bertanya tentang WhatsApp/WA/pesan WA/chat WA, pilih whatsapp.latest, whatsapp.status, atau whatsapp.read_index.
- marketplace hanya jika pesan terakhir jelas meminta beli/carikan produk atau memilih nomor produk.
- Jika user bertanya "nama kamu siapa", "kamu siapa", atau identitas ManOs, pilih general.identity.
- Jika user hanya ngobrol umum tanpa skill, pilih general.chat atau small_talk.
- Jangan meneruskan noise STT atau perintah lama sebagai intent utama.

Skema: {"intent":"...","confidence":0.0,"reason":"singkat"}.
"""


def classify_intent_openai(user_text: str, session_context: dict | None = None) -> dict | None:
    prompt = {
        "user_message": user_text,
        "session_context": session_context or {},
    }
    raw_text = _call_openai_chat(
        INTENT_CLASSIFIER_INSTRUCTION,
        prompt,
        max_tokens=180,
        temperature=0,
        model=settings.openai_router_model,
    )
    parsed = json.loads(raw_text)
    return {
        "intent": str(parsed.get("intent") or "none").strip(),
        "confidence": float(parsed.get("confidence") or 0),
        "reason": str(parsed.get("reason") or "").strip(),
        "provider": "openai",
        "model": settings.openai_router_model,
    }
