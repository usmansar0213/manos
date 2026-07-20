"""VS Code Bridge-backed turn builders: bridge status/workspace/diagnostics,
general reasoning turn (with Gemini fallback), HTML/presentation generation,
local-tool intent routing, and BRD discovery.
"""

import json
import logging
import re

from ..config import settings
from ..gemini_client import chief_agent_reason, classifier_json_response
from ..openai_client import chief_agent_reason_openai, openai_configured
from ..vscode_bridge_client import VSCodeBridgeError, agent_chat, bridge_diagnostics, bridge_status, bridge_workspace, open_file, write_file
from ..memory.conversation_store import get_working_context, recent_turns, update_working_context
from ..core.patterns import DEFAULT_SESSION_ID, HTML_CODE_BLOCK_RE, VSCODE_AGENT_PREFIX_RE
from ..core.text_utils import (
    _repair_mojibake,
    _slug_filename,
    _strip_html_to_text,
    _infer_generated_html_filename,
    _extract_json_object,
    _public_html_storage_path,
    _public_html_url_path,
)
from .local_files_turns import (
    _identify_last_local_app_turn,
    _inspect_local_folder_turn,
    _last_folder_from_history,
    _local_folder_from_message_or_context,
    _open_last_local_folder_in_vscode_turn,
    _read_local_content_turn,
)
def _vscode_status_turn() -> dict:
    try:
        status = bridge_status()
        folders = status.get("workspace", {}).get("folders", [])
        folder_text = ", ".join(folder.get("name", "folder") for folder in folders) or "no workspace folder"
        result_text = f"VS Code Bridge is active at {settings.vscode_bridge_url}. Current workspace: {folder_text}."
    except VSCodeBridgeError as exc:
        result_text = (
            f"VS Code Bridge is not active yet: {exc}. Run the ManOs VS Code Bridge extension from "
            "manos-app/vscode-bridge with F5 in VS Code."
        )

    return {
        "capability": "Automation",
        "department": "platform",
        "agent": "VS Code Agent",
        "objectives": ["Memeriksa koneksi VS Code Bridge"],
        "tasks": ["Panggil endpoint status bridge lokal"],
        "actionType": None,
        "resultText": result_text,
        "memoryProposal": None,
        "aiSource": "vscode",
    }

def _vscode_workspace_turn() -> dict:
    try:
        workspace = bridge_workspace()
        folders = workspace.get("folders", [])
        if folders:
            lines = [f"{index}. {folder.get('name')} - {folder.get('fsPath')}" for index, folder in enumerate(folders, start=1)]
            result_text = "Active VS Code workspace:\n" + "\n".join(lines)
        else:
            result_text = "VS Code Bridge is active, but no workspace folder is open yet."
    except VSCodeBridgeError as exc:
        result_text = f"I could not read the VS Code workspace yet: {exc}"

    return {
        "capability": "Automation",
        "department": "platform",
        "agent": "VS Code Agent",
        "objectives": ["Membaca workspace VS Code aktif"],
        "tasks": ["Panggil endpoint workspace bridge lokal"],
        "actionType": None,
        "resultText": result_text,
        "memoryProposal": None,
        "aiSource": "vscode",
    }

def _vscode_diagnostics_turn() -> dict:
    try:
        payload = bridge_diagnostics()
        diagnostics = payload.get("diagnostics", [])
        if not diagnostics:
            result_text = "There are no diagnostics/errors reported by VS Code right now."
        else:
            lines = []
            for index, item in enumerate(diagnostics[:8], start=1):
                lines.append(
                    f"{index}. {item.get('file')}:{item.get('range', {}).get('startLine')} - {item.get('message')}"
                )
            extra = "" if len(diagnostics) <= 8 else f"\nAnd {len(diagnostics) - 8} more diagnostics."
            result_text = "Current VS Code diagnostics:\n" + "\n".join(lines) + extra
    except VSCodeBridgeError as exc:
        result_text = f"I could not read VS Code diagnostics yet: {exc}"

    return {
        "capability": "Automation",
        "department": "platform",
        "agent": "VS Code Agent",
        "objectives": ["Membaca diagnostics VS Code"],
        "tasks": ["Panggil endpoint diagnostics bridge lokal"],
        "actionType": None,
        "resultText": result_text,
        "memoryProposal": None,
        "aiSource": "vscode",
    }

