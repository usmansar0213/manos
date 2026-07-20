"""Attachment ingestion, summarisation (xlsx/docx/text), and the "study last
attachment" turn builder.
"""

import re
from pathlib import Path

from ..vscode_bridge_client import VSCodeBridgeError, agent_chat
from ..memory.conversation_store import get_working_context
from ..core.patterns import ATTACHMENT_TEXT_EXTENSIONS, MAX_ATTACHMENT_TEXT_CHARS, WHITESPACE_RE
from ..core.text_utils import _repair_mojibake, _slug_filename, _safe_filename


def _decode_attachment_text(filename: str, content_type: str | None, data: bytes) -> str | None:
    extension = "." + filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    looks_text = (content_type or "").startswith("text/") or extension in ATTACHMENT_TEXT_EXTENSIONS
    if not looks_text:
        return None
    for encoding in ("utf-8", "utf-8-sig", "latin-1"):
        try:
            return data.decode(encoding, errors="replace")[:MAX_ATTACHMENT_TEXT_CHARS]
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace")[:MAX_ATTACHMENT_TEXT_CHARS]

def _attachment_summary(filename: str, text: str | None) -> str:
    if not text:
        return "File berhasil dilampirkan dan disimpan sebagai referensi. Isi file biner seperti PDF/PPTX belum diekstrak sebagai teks."
    cleaned = WHITESPACE_RE.sub(" ", text).strip()
    if len(cleaned) <= 500:
        return cleaned
    return cleaned[:500].rsplit(" ", 1)[0] + "..."

def _attachment_storage_path(session_id: str, attachment_id: str, filename: str) -> tuple[Path, str]:
    safe_session = _slug_filename(session_id, fallback="default")
    storage_dir = Path(__file__).resolve().parents[2] / "workspace" / "attachments" / safe_session
    storage_dir.mkdir(parents=True, exist_ok=True)
    safe_name = _safe_filename(filename)
    target = storage_dir / f"{attachment_id}-{safe_name}"
    workspace_path = f"workspace/attachments/{safe_session}/{target.name}"
    return target, workspace_path

def _cell_preview(value) -> str:
    if value is None:
        return ""
    text = WHITESPACE_RE.sub(" ", str(value)).strip()
    return text[:80]

def _summarize_xlsx_file(path: Path, max_sheets: int = 8, max_columns: int = 12, max_rows: int = 3) -> str:
    try:
        from openpyxl import load_workbook
    except ImportError as exc:
        raise RuntimeError("Library openpyxl belum terpasang di backend.") from exc

    workbook = load_workbook(path, read_only=True, data_only=True)
    try:
        sections = []
        for sheet_name in workbook.sheetnames[:max_sheets]:
            sheet = workbook[sheet_name]
            rows = list(sheet.iter_rows(min_row=1, max_row=min(sheet.max_row or 1, max_rows + 1), values_only=True))
            header = [_cell_preview(value) for value in (rows[0] if rows else [])]
            header = [value for value in header[:max_columns] if value]
            samples = []
            for row in rows[1:max_rows + 1]:
                values = [_cell_preview(value) for value in row[:max_columns]]
                values = [value for value in values if value]
                if values:
                    samples.append(" | ".join(values[:max_columns]))
            section = [f"- {sheet_name}: {sheet.max_row} baris x {sheet.max_column} kolom"]
            if header:
                section.append(f"  Kolom awal: {', '.join(header)}")
            if samples:
                section.append("  Contoh data: " + " ; ".join(samples[:max_rows]))
            sections.append("\n".join(section))
        extra = "" if len(workbook.sheetnames) <= max_sheets else f"\nDan {len(workbook.sheetnames) - max_sheets} sheet lainnya."
        return "\n".join(sections) + extra
    finally:
        workbook.close()

def _summarize_docx_file(path: Path, max_paragraphs: int = 80, max_tables: int = 8, max_rows: int = 8, max_chars: int = 14000) -> str:
    try:
        from docx import Document
    except ImportError as exc:
        raise RuntimeError("Library python-docx belum terpasang di backend.") from exc

    document = Document(path)
    sections = []
    paragraphs = [WHITESPACE_RE.sub(" ", paragraph.text).strip() for paragraph in document.paragraphs]
    paragraphs = [paragraph for paragraph in paragraphs if paragraph]
    if paragraphs:
        selected = paragraphs[:max_paragraphs]
        sections.append("Paragraf dokumen:\n" + "\n".join(f"- {paragraph}" for paragraph in selected))
        if len(paragraphs) > max_paragraphs:
            sections.append(f"Dan {len(paragraphs) - max_paragraphs} paragraf lainnya.")

    table_sections = []
    for table_index, table in enumerate(document.tables[:max_tables], start=1):
        rows = []
        for row in table.rows[:max_rows]:
            values = [WHITESPACE_RE.sub(" ", cell.text).strip() for cell in row.cells]
            values = [value for value in values if value]
            if values:
                rows.append(" | ".join(values))
        if rows:
            table_sections.append(f"Tabel {table_index}:\n" + "\n".join(f"- {row}" for row in rows))
    if table_sections:
        sections.append("Tabel dokumen:\n" + "\n\n".join(table_sections))
        if len(document.tables) > max_tables:
            sections.append(f"Dan {len(document.tables) - max_tables} tabel lainnya.")

    summary = "\n\n".join(sections).strip()
    if not summary:
        return "Dokumen Word berhasil dibuka, tetapi tidak ditemukan paragraf atau tabel berisi teks."
    if len(summary) > max_chars:
        return summary[:max_chars].rsplit(" ", 1)[0] + "..."
    return summary

