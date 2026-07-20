"""Chat-message routing: three ordered "lanes" (backend_app, vscode, web)
each tried in turn by _policy_route_turn; the first lane whose regex/LLM
classifier matches wins. This is the only module that is allowed to know
about every domain in app/turns/*.py -- domain modules must not import this
module, to keep the dependency graph one-directional.
"""

import re

from ..gemini_client import classifier_json_response
from ..openai_client import classify_intent_openai
from ..vscode_bridge_client import VSCodeBridgeError, agent_chat
from ..memory.conversation_store import get_working_context, update_working_context
from ..core.selection import get_pending_selection, looks_like_selection_reply
from ..models.chat import ChatRequest
from ..core.patterns import (
    ATTACHMENT_FOLLOWUP_RE,
    ATTACHMENT_STUDY_RE,
    CALENDAR_CONNECTOR_SETUP_RE,
    CALENDAR_TASK_RE,
    DRIVE_ACCESS_RE,
    EMAIL_LATEST_DIRECT_RE,
    EMAIL_READ_INDEX_RE,
    EMAIL_SEARCH_DIRECT_RE,
    EMAIL_STATUS_DIRECT_RE,
    EMAIL_UNREPLIED_DIRECT_RE,
    LOCAL_CONTENT_READ_RE,
    LOCAL_FILE_STATS_RE,
    LOCAL_INSPECT_FOLDER_RE,
    LOCAL_SEARCH_RE,
    APP_IDENTIFY_RE,
    MANOS_STATUS_RE,
    MARKETPLACE_RE,
    MEDIA_CONTROL_RE,
    MEDIA_FOLLOWUP_PLAY_RE,
    MEDIA_PLAY_RE,
    MEMORY_DIRECT_RE,
    OPEN_LOCAL_FOLDER_IN_VSCODE_RE,
    OPENAI_IMAGE_CREATION_RE,
    PRESENTATION_CREATION_RE,
    PRAYER_SCHEDULE_RE,
    LATENCY_DIAGNOSTIC_RE,
    LONG_INPUT_STRUCTURE_RE,
    LONG_INPUT_VSCODE_MIN_CHARS,
    LONG_INPUT_VSCODE_MIN_LINES,
    ROUTE_INTROSPECTION_RE,
    is_small_talk_message,
    IDENTITY_QUESTION_RE,
    VSCODE_CREATION_RE,
    VOICE_CONTROL_RE,
    WEB_INFO_HINT_RE,
    WEB_INFO_INTENTS,
    WHATSAPP_LATEST_DIRECT_RE,
    WHATSAPP_READ_INDEX_RE,
    WHATSAPP_STATUS_DIRECT_RE,
)
from ..core.text_utils import _extract_json_object, _is_english_message
from ..turns.attachments import _has_attachment_context, _study_last_attachment_turn
from ..turns.email_turns import (
    _email_connection_turn,
    _email_reply_draft_turn,
    _email_read_index_turn,
    _email_search_turn,
    _email_selection_turn,
    _extract_email_count,
    _extract_email_index,
    _extract_email_sender_hint_flexible,
    _extract_email_subject_hint_flexible,
    _is_direct_email_draft_request,
    _latest_email_turn,
    _unreplied_email_turn,
)
from ..turns.calendar_turns import _calendar_connector_setup_turn, _calendar_task_turn, _is_calendar_connector_followup
from ..turns.local_files_turns import (
    _drive_access_turn,
    _inspect_local_folder_turn,
    _local_file_search_turn,
    _local_file_stats_turn,
)
from ..turns.media_turns import _has_recent_media_context, _media_control_turn, _media_play_turn, _remember_media_context
from ..turns.marketplace_turns import (
    _has_marketplace_context,
    _is_marketplace_followup_message,
    _marketplace_selection_turn,
    _marketplace_turn,
)
from ..turns.misc_turns import _memory_turn, _voice_control_turn
from ..turns.mockup_turns import _quick_financial_mockup_turn
from ..turns.openai_image_turns import _openai_image_generation_turn
from ..turns.system_turns import _latency_diagnostic_turn, _manos_status_turn, _route_introspection_turn
from ..turns.whatsapp_turns import (
    _extract_whatsapp_count,
    _latest_whatsapp_turn,
    _whatsapp_read_index_turn,
    _whatsapp_selection_turn,
    _whatsapp_status_turn,
)
from ..turns.vscode_turns import (
    _brd_discovery_turn,  # noqa: F401 (kept for parity with original main.py; currently unused/dead)
    _identify_last_local_app_turn,
    _open_last_local_folder_in_vscode_turn,
    _read_local_content_turn,
    _run_vscode_selected_local_tool,
    _vscode_agent_prompt,
    _vscode_agent_turn,
    _vscode_diagnostics_turn,
    _vscode_html_creation_turn,
    _vscode_local_tool_intent,
    _vscode_presentation_html_turn,
    _vscode_status_turn,
    _vscode_workspace_turn,
)
from ..turns.web_info_turns import (
    _football_club_schedule_turn,
    _football_world_cup_result_turn,
    _football_world_cup_schedule_turn,
    _fx_turn,
    _news_turn,
    _prayer_schedule_turn,
    _stock_turn,
    _weather_turn,
)