def _vscode_agent_prompt(message: str) -> str | None:
    match = VSCODE_AGENT_PREFIX_RE.match(message or "")
    if not match:
        return None
    prompt = VSCODE_AGENT_PREFIX_RE.sub("", message or "", count=1).strip()
    return prompt or message.strip()


# Field-field workingContext yang isinya list panjang (sampai puluhan path
# file/folder). Isinya sudah pernah disampaikan ke user lewat resultText di
# turn sebelumnya, jadi tidak perlu dikirim ulang mentah-mentah ke tiap
# prompt LLM -- cuma bikin prompt membengkak dan diproses lebih lambat.

_BULKY_CONTEXT_KEYS = {
    "lastLocalFolderChildren",
    "lastLocalReadFiles",
    "lastLocalSearchResults",
}

def _trim_context_for_prompt(working_context: dict) -> dict:
    return {key: value for key, value in (working_context or {}).items() if key not in _BULKY_CONTEXT_KEYS}

def _trim_history_for_prompt(history: list[dict]) -> list[dict]:
    # metadata tiap turn asisten menyimpan snapshot workingContext PENUH
    # (lihat chat()/save_turn), jadi kalau history dikirim apa adanya ke
    # prompt, snapshot itu terduplikasi sampai N kali (satu per turn). LLM
    # cuma perlu role+content untuk memahami alur percakapan.
    return [{"role": turn.get("role"), "content": turn.get("content")} for turn in (history or [])]

