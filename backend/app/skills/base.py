from dataclasses import dataclass
from typing import Any


class SkillExecutionError(Exception):
    pass


@dataclass(frozen=True)
class SkillMetadata:
    id: str
    name: str
    capability: str
    department: str
    description: str
    actions: tuple[str, ...] = ()


class Skill:
    metadata: SkillMetadata

    def status(self) -> dict[str, Any]:
        return {
            **self.metadata.__dict__,
            "configured": False,
            "connected": False,
            "details": {},
        }

    def can_execute(self, action_type: str) -> bool:
        return action_type in self.metadata.actions

    def execute_approved(self, action_type: str, payload: dict[str, Any]) -> dict[str, Any]:
        raise SkillExecutionError(f"Skill {self.metadata.id} belum mendukung action {action_type}.")