def _last_match_start(pattern: re.Pattern, message: str) -> int:
    matches = list(pattern.finditer(message or ""))
    return matches[-1].start() if matches else -1


def _intent_classifier_context(session_id: str) -> dict:
    context = get_working_context(session_id)
    pending_selection = context.get("pendingSelection") or {}
    return {
        "hasMarketplaceContext": bool((context.get("lastMarketplace") or {}).get("query") or (context.get("lastMarketplace") or {}).get("candidates")),
        "lastMarketplaceQuery": (context.get("lastMarketplace") or {}).get("query"),
        "hasMediaContext": bool(context.get("lastMedia")),
        "hasAttachmentContext": bool(context.get("lastAttachment")),
        "hasEmailListContext": bool(context.get("lastEmailList")),
        "pendingSelectionDomain": pending_selection.get("domain"),
    }


def _classified_intent(payload: ChatRequest, session_id: str) -> dict | None:
    message = payload.message or ""
    if not message.strip():
        return None
    try:
        result = classify_intent_openai(message, _intent_classifier_context(session_id))
    except Exception:  # noqa: BLE001 - router must fall back to deterministic lanes
        return None
    if not result:
        return None
    try:
        confidence = float(result.get("confidence") or 0)
    except (TypeError, ValueError):
        confidence = 0
    intent = str(result.get("intent") or "none").strip()
    if confidence < 0.62:
        return None
    return {**result, "intent": intent, "confidence": confidence}


def _general_identity_turn(message: str = "") -> dict:
    if _is_english_message(message):
        result_text = "My name is ManOs. I am your personal AI assistant on this laptop."
    else:
        result_text = "Nama saya ManOs. Saya asisten AI pribadi Anda di laptop ini."
    return {
        "capability": "General",
        "department": None,
        "agent": "Chief Agent",
        "objectives": ["Menjawab identitas ManOs"],
        "tasks": ["Jawab langsung tanpa memakai konteks skill lama"],
        "actionType": None,
        "resultText": result_text,
        "memoryProposal": None,
        "aiSource": "intent-classifier",
    }


def _selection_followup_lane(payload: ChatRequest, session_id: str) -> dict | None:
    """Prioritas tertinggi, dijalankan SEBELUM classifier LLM apa pun: kalau
    ada working_context.pendingSelection aktif (skill terakhir yang
    menampilkan daftar bernomor -- marketplace atau email, lihat
    app/core/selection.py) dan pesan user terlihat seperti balasan
    selection (nomor/kata bilangan/penolakan/pembatalan), request itu
    SELALU diproses lewat handler backend deterministik domain tersebut,
    tidak pernah diparsing ulang jadi query baru oleh classifier/LLM.

    Kalau handler domain memutuskan pesan itu ternyata bukan selection
    valid (return None), lane ini transparan gagal dan request lanjut ke
    lane berikutnya seperti biasa -- tidak ada pesan yang "tertelan"."""
    message = payload.message or ""
    pending = get_pending_selection(session_id)
    if not pending:
        return None
    max_count = pending["count"]
    if not looks_like_selection_reply(message, max_index=max_count):
        return None
    if pending["domain"] == "marketplace":
        return _marketplace_selection_turn(message, session_id)
    if pending["domain"] == "email":
        return _email_selection_turn(message, session_id, max_count)
    if pending["domain"] == "whatsapp":
        return _whatsapp_selection_turn(message, session_id, max_count)
    return None


