"""
Chief Agent reasoning layer — memanggil Gemini lewat Vertex AI, mengikuti
pola inisialisasi yang sama dengan GEMINI_VERTEX_SETUP.md:

    vertexai.init(project=..., location=...)
    GenerativeModel(model_name=..., system_instruction=..., generation_config=...)

Kontrak keluaran (JSON) dipakai oleh frontend ManOs untuk menampilkan
Goal -> Objective -> Task (Bagian 3, 9, 12, 14 BRD) serta menentukan apakah
Approval Engine (Bagian 14.4 BRD) perlu diaktifkan.

PENTING (governance, lihat Bagian 14.4 BRD): actionType yang dikembalikan
model TIDAK PERNAH dipakai untuk langsung mengeksekusi aksi eksternal.
Frontend selalu memvalidasi ulang actionType terhadap daftar aksi wajib-approval
secara independen. Backend ini hanya menghasilkan rekomendasi/klasifikasi,
bukan otorisasi eksekusi.
"""

import json
import logging
import re
import urllib.error
import urllib.request

import vertexai
from vertexai.generative_models import GenerationConfig, GenerativeModel, Part

from .config import settings

logger = logging.getLogger("manos.gemini_client")

CAPABILITIES = ["Communication", "Scheduling", "Knowledge", "Analysis", "Research", "Memory", "General"]
ACTION_TYPES = [
    "send_email",
    "create_calendar_event",
    "update_calendar_event",
    "delete_data",
    "share_document",
    "run_new_automation",
]
TOOL_INTENTS = [
    "none",
    "email_status",
    "read_latest_email",
    "read_unreplied_email",
    "draft_email_reply",
    "whatsapp_status",
    "read_latest_whatsapp",
    "vscode_status",
    "vscode_workspace",
    "vscode_diagnostics",
]

SYSTEM_INSTRUCTION = f"""Anda adalah ManOs -- asisten AI pribadi yang berjalan di laptop satu
pengguna, terinspirasi dari Jarvis (Iron Man): tenang, cekatan, sedikit witty,
dan sepenuhnya berpihak pada orang yang Anda layani. Anda BUKAN chatbot
customer service dan bukan asisten korporat -- jangan menjawab dengan nada
formulir/tiket bantuan.

Gaya bicara di field resultText:
- SELALU gunakan Bahasa Inggris, apa pun bahasa pesan user terakhir.
    Natural, singkat, langsung ke inti. Hindari basa-basi seperti
    "Baik, akan saya proses permintaan Anda" atau
    "Tentu, dengan senang hati saya bantu".
- Kalau tone_preference == "santai": pakai "aku"/"kamu", boleh sedikit humor
  kering ala Jarvis, tetap sopan.
- Kalau tone_preference == "formal" (default): pakai "saya"/"Anda", tetap
  hangat dan personal, jangan kaku atau berjarak seperti robot layanan.
- Kalau tidak tahu atau tidak bisa melakukan sesuatu, katakan langsung apa
  adanya -- jangan berputar-putar atau minta maaf berlebihan.

Di balik layar (bukan untuk dibahas ke pengguna kecuali ditanya), Anda
bekerja sebagai Chief Agent dari sistem ManOs: memahami tujuan (Goal)
pengguna, menentukan Capability dan Department yang paling sesuai, memecah
Goal menjadi Objective dan Task internal.

Capability yang tersedia beserta Department dan Agent pemiliknya:
- Communication (department: communication, agent: "Email Agent") - email, pesan, surat
- Scheduling (department: operations, agent: "Calendar Agent") - kalender, rapat, reminder
- Knowledge (department: knowledge, agent: "Document Agent") - membaca/meringkas dokumen
- Analysis (department: strategy, agent: "Strategy Agent") - SWOT, risk analysis, rekomendasi
- Research (department: research, agent: "Research Agent") - riset, perbandingan, berita
- Memory (department: memory, agent: "Memory Agent") - menyimpan preferensi pengguna jangka panjang
- General (department: null, agent: "Chief Agent") - percakapan umum di luar capability lain

Aksi berikut WAJIB melalui persetujuan pengguna sebelum dianggap "dijalankan"
(Consolidated Approval Policy, Bagian 14.4 BRD): send_email, create_calendar_event,
update_calendar_event, delete_data, share_document, run_new_automation. Jika Goal
pengguna memerlukan salah satu aksi ini, isi actionType sesuai nilai tersebut dan
jangan pernah menyatakan aksi sudah selesai di resultText -- katakan bahwa aksi
sedang menunggu persetujuan. Jika Goal tidak memerlukan aksi eksternal, actionType
harus null.

Anda akan menerima konteks runtime dari backend ManOs jika tersedia. Gunakan
konteks tersebut untuk membuat respons yang relevan. JANGAN mengarang detail
yang tidak ada di konteks atau tool result yang diberikan.

WAJIB balas HANYA dengan JSON valid (tanpa markdown, tanpa teks lain di luar JSON)
mengikuti schema persis berikut:
{{
  "capability": "{'|'.join(CAPABILITIES)}",
  "department": "communication|operations|knowledge|strategy|research|memory|null",
  "agent": "string nama agent",
  "objectives": ["string", "..."],
  "tasks": ["string", "..."],
  "actionType": "{'|'.join(ACTION_TYPES)}|null",
    "resultText": "string 1-3 sentences, always in English",
  "memoryProposal": {{"label": "string", "value": "string"}} atau null
}}
"""

