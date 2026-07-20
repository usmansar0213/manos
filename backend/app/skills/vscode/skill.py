from typing import Any

from ...vscode_bridge_client import VSCodeBridgeError, agent_chat, bridge_status, is_extension_bridge
from ..base import Skill, SkillMetadata


class VSCodeSkill(Skill):
    metadata = SkillMetadata(
        id="vscode",
        name="VS Code Skill",
        capability="Automation",
        department="platform",
        description="Menghubungkan ManOs ke VS Code Bridge untuk workspace, diagnostics, file, dan VS Code Agent.",
        actions=("run_new_automation",),
    )

    def status(self) -> dict[str, Any]:
        try:
            details = bridge_status()
            agent_connected = is_extension_bridge(details) and details.get("agentConnected", True) is not False
            connected = agent_connected
        except VSCodeBridgeError as exc:
            details = {"error": str(exc)}
            agent_connected = False
            connected = False

        return {
            **self.metadata.__dict__,
            "configured": True,
            "connected": connected,
            "fileBridgeConnected": bool(details.get("ok")) if isinstance(details, dict) else False,
            "agentConnected": agent_connected,
            "details": details,
        }

    def execute_approved(self, action_type: str, payload: dict[str, Any]) -> dict[str, Any]:
        if action_type != "run_new_automation":
            return super().execute_approved(action_type, payload)

        prompt = str(payload.get("prompt") or "").strip()
        if not prompt:
            raise VSCodeBridgeError("Automation prompt is empty.")

        try:
            result = agent_chat(prompt)
        except VSCodeBridgeError as exc:
            raise VSCodeBridgeError(f"VS Code Agent is unavailable: {exc}") from exc

        if not result.get("ok"):
            raise VSCodeBridgeError(result.get("error") or "VS Code Agent failed to run automation.")

        return {
            "ok": True,
            "source": "vscode",
            "resultText": result.get("text") or "VS Code Agent has processed the approved automation.",
        }