def _classified_intent_lane(payload: ChatRequest, session_id: str) -> dict | None:
    classified = _classified_intent(payload, session_id)
    if not classified:
        return None
    message = payload.message or ""
    intent = classified["intent"]

    if intent == "small_talk":
        return _small_talk_turn(message, force=True)
    if intent == "general.identity":
        return _general_identity_turn(message)
    if intent in {"general.chat", "none"}:
        if OPENAI_IMAGE_CREATION_RE.search(message):
            return _openai_image_generation_turn(message, session_id)
        if VSCODE_CREATION_RE.search(message) or PRESENTATION_CREATION_RE.search(message):
            return _vscode_lane(payload, session_id)
        return _vscode_agent_turn(message, session_id, payload.tone)
    if intent == "system.status":
        return _manos_status_turn()
    if intent == "memory":
        return _memory_turn(message)
    if intent == "voice.control":
        return _voice_control_turn(message)
    if intent == "media.control":
        return _media_control_turn(message)
    if intent == "media.play":
        result = _media_play_turn(message, session_id)
        _remember_media_context(session_id, result)
        return result
    if intent == "calendar.setup":
        return _calendar_connector_setup_turn(message, session_id)
    if intent in {"calendar.read", "calendar.create"}:
        return _calendar_task_turn(message)
    if intent == "prayer.schedule":
        return _prayer_schedule_turn(message)
    if intent in {"marketplace.search", "marketplace.selection"}:
        return _marketplace_turn(message, session_id)
    if intent == "email.status":
        return _email_connection_turn()
    if intent == "email.unreplied":
        return _unreplied_email_turn()
    if intent == "email.read_index":
        return _email_read_index_turn(message)
    if intent == "email.reply":
        return _email_reply_draft_turn(
            message,
            payload.tone,
            email_index=_extract_email_index(message),
            sender_hint=_extract_email_sender_hint_flexible(message),
            subject_hint=_extract_email_subject_hint_flexible(message),
            session_id=session_id,
        )
    if intent == "email.search":
        return _email_search_turn(message, session_id=session_id)
    if intent == "email.latest":
        requested_count = _extract_email_count(message)
        max_results = requested_count or (1 if re.search(r"\b(?:terakhir|pertama|satu|1)\b", message, re.IGNORECASE) else 5)
        return _latest_email_turn(
            max_results=max_results,
            sender_hint=_extract_email_sender_hint_flexible(message),
            subject_hint=_extract_email_subject_hint_flexible(message),
            session_id=session_id,
        )
    if intent == "whatsapp.status":
        return _whatsapp_status_turn()
    if intent == "whatsapp.read_index":
        return _whatsapp_read_index_turn(message)
    if intent == "whatsapp.latest":
        return _latest_whatsapp_turn(max_results=_extract_whatsapp_count(message) or 5, session_id=session_id)
    if intent == "attachment.study" and _has_attachment_context(session_id):
        result = _study_last_attachment_turn(session_id, message)
        if result.get("contextPatch"):
            update_working_context(session_id, result.get("contextPatch"))
        return result
    if intent == "local_files":
        if DRIVE_ACCESS_RE.search(message):
            return _drive_access_turn()
        if LOCAL_FILE_STATS_RE.search(message):
            return _local_file_stats_turn(message, session_id)
        if LOCAL_INSPECT_FOLDER_RE.search(message):
            result = _inspect_local_folder_turn(message)
            if result.get("contextPatch"):
                update_working_context(session_id, result.get("contextPatch"))
            return result
        if LOCAL_CONTENT_READ_RE.search(message):
            result = _read_local_content_turn(message, session_id)
            if result.get("contextPatch"):
                update_working_context(session_id, result.get("contextPatch"))
            return result
        if LOCAL_SEARCH_RE.search(message):
            result = _local_file_search_turn(message)
            if result.get("contextPatch"):
                update_working_context(session_id, result.get("contextPatch"))
            return result
    if intent == "vscode.status":
        return _vscode_status_turn()
    if intent == "vscode.workspace":
        return _vscode_workspace_turn()
    if intent == "vscode.diagnostics":
        return _vscode_diagnostics_turn()
    if intent == "vscode.agent":
        return _vscode_agent_turn(message, session_id, payload.tone)
    if intent == "web.info":
        return _web_lane(payload, session_id)
    return None