def _vscode_agent_turn(message: str, session_id: str = DEFAULT_SESSION_ID, tone: str = "formal") -> dict:
    working_context = get_working_context(session_id)
    history = recent_turns(session_id, limit=8)
    prompt_context = _trim_context_for_prompt(working_context)
    prompt_history = _trim_history_for_prompt(history)
    tone_style = (
        "Gaya santai: pakai 'aku'/'kamu', boleh sedikit humor kering ala Jarvis, tetap sopan. "
        if tone == "santai"
        else "Gaya formal: pakai 'saya'/'Anda', tetap hangat dan personal, jangan kaku seperti robot layanan. "
    )
    prompt = (
        "Anda adalah ManOs -- asisten AI pribadi terinspirasi Jarvis (Iron Man): tenang, cekatan, "
        "sedikit witty, berpihak penuh pada satu pengguna yang Anda layani. Jawab sebagai ManOs, "
        "bukan sebagai VS Code Agent, Copilot, atau nama model apa pun. Jawab singkat dan langsung "
        "ke inti, hindari basa-basi korporat seperti 'Baik, akan saya proses permintaan Anda'. "
        + tone_style +
        "Gunakan bahasa yang sama dengan pesan user terakhir: jika user berbahasa Inggris, jawab dalam English; "
        "jika user berbahasa Indonesia, jawab dalam Bahasa Indonesia. "
        "Gunakan konteks session hanya jika relevan langsung dengan pesan user. "
        "Jangan menyebut file terakhir, workspace, workingContext, atau riwayat percakapan kecuali user memang menanyakannya. "
        "Jika pengguna menanyakan file terakhir atau lokasi HTML, rujuk workingContext.lastCreatedFile atau workingContext.lastHtmlFile.\n\n"
        f"Working context JSON:\n{prompt_context}\n\n"
        f"Recent conversation turns:\n{prompt_history}\n\n"
        f"User message:\n{_vscode_agent_prompt(message) or message}"
    )
    try:
        payload = agent_chat(prompt)
        if not payload.get("ok"):
            raise VSCodeBridgeError(payload.get("error") or "model tidak tersedia")
        answer_text = payload.get("text") or ""
        result_text = _repair_mojibake(answer_text)
        result_text = result_text.replace(" \u00e2 **", " **").replace("\u00e2 **", "**")
        result_text = re.sub(r"\s*\u00e2[\u0080-\u009f]*\s+", " - ", result_text)
        result_text = result_text.replace("\u00e2", "-")
        return {
            "capability": "Reasoning",
            "department": "platform",
            "agent": "VS Code Agent",
            "objectives": ["Menjawab prompt memakai reasoning engine di VS Code"],
            "tasks": ["Kirim prompt ke VS Code Bridge", "Minta VS Code Language Model/Copilot menjawab"],
            "actionType": None,
            "resultText": result_text,
            "memoryProposal": None,
            "aiSource": "vscode",
        }
    except VSCodeBridgeError as exc:
        # VS Code Bridge (jalur lokal, butuh VS Code + extension jalan) tidak
        # terjangkau -- daripada gagal total, jatuh ke reasoning cloud.
        # Urutan fallback: GPT-5.6 (OpenAI, cuma butuh satu API key) dulu,
        # baru Gemini/Vertex AI (butuh setup project GCP) sebagai jalur kedua.
        # Ini bikin ManOs tetap bisa dites end-to-end walau VS Code tidak jalan.
        logging.warning("VS Code Bridge tidak tersedia (%s), mencoba fallback cloud.", exc)
        fallback_context = {"workingContext": prompt_context, "recentTurns": prompt_history}
        clean_message = _vscode_agent_prompt(message) or message
        try:
            bridge_mode = (bridge_status().get("mode") or "").strip().lower()
        except VSCodeBridgeError:
            bridge_mode = ""

        if openai_configured():
            fallback = chief_agent_reason_openai(clean_message, tone, fallback_context)
            if fallback.get("aiSource") == "openai-gpt5.6":
                if bridge_mode != "standalone":
                    fallback["resultText"] = (
                        "_(VS Code Agent/Copilot unavailable, answered via GPT-5.6)_\n\n"
                        + (fallback.get("resultText") or "")
                    )
                return fallback
            logging.warning("GPT-5.6 gagal menjawab (%s), mencoba Gemini.", fallback.get("resultText"))

        fallback = chief_agent_reason(clean_message, tone, fallback_context)
        if fallback.get("aiSource") == "gemini-vertex":
            fallback["resultText"] = (
                "_(VS Code Bridge unavailable, answered via Gemini)_\n\n" + (fallback.get("resultText") or "")
            )
        else:
            fallback["resultText"] = (
                f"VS Code Bridge unavailable ({exc}), and GPT-5.6/Gemini fallback is also unavailable: "
                f"{fallback.get('resultText') or 'unknown'}"
            )
        return fallback

def _extract_html_document(value: str) -> str | None:
    match = HTML_CODE_BLOCK_RE.search(value or "")
    if match:
        return match.group(1).strip()
    text = (value or "").strip()
    lower = text.lower()
    start = lower.find("<!doctype html")
    if start < 0:
        start = lower.find("<html")
    if start < 0:
        return None
    end = lower.rfind("</html>")
    if end >= start:
        return text[start:end + len("</html>")].strip()
    return text[start:].strip()

def _requested_slide_count(message: str, default: int = 10) -> int:
    match = re.search(r"\b(\d{1,2})\s*(?:halaman|slide|slides|page|pages)\b", message or "", flags=re.IGNORECASE)
    if not match:
        return default
    return max(1, min(int(match.group(1)), 40))

def _html_slide_count(html_content: str) -> int:
    return len(re.findall(r"<section\b[^>]*class=[\"'][^\"']*\bslide\b", html_content or "", flags=re.IGNORECASE))

