"""File attachment upload endpoint: stores the file, hands its folder off to
VS Code, and records it in the session's working context."""

from datetime import datetime, timezone

from fastapi import APIRouter, File, Form, HTTPException, UploadFile

from ..vscode_bridge_client import VSCodeBridgeError, open_folder
from ..memory.conversation_store import get_working_context, save_turn, update_working_context
from ..core.patterns import DEFAULT_SESSION_ID, MAX_ATTACHMENT_BYTES
from ..core.text_utils import _safe_filename
from ..turns.attachments import _attachment_storage_path, _attachment_summary, _decode_attachment_text

router = APIRouter()


@router.post("/api/attachments")
async def upload_attachment(sessionId: str = Form(default=DEFAULT_SESSION_ID), file: UploadFile = File(...)):
    content = await file.read()
    if len(content) > MAX_ATTACHMENT_BYTES:
        max_mb = MAX_ATTACHMENT_BYTES // (1024 * 1024)
        raise HTTPException(status_code=413, detail=f"Ukuran file maksimal {max_mb} MB untuk attachment diskusi.")

    filename = _safe_filename(file.filename or "attachment")
    attachment_id = f"att-{int(datetime.now(timezone.utc).timestamp() * 1000)}"
    stored_path, workspace_path = _attachment_storage_path(sessionId, attachment_id, filename)
    with stored_path.open("wb") as output:
        output.write(content)
    handoff_status = "not-started"
    handoff_error = None
    try:
        open_folder(str(stored_path.parent))
        handoff_status = "ready"
    except VSCodeBridgeError as exc:
        handoff_status = "failed"
        handoff_error = str(exc)
    text = _decode_attachment_text(filename, file.content_type, content)
    attachment = {
        "id": attachment_id,
        "filename": filename,
        "contentType": file.content_type,
        "size": len(content),
        "storedPath": str(stored_path),
        "workspacePath": workspace_path,
        "vscodeHandoff": handoff_status,
        "vscodeHandoffError": handoff_error,
        "text": text,
        "summary": _attachment_summary(filename, text),
        "attachedAt": datetime.now(timezone.utc).isoformat(),
    }

    working_context = get_working_context(sessionId)
    attachments = (working_context.get("attachments") or [])[-9:]
    attachments.append(attachment)
    update_working_context(
        sessionId,
        {
            "attachments": attachments,
            "lastAttachment": attachment,
            "lastSkill": "attachment_context",
        },
    )
    save_turn(
        sessionId,
        "user",
        f"[Attachment] {filename}",
        ai_source="attachment",
        metadata={"attachment": {key: value for key, value in attachment.items() if key != "text"}},
    )

    return {
        "ok": True,
        "attachment": {key: value for key, value in attachment.items() if key != "text"},
        "resultText": f"File {filename} has been attached and copied to the working folder {workspace_path}. It will be used as context for the next discussion.",
    }