def _backend_app_lane(payload: ChatRequest, session_id: str) -> dict | None:
    message = payload.message or ""
    if IDENTITY_QUESTION_RE.search(message):
        return _general_identity_turn(message)
    if ROUTE_INTROSPECTION_RE.search(message):
        return _route_introspection_turn(message)
    if LATENCY_DIAGNOSTIC_RE.search(message):
        return _latency_diagnostic_turn()
    if WHATSAPP_STATUS_DIRECT_RE.search(message):
        return _whatsapp_status_turn()
    if WHATSAPP_READ_INDEX_RE.search(message):
        return _whatsapp_read_index_turn(message)
    if WHATSAPP_LATEST_DIRECT_RE.search(message):
        return _latest_whatsapp_turn(max_results=_extract_whatsapp_count(message) or 5, session_id=session_id)
    if MANOS_STATUS_RE.search(message):
        return _manos_status_turn()
    if MEMORY_DIRECT_RE.search(message):
        return _memory_turn(message)
    if VOICE_CONTROL_RE.search(message):
        return _voice_control_turn(message)
    if MEDIA_CONTROL_RE.search(message):
        return _media_control_turn(message)

    marketplace_start = _last_match_start(MARKETPLACE_RE, message)
    calendar_start = _last_match_start(CALENDAR_TASK_RE, message)
    if calendar_start > marketplace_start >= 0:
        return _calendar_task_turn(message[calendar_start:])

    if OPENAI_IMAGE_CREATION_RE.search(message):
        return _openai_image_generation_turn(message, session_id)

    if marketplace_start >= 0 or (_has_marketplace_context(session_id) and _is_marketplace_followup_message(message, session_id)):
        return _marketplace_turn(message, session_id)
    if MEDIA_PLAY_RE.search(message) or (MEDIA_FOLLOWUP_PLAY_RE.search(message) and _has_recent_media_context(session_id)):
        result = _media_play_turn(message, session_id)
        _remember_media_context(session_id, result)
        return result
    if CALENDAR_CONNECTOR_SETUP_RE.search(message) or _is_calendar_connector_followup(message, session_id):
        return _calendar_connector_setup_turn(message, session_id)
    if PRAYER_SCHEDULE_RE.search(message):
        return _prayer_schedule_turn(message)
    if CALENDAR_TASK_RE.search(message):
        return _calendar_task_turn(message)
    if EMAIL_STATUS_DIRECT_RE.search(message):
        return _email_connection_turn()
    if EMAIL_UNREPLIED_DIRECT_RE.search(message):
        return _unreplied_email_turn()
    if EMAIL_READ_INDEX_RE.search(message):
        return _email_read_index_turn(message)
    if _is_direct_email_draft_request(message):
        return _email_reply_draft_turn(
            message,
            payload.tone,
            email_index=_extract_email_index(message),
            sender_hint=_extract_email_sender_hint_flexible(message),
            subject_hint=_extract_email_subject_hint_flexible(message),
            session_id=session_id,
        )
    if EMAIL_SEARCH_DIRECT_RE.search(message):
        return _email_search_turn(message, session_id=session_id)
    if EMAIL_LATEST_DIRECT_RE.search(message):
        requested_count = _extract_email_count(message)
        max_results = requested_count or (1 if re.search(r"\b(?:terakhir|pertama|satu|1)\b", message, re.IGNORECASE) else 5)
        return _latest_email_turn(
            max_results=max_results,
            sender_hint=_extract_email_sender_hint_flexible(message),
            subject_hint=_extract_email_subject_hint_flexible(message),
            session_id=session_id,
        )
    if ATTACHMENT_STUDY_RE.search(message) or (ATTACHMENT_FOLLOWUP_RE.search(message) and _has_attachment_context(session_id)):
        result = _study_last_attachment_turn(session_id, message)
        if result.get("contextPatch"):
            update_working_context(session_id, result.get("contextPatch"))
        return result
    return None

def _is_long_structured_input(message: str) -> bool:
    text = (message or "").strip()
    if not text:
        return False
    return (
        len(text) >= LONG_INPUT_VSCODE_MIN_CHARS
        or text.count("\n") + 1 >= LONG_INPUT_VSCODE_MIN_LINES
    ) and bool(LONG_INPUT_STRUCTURE_RE.search(text))