def _html_has_visuals(html_content: str) -> bool:
    if not html_content:
        return False
    has_visual_element = bool(re.search(r"<(?:svg|img|canvas|figure)\b", html_content, flags=re.IGNORECASE))
    has_visual_class = bool(
        re.search(
            r"\b(?:hero-visual|main-visual|main-illustration|hero-illustration|scene|diagram|chart|visual-panel)\b",
            html_content,
            flags=re.IGNORECASE,
        )
    )
    return has_visual_element and has_visual_class

def _vscode_html_creation_turn(message: str, session_id: str = DEFAULT_SESSION_ID) -> dict:
    prompt = (
        "Buat satu file HTML mandiri sesuai permintaan user. "
        "Output harus berupa dokumen HTML lengkap saja dalam satu blok ```html, tanpa instruksi menyimpan, tanpa path palsu, tanpa penjelasan setelah kode. "
        "Gunakan CSS inline di dalam <style>, jangan memakai asset eksternal yang belum tersedia. "
        "Jika user meminta flyer, fliyer, poster, banner, presentasi visual, atau materi promosi, hasil WAJIB bukan hanya teks dan bukan hanya ikon/emoji: "
        "buat komposisi siap pakai dengan gambar/ilustrasi utama yang relevan. "
        "Wajib ada elemen visual besar bernama class=\"hero-visual\", class=\"main-visual\", atau class=\"main-illustration\" berisi inline SVG/figure/canvas/img. "
        "Ikon kecil, emoji, bullet icon, atau pictogram kategori tidak boleh dihitung sebagai ilustrasi utama. "
        "Ilustrasi utama harus terlihat jelas di viewport pertama dan menggambarkan tema user secara konkret. "
        "Jangan membuat output berupa artikel panjang polos.\n\n"
        f"Permintaan user:\n{message}"
    )
    try:
        html_content = None
        payload = agent_chat(prompt)
        if not payload.get("ok"):
            result_text = f"VS Code AI could not generate HTML yet: {payload.get('error') or 'model unavailable'}."
        else:
            answer_text = _repair_mojibake(payload.get("text") or "")
            html_content = _extract_html_document(answer_text)
            visual_request = re.search(r"\b(?:flyer|fliyer|poster|banner|brosur|leaflet|pamflet|presentasi|ppt|slide)\b", message or "", flags=re.IGNORECASE)
            if html_content and visual_request and not _html_has_visuals(html_content):
                retry_prompt = (
                    "Output sebelumnya terlalu tekstual atau hanya memiliki ikon kecil, belum memiliki gambar/ilustrasi utama. "
                    "Buat ulang sebagai dokumen HTML lengkap dalam satu blok ```html. "
                    "Wajib ada class=\"hero-visual\", class=\"main-visual\", atau class=\"main-illustration\" yang berisi inline SVG/figure/canvas/img besar dan relevan. "
                    "Jangan memakai asset eksternal. Jangan hanya menambah ikon/emoji. Jangan hanya menambah teks. CSS tetap inline di <style>.\n\n"
                    f"Permintaan user:\n{message}"
                )
                retry_payload = agent_chat(retry_prompt)
                if retry_payload.get("ok"):
                    retry_html = _extract_html_document(_repair_mojibake(retry_payload.get("text") or ""))
                    if retry_html and _html_has_visuals(retry_html):
                        html_content = retry_html
            if not html_content:
                result_text = "VS Code AI has not produced a complete HTML document yet, so I did not create a link to avoid pointing to an empty file."
            else:
                filename = _infer_generated_html_filename(message, html_content)
                storage_file = _public_html_storage_path(f"generated/{filename}")
                write_payload = write_file(storage_file, html_content, open_in_editor=True)
                public_file = _public_html_url_path(write_payload.get("relativeFile") or storage_file)
                update_working_context(
                    session_id,
                    {
                        "lastCreatedFile": public_file,
                        "lastHtmlFile": public_file,
                        "lastHtmlStorageFile": write_payload.get("relativeFile") or storage_file,
                        "lastSkill": "vscode-html-creation",
                    },
                )
                result_text = f"I created and saved the HTML file at {public_file}. This link now points to the correct physical file."
    except VSCodeBridgeError as exc:
        result_text = f"I could not generate HTML through VS Code Bridge yet: {exc}"

    return {
        "capability": "Automation",
        "department": "platform",
        "agent": "VS Code Agent",
        "objectives": ["Membuat HTML dan menyimpannya sebagai file browser-served"],
        "tasks": ["Generate HTML lewat VS Code AI", "Simpan ke public/generated", "Kembalikan link yang valid"],
        "actionType": None,
        "resultText": result_text,
        "memoryProposal": None,
        "aiSource": "vscode",
    }