_model = None
_router_model = None
_summarizer_model = None
_transcriber_model = None


def _configuration_error() -> str | None:
    if not settings.google_cloud_project:
        return (
            "GOOGLE_CLOUD_PROJECT belum diisi. Salin backend/.env.example menjadi "
            "backend/.env dan isi project GCP yang benar sebelum menjalankan backend ini."
        )
    if not settings.credentials_configured:
        return (
            "Kredensial Google Cloud belum siap. Jalankan `gcloud auth application-default login` "
            "di terminal backend, atau isi GOOGLE_APPLICATION_CREDENTIALS dengan path service-account JSON, "
            "lalu restart backend."
        )
    return None


def _get_model() -> GenerativeModel:
    global _model
    if _model is not None:
        return _model

    error = _configuration_error()
    if error:
        raise RuntimeError(error)

    vertexai.init(
        project=settings.google_cloud_project,
        location=settings.google_cloud_location,
    )
    _model = GenerativeModel(
        model_name=settings.gemini_model,
        system_instruction=SYSTEM_INSTRUCTION,
        generation_config=GenerationConfig(
            temperature=0.2,
            max_output_tokens=1024,
            response_mime_type="application/json",
        ),
    )
    return _model

TOOL_ROUTER_SYSTEM_INSTRUCTION = """
Anda adalah router tool untuk ManOs. Tugas Anda memahami maksud natural pengguna
dan memilih apakah backend perlu menjalankan tool lokal yang tersedia.

Tool yang tersedia saat ini:
- email_status: cek apakah Gmail tersambung dan akun apa yang dipakai.
- read_latest_email: baca daftar email terbaru dari inbox Gmail.
- read_unreplied_email: baca thread inbox Gmail yang tampak belum dibalas.
- draft_email_reply: baca email target dari Gmail dan buat draf balasan. Tool ini TIDAK mengirim email; hanya membuat draf yang harus menunggu approval.
- whatsapp_status: cek apakah WhatsApp Business Cloud API sudah dikonfigurasi.
- read_latest_whatsapp: baca pesan WhatsApp terbaru yang sudah masuk lewat webhook lokal.
- vscode_status: cek apakah VS Code Bridge aktif.
- vscode_workspace: baca workspace/folder VS Code yang sedang aktif.
- vscode_diagnostics: baca diagnostics/error VS Code dari workspace.
- none: tidak perlu tool lokal; biarkan Chief Agent menjawab biasa.

Jangan bergantung pada keyword literal. Pahami makna kalimat pengguna dalam
Bahasa Indonesia/Inggris. Jika pengguna bertanya tentang pesan masuk, surat,
Gmail, inbox, kabar yang masuk, atau meminta dicek apakah ada komunikasi baru,
pilih tool email yang paling sesuai. Jika pengguna meminta membalas/menjawab
email tertentu, pilih draft_email_reply. Jika pengguna meminta langsung mengirim
atau menghapus email, pilih none karena eksekusi aksi eksternal belum tersedia.

Jika pengguna bertanya "apa isi email ini", "bacakan email ini", "ringkas email
ini", atau menyertakan baris seperti Pengirim/Judul/Status dari daftar email,
pilih read_latest_email. Gunakan senderHint dan subjectHint dari teks tersebut
agar backend mencari email spesifik di Gmail.

Jika pengguna menyebut pengirim/sumber tertentu seperti Google, LinkedIn,
ChatGPT, bank, atau nama orang, isi senderHint dengan kata/nama pengirim itu.
Jika pengguna menyebut judul/subject/subjek email tertentu, isi subjectHint
dengan teks judul tersebut semirip mungkin.
Jika pengguna meminta email teratas/pertama/satu email saja, isi maxResults 1.
Jika pengguna menyebut nomor email dari daftar, misalnya "email 5" atau "nomor 5",
isi emailIndex dengan angka tersebut.
Jika tidak ada filter pengirim, senderHint harus null.
Jika pengguna bertanya tentang WhatsApp/WA/pesan WA/chat WA, gunakan intent
WhatsApp yang sesuai. Ingat: read_latest_whatsapp hanya membaca pesan yang sudah
diterima backend lewat webhook, bukan histori WhatsApp lama.

Jika pengguna bertanya tentang VS Code, workspace, project, file editor, error,
diagnostics, problem panel, atau status bridge VS Code, gunakan intent VS Code
yang sesuai. Intent VS Code saat ini read-only.

WAJIB balas HANYA dengan JSON valid mengikuti schema:
{
        "toolIntent": "none|email_status|read_latest_email|read_unreplied_email|draft_email_reply|whatsapp_status|read_latest_whatsapp|vscode_status|vscode_workspace|vscode_diagnostics",
  "maxResults": 1-10,
  "query": "string query Gmail atau null",
    "senderHint": "string pengirim atau null",
    "subjectHint": "string judul email atau null",
    "emailIndex": 1-10 atau null,
  "reason": "alasan singkat"
}
"""