def _looks_like_calendar_payload(message: str) -> bool:
    return bool(
        CALENDAR_TASK_RE.search(message or "")
        or (
            re.search(r"\b(?:agenda|jadwal|rapat|meeting|calendar|kalender)\b", message or "", re.IGNORECASE)
            and re.search(r"\b\d{1,2}[:.]\d{2}\b|\*\s*\d+\.", message or "")
        )
    )

def _long_structured_lane(payload: ChatRequest, session_id: str) -> dict | None:
    message = payload.message or ""
    if not _is_long_structured_input(message):
        return None

    if _looks_like_calendar_payload(message):
        return _calendar_task_turn(message)

    return _vscode_agent_turn(
        "Input user berikut panjang/terstruktur. Proses dengan VS Code Agent terlebih dahulu, "
        "ekstrak struktur pentingnya, lalu jawab sesuai maksud user.\n\n"
        f"{message}",
        session_id,
        payload.tone,
    )

def _vscode_lane(payload: ChatRequest, session_id: str) -> dict | None:
    message = payload.message or ""
    if re.search(r"\b(?:vscode|vs code)\b.*\b(?:status|aktif|koneksi|bridge)\b|\b(?:status|koneksi)\b.*\b(?:vscode|vs code)\b", message, re.IGNORECASE):
        return _vscode_status_turn()
    if re.search(r"\b(?:vscode|vs code)\b.*\b(?:workspace|folder|project|proyek)\b|\bworkspace\b.*\b(?:vscode|vs code)\b", message, re.IGNORECASE):
        return _vscode_workspace_turn()
    if re.search(r"\b(?:vscode|vs code|diagnostics|problems?|error)\b.*\b(?:diagnostics|problems?|error)\b", message, re.IGNORECASE):
        return _vscode_diagnostics_turn()
    if OPENAI_IMAGE_CREATION_RE.search(message):
        return _openai_image_generation_turn(message, session_id)
    if PRESENTATION_CREATION_RE.search(message):
        return _vscode_presentation_html_turn(message, session_id)
    if VSCODE_CREATION_RE.search(message) and re.search(r"\b(?:kinerja|keuangan|financial|finance|monitoring|performance)\b", message, re.IGNORECASE):
        return _quick_financial_mockup_turn(session_id)
    if VSCODE_CREATION_RE.search(message):
        return _vscode_html_creation_turn(message, session_id)
    if OPEN_LOCAL_FOLDER_IN_VSCODE_RE.search(message):
        return _open_last_local_folder_in_vscode_turn(message, session_id)
    if APP_IDENTIFY_RE.search(message):
        return _identify_last_local_app_turn(session_id)
    if DRIVE_ACCESS_RE.search(message):
        return _drive_access_turn()
    if LOCAL_FILE_STATS_RE.search(message):
        return _local_file_stats_turn(message, session_id)
    if LOCAL_INSPECT_FOLDER_RE.search(message):
        result = _inspect_local_folder_turn(message)
        if result.get("contextPatch"):
            update_working_context(session_id, result.get("contextPatch"))
        return result
    if LOCAL_CONTENT_READ_RE.search(message):
        result = _read_local_content_turn(message, session_id)
        if result.get("contextPatch"):
            update_working_context(session_id, result.get("contextPatch"))
        return result
    if LOCAL_SEARCH_RE.search(message):
        result = _local_file_search_turn(message)
        if result.get("contextPatch"):
            update_working_context(session_id, result.get("contextPatch"))
        return result
    selected_tool = _vscode_local_tool_intent(message, session_id)
    if selected_tool:
        result = _run_vscode_selected_local_tool(selected_tool, message, session_id)
        if result and result.get("contextPatch"):
            update_working_context(session_id, result.get("contextPatch"))
        return result
    if _vscode_agent_prompt(message):
        return _vscode_agent_turn(message, session_id, payload.tone)
    return None