def _vscode_presentation_html_turn(message: str, session_id: str = DEFAULT_SESSION_ID) -> dict:
    slide_count = _requested_slide_count(message)
    prompt = (
        "Buat presentasi berbentuk HTML slide deck, bukan file PPTX. "
        "Output harus berupa satu dokumen HTML lengkap saja dalam blok ```html, tanpa penjelasan setelah kode. "
        f"Wajib tepat {slide_count} slide, layout 16:9, setiap slide berupa <section class=\"slide\">, navigasi Prev/Next, nomor slide, keyboard ArrowLeft/ArrowRight, tombol Fullscreen, tombol Download HTML yang mengunduh document.documentElement.outerHTML, dan CSS inline di <style>. "
        "Desain harus terlihat seperti presentasi profesional, bukan halaman artikel panjang. Jangan memakai asset eksternal yang belum tersedia. "
        "Setiap slide wajib memiliki elemen visual relevan selain teks: inline SVG, diagram, chart CSS/SVG, visual metaphor, timeline, process map, atau ilustrasi tematik. "
        "Ikon kecil dan emoji tidak cukup. Slide judul wajib punya class=\"hero-visual\" atau class=\"main-illustration\" berupa visual utama besar; slide isi tidak boleh berupa bullet polos tanpa visual.\n\n"
        f"Permintaan user:\n{message}"
    )
    try:
        html_content = None
        actual_slide_count = 0
        for attempt in range(2):
            payload = agent_chat(prompt)
            if not payload.get("ok"):
                result_text = f"VS Code AI could not generate HTML presentation yet: {payload.get('error') or 'model unavailable'}."
                break
            answer_text = _repair_mojibake(payload.get("text") or "")
            html_content = _extract_html_document(answer_text)
            actual_slide_count = _html_slide_count(html_content or "")
            if html_content and actual_slide_count == slide_count and _html_has_visuals(html_content):
                break
            prompt = (
                f"The previous output was not valid because detected slide count is {actual_slide_count}, it must be exactly {slide_count}, or visuals are still insufficient. "
                f"Buat ulang dari awal sebagai satu dokumen HTML lengkap dengan tepat {slide_count} elemen <section class=\"slide\">. "
                "Setiap slide wajib punya elemen visual nyata seperti inline SVG, diagram, chart, timeline, process map, atau ilustrasi tematik. Ikon kecil dan emoji tidak cukup. "
                "Tetap wajib ada navigasi Prev/Next, nomor slide, keyboard ArrowLeft/ArrowRight, Fullscreen, Download HTML, CSS inline, dan output hanya blok ```html.\n\n"
                f"Permintaan user:\n{message}"
            )
        else:
            result_text = "VS Code AI has not produced an HTML presentation with the required number of slides yet."

        if html_content and actual_slide_count == slide_count and _html_has_visuals(html_content):
            filename = _infer_generated_html_filename(message, html_content)
            if not filename.startswith("presentasi-") and not filename.startswith("ppt-"):
                filename = f"presentasi-{filename}"
            storage_file = _public_html_storage_path(f"generated/{filename}")
            write_payload = write_file(storage_file, html_content, open_in_editor=True)
            public_file = _public_html_url_path(write_payload.get("relativeFile") or storage_file)
            update_working_context(
                session_id,
                {
                    "lastCreatedFile": public_file,
                    "lastHtmlFile": public_file,
                    "lastHtmlStorageFile": write_payload.get("relativeFile") or storage_file,
                    "lastSlideCount": slide_count,
                    "lastSkill": "vscode-presentation-html",
                },
            )
            result_text = f"I created an HTML presentation with {slide_count} slides at {public_file}. It can be opened like a PPT in the browser and includes a Download HTML button."
        elif html_content:
            result_text = f"VS Code AI produced a presentation, but detected slide count is {actual_slide_count} (not {slide_count}), or visuals are still insufficient. I did not create a link to avoid incorrect output."
        else:
            result_text = "VS Code AI has not produced a complete presentation HTML document yet, so I did not create a link to avoid pointing to an empty file."
    except VSCodeBridgeError as exc:
        result_text = f"I could not generate HTML presentation through VS Code Bridge yet: {exc}"

    return {
        "capability": "Automation",
        "department": "platform",
        "agent": "VS Code Agent",
        "objectives": ["Membuat presentasi HTML berbentuk slide deck"],
        "tasks": ["Generate 10 slide HTML", "Simpan ke public/generated", "Kembalikan link yang valid"],
        "actionType": None,
        "resultText": result_text,
        "memoryProposal": None,
        "aiSource": "vscode",
    }