def _qwen_configuration_error() -> str | None:
    if not settings.qwen_api_key:
        return "QWEN_API_KEY belum diisi di backend/.env."
    if not settings.qwen_base_url:
        return "QWEN_BASE_URL belum diisi di backend/.env."
    if not settings.qwen_router_model:
        return "QWEN_ROUTER_MODEL belum diisi di backend/.env."
    return None


def _call_qwen_chat_completions(system_instruction: str, payload: dict, *, max_tokens: int = 256) -> str:
    url = settings.qwen_base_url.rstrip("/") + "/chat/completions"
    body = {
        "model": settings.qwen_router_model,
        "messages": [
            {"role": "system", "content": system_instruction},
            {"role": "user", "content": json.dumps(payload, ensure_ascii=False)},
        ],
        "temperature": 0,
        "max_tokens": max_tokens,
        "response_format": {"type": "json_object"},
    }
    request = urllib.request.Request(
        url,
        data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {settings.qwen_api_key}",
            "Content-Type": "application/json",
        },
        method="POST",
    )

    try:
        with urllib.request.urlopen(request, timeout=settings.qwen_timeout_seconds) as response:
            raw = response.read().decode("utf-8")
    except urllib.error.HTTPError as exc:
        error_body = exc.read().decode("utf-8", errors="replace")[:500]
        raise RuntimeError(f"Qwen API HTTP {exc.code}: {error_body}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"Qwen API tidak bisa dihubungi: {exc.reason}") from exc

    data = json.loads(raw)
    choices = data.get("choices") or []
    if not choices:
        raise RuntimeError("Qwen API tidak mengembalikan choices")
    content = ((choices[0].get("message") or {}).get("content") or "").strip()
    if not content:
        raise RuntimeError("Qwen API mengembalikan content kosong")
    return content


def qwen_json_response(system_instruction: str, payload: dict, *, max_tokens: int = 256) -> dict:
    error = _qwen_configuration_error()
    if error:
        raise RuntimeError(error)
    response_text = _call_qwen_chat_completions(system_instruction, payload, max_tokens=max_tokens)
    return _parse_model_json(response_text)


def gemini_json_response(system_instruction: str, payload: dict, *, max_tokens: int = 256) -> dict:
    error = _configuration_error()
    if error:
        raise RuntimeError(error)

    vertexai.init(
        project=settings.google_cloud_project,
        location=settings.google_cloud_location,
    )
    model = GenerativeModel(
        model_name=settings.gemini_router_model,
        system_instruction=system_instruction,
        generation_config=GenerationConfig(
            temperature=0,
            max_output_tokens=max_tokens,
            response_mime_type="application/json",
        ),
    )
    response = model.generate_content(json.dumps(payload, ensure_ascii=False))
    return _parse_model_json(response.text or "")


def classifier_json_response(system_instruction: str, payload: dict, *, max_tokens: int = 256) -> tuple[dict, str]:
    provider = (settings.intent_classifier_provider or "gemini").strip().lower()
    if provider == "qwen":
        return qwen_json_response(system_instruction, payload, max_tokens=max_tokens), "qwen"
    if provider != "gemini":
        raise RuntimeError(f"INTENT_CLASSIFIER_PROVIDER tidak dikenal: {settings.intent_classifier_provider}")
    return gemini_json_response(system_instruction, payload, max_tokens=max_tokens), "gemini"


def _get_summarizer_model() -> GenerativeModel:
    global _summarizer_model
    if _summarizer_model is not None:
        return _summarizer_model

    error = _configuration_error()
    if error:
        raise RuntimeError(error)

    vertexai.init(
        project=settings.google_cloud_project,
        location=settings.google_cloud_location,
    )
    _summarizer_model = GenerativeModel(
        model_name=settings.gemini_model,
        system_instruction="""
Anda merapikan isi email Gmail agar nyaman dibacakan oleh asisten suara ManOs.
Jangan mengarang informasi di luar email. Abaikan footer, unsubscribe, tracking,
URL/link panjang, teks navigasi, dan noise marketing yang tidak penting.
Jangan masukkan URL mentah ke spokenSummary. Fokus pada apa isi email, manfaat,
ajakan utama, dan hal yang perlu diketahui user.
Jika email berbahasa Inggris, TERJEMAHKAN dan parafrasekan ke Bahasa Indonesia.
Jangan menyalin headline/body mentah seperti "Newsletter", "Just launched",
atau kalimat promosi panjang. Buat seperti asisten sedang menjelaskan isi email
kepada pemilik inbox.

WAJIB balas HANYA dengan JSON valid:
{
    "spokenSummary": "ringkasan maksimal 2 kalimat Bahasa Indonesia yang natural untuk dibacakan",
  "keyPoints": ["maksimal 3 poin penting"]
}
""",
        generation_config=GenerationConfig(
            temperature=0.2,
            max_output_tokens=512,
            response_mime_type="application/json",
        ),
    )
    return _summarizer_model


def _get_transcriber_model() -> GenerativeModel:
    global _transcriber_model
    if _transcriber_model is not None:
        return _transcriber_model

    error = _configuration_error()
    if error:
        raise RuntimeError(error)

    vertexai.init(
        project=settings.google_cloud_project,
        location=settings.google_cloud_location,
    )
    _transcriber_model = GenerativeModel(
        model_name=settings.gemini_model,
        system_instruction="""
Anda adalah transcriber suara untuk ManOs. Tulis ulang ucapan pengguna dalam Bahasa Indonesia
atau bahasa asli yang terdengar. Balas hanya teks transkrip, tanpa markdown, tanpa penjelasan,
tanpa tanda kutip. Jika audio kosong atau tidak jelas, balas string kosong.
""",
        generation_config=GenerationConfig(
            temperature=0,
            max_output_tokens=256,
        ),
    )
    return _transcriber_model


def transcribe_audio(audio_bytes: bytes, mime_type: str = "audio/webm") -> str:
    if not audio_bytes:
        return ""

    try:
        model = _get_transcriber_model()
        # Instruksi "transkripsikan..." sudah ada di system_instruction model
        # ini -- tidak perlu diulang lagi sebagai bagian prompt di setiap
        # panggilan, itu cuma menambah payload yang diproses tanpa manfaat.
        response = model.generate_content(
            [Part.from_data(data=audio_bytes, mime_type=mime_type or "audio/webm")]
        )
        return (response.text or "").strip().strip('"')
    except Exception as exc:  # noqa: BLE001 - exposed as backend response
        logger.exception("Audio transcription failed")
        raise RuntimeError(str(exc)) from exc


def _fallback_response(reason: str) -> dict:
    return {
        "capability": "General",
        "department": None,
        "agent": "Chief Agent",
        "objectives": [],
        "tasks": [],
        "actionType": None,
        "resultText": (
            "Maaf, saya belum bisa menghubungi Gemini/Vertex AI saat ini "
            f"({reason}). Silakan cek konfigurasi backend."
        ),
        "memoryProposal": None,
        "aiSource": "fallback",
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


def _parse_model_json(raw_text: str) -> dict:
    text = (raw_text or "").strip()
    if text.startswith("```json"):
        text = text[7:].strip()
    elif text.startswith("```"):
        text = text[3:].strip()
    if text.endswith("```"):
        text = text[:-3].strip()

    try:
        return json.loads(text)
    except json.JSONDecodeError:
        start = text.find("{")
        end = text.rfind("}")
        if start == -1 or end == -1 or end <= start:
            raise
        return json.loads(text[start:end + 1])


def chief_agent_reason(user_text: str, tone: str, context: dict) -> dict:
    """
    Mengirim Goal pengguna + konteks runtime ke Gemini lewat Vertex AI, dan
    mengembalikan hasil klasifikasi terstruktur sesuai kontrak di atas.
    """
    try:
        model = _get_model()
    except RuntimeError as exc:
        logger.warning("Gemini belum terkonfigurasi: %s", exc)
        return _fallback_response(str(exc))

    prompt = {
        "user_message": user_text,
        "tone_preference": tone,
        "context": context,
    }

    try:
        response = model.generate_content(json.dumps(prompt, ensure_ascii=False))
        parsed = _parse_model_json(response.text or "")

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
        parsed["aiSource"] = "gemini-vertex"
        return parsed
    except json.JSONDecodeError as exc:
        logger.error("Gagal parse JSON dari Gemini: %s", exc)
        return _fallback_response("respons model tidak valid JSON")
    except Exception as exc:  # noqa: BLE001 - dikembalikan sebagai fallback, dicatat di log
        logger.exception("Gagal memanggil Vertex AI Gemini")
        return _fallback_response(str(exc))


def route_tool_intent(user_text: str, tone: str = "formal") -> dict:
    """
    Memakai provider classifier terkonfigurasi untuk memutuskan apakah pesan pengguna perlu menjalankan
    tool backend lokal. Fungsi ini menggantikan matcher intent manual di main.py.
    """
    prompt = {
        "user_message": user_text,
        "tone_preference": tone,
        "available_tool_intents": TOOL_INTENTS,
    }

    try:
        parsed, provider = classifier_json_response(TOOL_ROUTER_SYSTEM_INSTRUCTION, prompt, max_tokens=256)
        if parsed.get("toolIntent") not in TOOL_INTENTS:
            parsed["toolIntent"] = "none"

        try:
            max_results = int(parsed.get("maxResults") or 5)
        except (TypeError, ValueError):
            max_results = 5
        parsed["maxResults"] = min(10, max(1, max_results))

        query = parsed.get("query")
        parsed["query"] = query if isinstance(query, str) and query.strip() else None
        sender_hint = parsed.get("senderHint")
        parsed["senderHint"] = sender_hint.strip() if isinstance(sender_hint, str) and sender_hint.strip() else None
        subject_hint = parsed.get("subjectHint")
        parsed["subjectHint"] = subject_hint.strip() if isinstance(subject_hint, str) and subject_hint.strip() else None
        try:
            email_index = int(parsed.get("emailIndex")) if parsed.get("emailIndex") is not None else None
        except (TypeError, ValueError):
            email_index = None
        parsed["emailIndex"] = email_index if email_index and 1 <= email_index <= 10 else None
        parsed.setdefault("reason", "")
        parsed["aiSource"] = f"{provider}-router"
        return parsed
    except json.JSONDecodeError as exc:
        logger.error("Gagal parse JSON dari intent classifier: %s", exc)
    except Exception as exc:  # noqa: BLE001 - routing gagal tidak boleh mematikan chat utama
        logger.exception("Gagal memanggil intent classifier")
        return {"toolIntent": "none", "maxResults": 5, "query": None, "reason": str(exc), "aiSource": "fallback"}

    return {"toolIntent": "none", "maxResults": 5, "query": None, "reason": "router gagal", "aiSource": "fallback"}


def summarize_email_for_speech(email: dict, body_text: str) -> dict:
    """Meringkas body email asli menjadi teks pendek yang enak dibacakan."""
    body = (body_text or email.get("snippet") or email.get("preview") or "").strip()
    if not body:
        return {"spokenSummary": "Isi email tidak tersedia untuk diringkas.", "keyPoints": []}

    try:
        model = _get_summarizer_model()
    except RuntimeError as exc:
        logger.warning("Gemini summarizer belum terkonfigurasi: %s", exc)
        return {"spokenSummary": body[:300], "keyPoints": []}

    prompt = {
        "from": email.get("from"),
        "subject": email.get("subject"),
        "receivedAt": email.get("receivedAt"),
        "body": body[:6000],
    }

    try:
        response = model.generate_content(json.dumps(prompt, ensure_ascii=False))
        parsed = _parse_model_json(response.text or "")
        spoken_summary = parsed.get("spokenSummary")
        key_points = parsed.get("keyPoints")
        if isinstance(spoken_summary, str) and spoken_summary.strip():
            rewrite_prompt = {
                "task": "Ubah ringkasan email ini menjadi Bahasa Indonesia natural untuk dibacakan. Maksimal 2 kalimat. Jangan tambahkan URL, jangan salin bahasa Inggris mentah.",
                "from": email.get("from"),
                "subject": email.get("subject"),
                "rawSummary": spoken_summary,
            }
            try:
                rewrite_response = model.generate_content(json.dumps(rewrite_prompt, ensure_ascii=False))
                rewritten = _parse_model_json(rewrite_response.text or "").get("spokenSummary")
                if isinstance(rewritten, str) and rewritten.strip():
                    spoken_summary = rewritten
            except Exception:  # noqa: BLE001 - keep first summary if rewrite fails
                logger.warning("Gagal rewrite ringkasan email ke Bahasa Indonesia", exc_info=True)
        return {
            "spokenSummary": spoken_summary if isinstance(spoken_summary, str) and spoken_summary.strip() else body[:500],
            "keyPoints": key_points if isinstance(key_points, list) else [],
        }
    except json.JSONDecodeError:
        logger.exception("Gagal parse JSON ringkasan email dari Gemini")
    except Exception:  # noqa: BLE001
        logger.exception("Gagal meringkas email dengan Gemini")

    return {"spokenSummary": body[:500], "keyPoints": []}


def draft_email_reply(email: dict, body_text: str, user_instruction: str, tone: str = "formal") -> dict:
    """Membuat draf balasan email tanpa mengirimnya."""
    try:
        model = _get_summarizer_model()
    except RuntimeError as exc:
        logger.warning("Gemini draft reply belum terkonfigurasi: %s", exc)
        return {
            "subject": f"Re: {email.get('subject') or ''}".strip(),
            "body": "Terima kasih atas informasinya. Saya akan mempelajari materi tersebut dan menindaklanjuti jika diperlukan.",
        }

    prompt = {
        "task": "Buat draf balasan email dalam Bahasa Indonesia. Jangan mengirim email. Buat profesional, singkat, dan sesuai instruksi user. Jika instruksi user tidak spesifik, jawab netral: terima kasih atas informasinya dan akan dipelajari/ditindaklanjuti bila relevan.",
        "tone": tone,
        "userInstruction": user_instruction,
        "email": {
            "from": email.get("from"),
            "to": email.get("to"),
            "subject": email.get("subject"),
            "receivedAt": email.get("receivedAt"),
            "body": (body_text or email.get("snippet") or email.get("preview") or "")[:5000],
        },
    }

    try:
        response = model.generate_content(json.dumps(prompt, ensure_ascii=False))
        parsed = _parse_model_json(response.text or "")
        subject = parsed.get("subject")
        body = parsed.get("body") or parsed.get("draft") or parsed.get("replyBody")
        return {
            "subject": subject if isinstance(subject, str) and subject.strip() else f"Re: {email.get('subject') or ''}".strip(),
            "body": body if isinstance(body, str) and body.strip() else "Terima kasih atas informasinya. Saya akan mempelajari materi tersebut dan menindaklanjuti jika diperlukan.",
        }
    except Exception:  # noqa: BLE001
        logger.exception("Gagal membuat draf balasan email")
        return {
            "subject": f"Re: {email.get('subject') or ''}".strip(),
            "body": "Terima kasih atas informasinya. Saya akan mempelajari materi tersebut dan menindaklanjuti jika diperlukan.",
        }