def _web_info_intent(message: str) -> str | None:
    """Classifier LLM murah untuk cluster info-web (jadwal bola, cuaca, kurs,
    saham, berita) -- menggantikan enam regex kata kunci sempit yang gampang
    salah tangkap kalimat berisi kata kunci yang sama tapi maksudnya beda
    (prediksi/opini/analisis vs permintaan data realtime).

    Return None kalau LLM tidak tersedia atau pesan memang bukan permintaan
    info-web -- caller lalu jatuh ke jalur reasoning umum seperti biasa,
    persis seperti kalau regex lama tidak match.
    """
    system_instruction = (
        "Anda adalah router intent ManOs untuk permintaan info dari web. "
        "Jawab hanya JSON valid tanpa markdown.\n"
        "Kategori yang tersedia:\n"
        "- football-world-cup-schedule: user MINTA JADWAL pertandingan Piala Dunia (bukan prediksi/opini/analisis siapa yang menang).\n"
        "- football-world-cup-result: user MINTA HASIL/SKOR/PEMENANG pertandingan Piala Dunia yang sudah dimainkan, misalnya tadi malam/semalam.\n"
        "- football-club-schedule: user MINTA JADWAL pertandingan klub sepak bola Indonesia tertentu (bukan prediksi/opini).\n"
        "- weather: user tanya cuaca/suhu saat ini di suatu tempat.\n"
        "- fx: user tanya kurs/nilai tukar mata uang saat ini.\n"
        "- stock: user tanya harga saham saat ini.\n"
        "- news: user minta berita terbaru tentang topik tertentu.\n"
        "- none: bukan salah satu di atas -- termasuk pertanyaan opini, prediksi, analisis, atau percakapan umum walau menyinggung topik yang sama.\n\n"
        "Skema jawaban: {\"intent\":\"football-world-cup-schedule|football-world-cup-result|football-club-schedule|weather|fx|stock|news|none\",\"confidence\":0.0}"
    )
    try:
        parsed, _provider = classifier_json_response(system_instruction, {"user_message": message}, max_tokens=160)
    except (RuntimeError, ValueError):
        return None
    if not parsed:
        return None
    intent = str(parsed.get("intent") or "none").strip()
    try:
        confidence = float(parsed.get("confidence", 0))
    except (TypeError, ValueError):
        confidence = 0
    if intent in WEB_INFO_INTENTS and confidence >= 0.55:
        return intent
    return None

def _web_lane(payload: ChatRequest, session_id: str) -> dict | None:
    message = payload.message or ""
    # Penyaring murah dulu -- kalau pesan jelas tidak menyinggung topik
    # info-web sama sekali, jangan buang satu LLM round-trip untuk ini.
    if not WEB_INFO_HINT_RE.search(message):
        return None

    intent = _web_info_intent(message)
    return _web_turn_for_intent(intent, message)

def _web_turn_for_intent(intent: str | None, message: str) -> dict | None:
    if intent == "football-world-cup-schedule":
        return _football_world_cup_schedule_turn(message)
    if intent == "football-world-cup-result":
        return _football_world_cup_result_turn(message)
    if intent == "football-club-schedule":
        return _football_club_schedule_turn(message)
    if intent == "weather":
        return _weather_turn(message)
    if intent == "fx":
        return _fx_turn(message)
    if intent == "stock":
        return _stock_turn(message)
    if intent == "news":
        return _news_turn(message)
    return None

def _weak_realtime_response(result: dict | None) -> bool:
    text = (result or {}).get("resultText") or ""
    return bool(
        re.search(
            r"\b(?:tidak|nggak|ga|gak|belum)\s+(?:punya|memiliki|ada|bisa)\b.*\b(?:akses\s+)?(?:internet|real[- ]?time|realtime|data\s+terbaru)\b|"
            r"\b(?:tidak|nggak|ga|gak|belum)\s+bisa\s+(?:memastikan|mengecek|mengambil)\b.*\b(?:tadi\s+malam|hasil|skor|score|cuaca|kurs|saham|berita|terbaru)\b|"
            r"\b(?:cek|lihat)\s+(?:di\s+)?(?:google|fifa|flashscore|website|aplikasi\s+skor)\b",
            text,
            re.IGNORECASE | re.DOTALL,
        )
    )