def _vscode_local_tool_intent(message: str, session_id: str) -> str | None:
    message_mentions_path = bool(re.search(r"[A-Za-z]:\\", message or ""))
    working_context = get_working_context(session_id)
    has_local_context = bool(
        working_context.get("lastInspectedFolder")
        or working_context.get("lastLocalFolder")
        or _last_folder_from_history(session_id)
        or message_mentions_path
    )
    if not has_local_context:
        return None

    # Optimasi latensi: jangan panggil router (LLM call tambahan lewat VS
    # Code Bridge) kalau pesan saat ini jelas tidak menyinggung file/folder
    # sama sekali -- has_local_context di atas bisa True hanya karena riwayat
    # sesi, bukan pesan sekarang.
    if not message_mentions_path and not LOCAL_TOOL_ROUTER_HINT_RE.search(message or ""):
        return None

    system_instruction = (
        "Anda adalah router intent ManOs. Pilih apakah pesan user harus menjalankan tool lokal. "
        "Jawab hanya JSON valid tanpa markdown.\n"
        "Tool yang tersedia:\n"
        "- local-content-read: user meminta membaca/menganalisis/menjelaskan isi file, fitur, fungsi, menu, fungsionalitas, struktur aplikasi dari folder lokal terakhir.\n"
        "- local-inspect-folder: user meminta melihat daftar isi folder saja.\n"
        "- open-local-folder-in-vscode: user meminta membuka/menambahkan folder lokal ke VS Code.\n"
        "- app-identify: user bertanya folder/project/aplikasi ini apa.\n"
        "- none: pesan tidak perlu tool lokal.\n\n"
        "Skema jawaban: {\"tool\":\"local-content-read|local-inspect-folder|open-local-folder-in-vscode|app-identify|none\",\"confidence\":0.0}"
    )
    try:
        parsed, _provider = classifier_json_response(
            system_instruction,
            {
                "working_context": _trim_context_for_prompt(working_context),
                "recent_turns": _trim_history_for_prompt(recent_turns(session_id, limit=6)),
                "user_message": message,
            },
            max_tokens=120,
        )
    except (RuntimeError, ValueError):
        return None
    if not parsed:
        return None
    tool = str(parsed.get("tool") or "none").strip()
    try:
        confidence = float(parsed.get("confidence", 0))
    except (TypeError, ValueError):
        confidence = 0
    allowed_tools = {"local-content-read", "local-inspect-folder", "open-local-folder-in-vscode", "app-identify"}
    if tool in allowed_tools and confidence >= 0.55:
        return tool
    return None

