from typing import Any

from ...whatsapp_client import whatsapp_settings_status
from ..base import Skill, SkillMetadata


class WhatsAppSkill(Skill):
    metadata = SkillMetadata(
        id="whatsapp",
        name="WhatsApp Skill",
        capability="Communication",
        department="communication",
        description="Membaca status WhatsApp Cloud API dan pesan yang masuk lewat webhook.",
        actions=(),
    )

    def status(self) -> dict[str, Any]:
        details = whatsapp_settings_status()
        return {
            **self.metadata.__dict__,
            "configured": bool(details.get("configured")),
            "connected": bool(details.get("configured")),
            "details": details,
        }
