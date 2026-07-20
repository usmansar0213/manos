from typing import Any

from .base import Skill, SkillExecutionError
from .calendar import CalendarSkill
from .email import EmailSkill
from .marketplace import MarketplaceSkill
from .media import MediaSkill
from .vscode import VSCodeSkill
from .whatsapp import WhatsAppSkill


class SkillRegistry:
    def __init__(self, skills: list[Skill]):
        self._skills = skills

    def skills(self) -> list[Skill]:
        return list(self._skills)

    def statuses(self) -> list[dict[str, Any]]:
        return [skill.status() for skill in self._skills]

    def action_owner(self, action_type: str) -> Skill | None:
        for skill in self._skills:
            if skill.can_execute(action_type):
                return skill
        return None

    def execute_approved(self, action_type: str, payload: dict[str, Any]) -> dict[str, Any]:
        owner = self.action_owner(action_type)
        if not owner:
            raise SkillExecutionError(f"Belum ada skill yang menangani action {action_type}.")
        return owner.execute_approved(action_type, payload)


skill_registry = SkillRegistry([
    EmailSkill(),
    WhatsAppSkill(),
    VSCodeSkill(),
    CalendarSkill(),
    MediaSkill(),
    MarketplaceSkill(),
])