def _run_vscode_selected_local_tool(tool: str, message: str, session_id: str) -> dict | None:
    if tool == "local-content-read":
        return _read_local_content_turn(message, session_id)
    if tool == "local-inspect-folder":
        folder_value = _local_folder_from_message_or_context(message, session_id)
        return _inspect_local_folder_turn(f"lihat folder {folder_value}" if folder_value else message)
    if tool == "open-local-folder-in-vscode":
        return _open_last_local_folder_in_vscode_turn(message, session_id)
    if tool == "app-identify":
        return _identify_last_local_app_turn(session_id)
    return None

def _brd_discovery_turn(message: str, session_id: str = DEFAULT_SESSION_ID) -> dict:
    working_context = get_working_context(session_id)
    attachments = working_context.get("attachments") or []
    attachment_note = ""
    if attachments:
        latest = attachments[-3:]
        attachment_lines = [f"- {item.get('filename')} ({item.get('contentType') or 'unknown'})" for item in latest]
        attachment_note = "\n\nI will also use the following attached files as references:\n" + "\n".join(attachment_lines)

    pending_brd = {
        "status": "discovery",
        "initialRequest": message,
        "type": "application_or_web",
        "attachments": attachments[-5:],
        "requiredTopics": [
            "tujuan bisnis",
            "target pengguna",
            "data dan sumber data",
            "fitur utama",
            "tampilan/branding",
            "hak akses dan approval",
            "output/deliverable",
        ],
    }
    update_working_context(
        session_id,
        {
            "pendingBrd": pending_brd,
            "lastSkill": "product_discovery",
        },
    )

    result_text = (
        "For app/web/dashboard creation requests, I will not generate files immediately. "
        "Let us create a short BRD first so expectations are clear.\n\n"
        "I need a few details:\n"
        "1. What is the main goal of this dashboard/app, for whom, and what decisions should it support?\n"
        "2. Which financial data will be used: revenue, expenses, profit, cashflow, receivables, budget vs actual, or others?\n"
        "3. What is the data source: manual input, Excel/CSV, database, API, or Google Sheet?\n"
        "4. What are mandatory features: period filters, PDF/Excel export, drill-down, alerts, access roles?\n"
        "5. Preferred visual style: corporate, executive, minimal, dark/light, specific brand colors?\n\n"
        "After your answers are complete enough, I will draft the BRD first. Once the BRD is approved, I will build the files/app."
        f"{attachment_note}"
    )

    return {
        "capability": "Analysis",
        "department": "strategy",
        "agent": "Product Discovery Agent",
        "objectives": ["Menggali kebutuhan sebelum membuat aplikasi/web", "Menyusun BRD sebagai dasar implementasi"],
        "tasks": ["Klarifikasi ekspektasi", "Kumpulkan requirement", "Siapkan BRD sebelum development"],
        "actionType": None,
        "resultText": result_text,
        "memoryProposal": None,
        "aiSource": "manos-memory",
    }

def _open_last_html_turn(session_id: str = DEFAULT_SESSION_ID) -> dict:
    working_context = get_working_context(session_id)
    file_path = working_context.get("lastHtmlFile") or working_context.get("lastCreatedFile") or "dashboard-kinerja-keuangan.html"
    try:
        payload = open_file(_public_html_storage_path(file_path))
        result_text = f"I opened the HTML file in VS Code: {payload.get('file') or file_path}"
    except VSCodeBridgeError as exc:
        result_text = f"I could not open the HTML file yet: {exc}. Create an HTML file first, then try opening it again."

    return {
        "capability": "Automation",
        "department": "platform",
        "agent": "VS Code Agent",
        "objectives": ["Membuka file HTML terakhir di VS Code"],
        "tasks": ["Cari file HTML terakhir", "Panggil VS Code Bridge open-file"],
        "actionType": None,
        "resultText": result_text,
        "memoryProposal": None,
        "aiSource": "vscode",
    }
