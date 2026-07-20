from typing import Any

from ...gmail_client import GmailIntegrationError, gmail_settings_status, send_reply_email
from ..base import Skill, SkillExecutionError, SkillMetadata


class EmailSkill(Skill):
    metadata = SkillMetadata(
        id="email",
        name="Email Skill",
        capability="Communication",
        department="communication",
        description="Membaca Gmail, membuat draf balasan, dan mengirim email setelah approval.",
        actions=("send_email",),
    )

    def status(self) -> dict[str, Any]:
        details = gmail_settings_status()
        configured = bool(details.get("token_present") and details.get("credentials_present"))
        return {
            **self.metadata.__dict__,
            "configured": configured,
            "connected": configured,
            "details": details,
        }

    def execute_approved(self, action_type: str, payload: dict[str, Any]) -> dict[str, Any]:
        if action_type != "send_email":
            raise SkillExecutionError(f"Email Skill tidak mendukung action {action_type}.")

        try:
            sent = send_reply_email(
                to=payload.get("to") or "",
                subject=payload.get("subject") or "",
                body=payload.get("body") or "",
                thread_id=payload.get("threadId"),
                in_reply_to=payload.get("inReplyTo"),
            )
        except GmailIntegrationError as exc:
            raise SkillExecutionError(str(exc)) from exc

        return {
            "ok": True,
            "skillId": self.metadata.id,
            "actionType": action_type,
            "resultText": f"Email was sent to {sent['to']} with subject \"{sent['subject']}\".",
            "sent": sent,
        }