def _ask_vscode_to_study_attachment(filename: str, attachment: dict, extracted_context: str, user_message: str) -> str:
    prompt = (
        "Anda adalah reasoning engine ManOs di VS Code. User meminta mempelajari attachment terakhir. "
        "File attachment sudah disalin ke folder kerja workspace ManOs agar bisa dirujuk dari VS Code. "
        "Gunakan path file dan konteks hasil pembacaan backend di bawah ini untuk menjelaskan isi data secara natural, ringkas, dan berguna. "
        "Jika konteks masih berupa metadata saja, berikan langkah analisis yang bisa dilakukan dari file workspace tersebut.\n\n"
        f"User message:\n{user_message}\n\n"
        f"Attachment metadata:\n"
        f"- filename: {filename}\n"
        f"- contentType: {attachment.get('contentType')}\n"
        f"- size: {attachment.get('size')} bytes\n"
        f"- workspacePath: {attachment.get('workspacePath') or attachment.get('publicPath')}\n"
        f"- storedPath: {attachment.get('storedPath')}\n\n"
        f"Extracted context:\n{extracted_context}"
    )
    payload = agent_chat(prompt)
    if payload.get("ok") and payload.get("text"):
        text = _repair_mojibake(payload.get("text") or "").strip()
        text = re.sub(r"\s*â[\u0080-\u009f]*\s+", " - ", text)
        return text.replace("â", "-")
    return "VS Code AI belum mengembalikan analisis untuk attachment ini."

def _study_last_attachment_turn(session_id: str, user_message: str = "pelajari data ini") -> dict:
    working_context = get_working_context(session_id)
    attachment = working_context.get("lastAttachment") or ((working_context.get("attachments") or [None])[-1])
    if not attachment:
        result_text = "Saya belum menemukan file lampiran terakhir untuk dipelajari. Lampirkan file dulu, lalu minta saya pelajari lagi."
        context_patch = {"lastSkill": "attachment-study"}
    else:
        filename = attachment.get("filename") or "file lampiran"
        stored_path = Path(attachment.get("storedPath") or "")
        suffix = stored_path.suffix.lower() or ("." + filename.rsplit(".", 1)[-1].lower() if "." in filename else "")
        if attachment.get("text"):
            summary = _attachment_summary(filename, attachment.get("text"))
            try:
                result_text = _ask_vscode_to_study_attachment(filename, attachment, summary, user_message)
            except VSCodeBridgeError:
                result_text = f"Saya sudah mempelajari file {filename}. Ringkasan awal isi teksnya:\n{summary}"
            context_patch = {"lastStudiedAttachment": attachment, "lastAttachmentStudy": summary, "lastSkill": "attachment-study"}
        elif suffix in {".xlsx", ".xlsm"} and stored_path.exists():
            try:
                summary = _summarize_xlsx_file(stored_path)
                try:
                    result_text = _ask_vscode_to_study_attachment(filename, attachment, summary, user_message)
                except VSCodeBridgeError:
                    result_text = f"Saya sudah membaca struktur workbook {filename}. Ringkasan awal data:\n{summary}"
                context_patch = {"lastStudiedAttachment": attachment, "lastAttachmentStudy": summary, "lastSkill": "attachment-study"}
            except Exception as exc:
                result_text = f"File {filename} sudah terlampir, tetapi saya belum bisa membaca isi Excel-nya: {exc}"
                context_patch = {"lastStudiedAttachment": attachment, "lastSkill": "attachment-study"}
        elif suffix == ".docx" and stored_path.exists():
            try:
                summary = _summarize_docx_file(stored_path)
                try:
                    result_text = _ask_vscode_to_study_attachment(filename, attachment, summary, user_message)
                except VSCodeBridgeError:
                    result_text = f"Saya sudah membaca isi dokumen Word {filename}. Ringkasan awal dokumen:\n{summary}"
                context_patch = {"lastStudiedAttachment": attachment, "lastAttachmentStudy": summary, "lastSkill": "attachment-study"}
            except Exception as exc:
                result_text = f"File {filename} sudah terlampir, tetapi saya belum bisa membaca isi dokumen Word-nya: {exc}"
                context_patch = {"lastStudiedAttachment": attachment, "lastSkill": "attachment-study"}
        elif stored_path.exists():
            summary = (
                f"File {filename} sudah terlampir dan tersimpan sebagai referensi di {attachment.get('workspacePath') or attachment.get('publicPath')}. "
                "Untuk saat ini saya baru menyimpan metadata file ini; ekstraksi isi otomatis untuk format ini belum aktif."
            )
            try:
                result_text = _ask_vscode_to_study_attachment(filename, attachment, summary, user_message)
            except VSCodeBridgeError:
                result_text = summary
            context_patch = {"lastStudiedAttachment": attachment, "lastSkill": "attachment-study"}
        else:
            result_text = f"Saya menemukan metadata lampiran {filename}, tetapi file fisiknya belum ditemukan di penyimpanan lokal."
            context_patch = {"lastStudiedAttachment": attachment, "lastSkill": "attachment-study"}

    return {
        "capability": "Analysis",
        "department": "platform",
        "agent": "Attachment Study Tool",
        "objectives": ["Mempelajari file lampiran terakhir", "Menjadikan data lampiran sebagai konteks diskusi"],
        "tasks": ["Ambil attachment terakhir", "Baca struktur file jika didukung", "Simpan ringkasan ke working context"],
        "actionType": None,
        "resultText": result_text,
        "memoryProposal": None,
        "aiSource": "attachment",
        "contextPatch": context_patch,
    }

def _has_attachment_context(session_id: str) -> bool:
    working_context = get_working_context(session_id)
    return bool(working_context.get("lastAttachment") or working_context.get("attachments"))