def _quality_gate_decision(message: str, result: dict) -> dict:
    if not WEB_INFO_HINT_RE.search(message or "") or not _weak_realtime_response(result):
        return {"decision": "accept"}

    system_instruction = (
        "Anda adalah quality gate respons ManOs. Jawab hanya JSON valid tanpa markdown. "
        "Tugas: nilai apakah kandidat jawaban boleh dikirim ke user. "
        "Jika user meminta info web/realtime/hasil pertandingan/cuaca/kurs/saham/berita, "
        "dan kandidat hanya bilang tidak punya akses realtime atau menyuruh user cek tempat lain, "
        "jawab retry_web dan pilih intent web paling tepat. Jika sudah menjawab cukup, jawab accept.\n"
        "Intent web yang tersedia: football-world-cup-schedule, football-world-cup-result, football-club-schedule, weather, fx, stock, news, none.\n"
        "Skema: {\"decision\":\"accept|retry_web\",\"intent\":\"football-world-cup-schedule|football-world-cup-result|football-club-schedule|weather|fx|stock|news|none\",\"reason\":\"singkat\"}"
    )
    try:
        parsed, _provider = classifier_json_response(
            system_instruction,
            {"user_message": message, "candidate_response": result.get("resultText") or ""},
            max_tokens=160,
        )
    except (RuntimeError, ValueError):
        return {"decision": "retry_web", "intent": None, "reason": "quality_gate_agent_unavailable"}
    decision = str((parsed or {}).get("decision") or "").strip().lower()
    intent = str((parsed or {}).get("intent") or "none").strip()
    if intent not in WEB_INFO_INTENTS:
        intent = None
    if decision not in {"accept", "retry_web"}:
        decision = "retry_web"
    return {"decision": decision, "intent": intent, "reason": (parsed or {}).get("reason")}

def _quality_gate_result(payload: ChatRequest, session_id: str, result: dict, route_trace: list[dict]) -> tuple[dict, list[dict]]:
    gate = _quality_gate_decision(payload.message or "", result)
    if gate.get("decision") != "retry_web":
        return result, route_trace

    message = payload.message or ""
    web_result = _web_turn_for_intent(gate.get("intent"), message)
    if not web_result:
        web_result = _web_lane(payload, session_id)
    if web_result and not _weak_realtime_response(web_result):
        return web_result, route_trace + [
            {
                "lane": "quality_gate",
                "selected": True,
                "source": web_result.get("aiSource"),
                "decision": "retry_web",
                "intent": gate.get("intent"),
            }
        ]

    return result, route_trace + [
        {
            "lane": "quality_gate",
            "selected": False,
            "decision": "retry_web",
            "intent": gate.get("intent"),
            "reason": "web_retry_unavailable",
        }
    ]

def _small_talk_turn(message: str, *, force: bool = False) -> dict | None:
    if not force and not is_small_talk_message(message or ""):
        return None

    normalized = (message or "").strip().lower()
    english = _is_english_message(message)
    if re.search(r"\b(?:terima\s+kasih|makasih|thanks|thank\s+you)\b", normalized):
        result_text = "You're welcome. What else can I help with?" if english else "Sama-sama. Ada lagi yang perlu saya bantu?"
    elif re.search(r"\b(?:apa\s+kabar|gimana\s+kabar(?:nya)?|bagaimana\s+kabar(?:nya)?|how\s+are\s+you|what'?s\s+up|sup)\b", normalized):
        result_text = "I'm doing well. Ready to help." if english else "Baik. Saya siap membantu."
    else:
        result_text = "Hello. What can I help you with?" if english else "Halo! Ada yang bisa saya bantu?"

    return {
        "capability": "General",
        "department": None,
        "agent": "Chief Agent",
        "objectives": ["Menjawab sapaan pengguna dengan cepat"],
        "tasks": ["Gunakan respons lokal tanpa memanggil model AI"],
        "actionType": None,
        "resultText": result_text,
        "memoryProposal": None,
        "aiSource": "manos-fastpath",
    }

def _policy_route_turn(payload: ChatRequest, session_id: str) -> tuple[dict | None, list[dict]]:
    route_trace = []
    lanes = [
        ("selection_followup", _selection_followup_lane),
        ("intent_classifier", _classified_intent_lane),
        ("small_talk_fallback", lambda payload, session_id: _small_talk_turn(payload.message or "")),
        ("long_structured", _long_structured_lane),
        ("backend_app", _backend_app_lane),
        ("vscode", _vscode_lane),
        ("web", _web_lane),
    ]
    for lane_name, lane_runner in lanes:
        result = lane_runner(payload, session_id)
        if result:
            route_trace.append({"lane": lane_name, "selected": True, "source": result.get("aiSource")})
            return result, route_trace
        route_trace.append({"lane": lane_name, "selected": False})
    return None, route_trace
