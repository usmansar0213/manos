"""Raw VS Code Bridge endpoints (status/workspace/diagnostics/open-file/
open-folder/agent-chat) -- distinct from the NLU-driven vscode turns in
app/turns/vscode_turns.py used by /api/chat."""

from fastapi import APIRouter

from ..vscode_bridge_client import (
    VSCodeBridgeError,
    agent_chat,
    bridge_diagnostics,
    bridge_status,
    bridge_workspace,
    is_extension_bridge,
    open_file,
    open_folder,
)
from ..models.chat import VSCodeAgentRequest

router = APIRouter()


@router.get("/api/vscode/status")
def vscode_status():
    try:
        status = bridge_status()
        agent_connected = is_extension_bridge(status) and status.get("agentConnected", True) is not False
        return {
            "source": "vscode",
            "connected": agent_connected,
            "agentConnected": agent_connected,
            "fileBridgeConnected": bool(status.get("ok")),
            "bridge": status,
        }
    except VSCodeBridgeError as exc:
        return {
            "source": "vscode",
            "connected": False,
            "agentConnected": False,
            "fileBridgeConnected": False,
            "error": str(exc),
        }


@router.get("/api/vscode/workspace")
def vscode_workspace():
    try:
        return {"source": "vscode", "connected": True, **bridge_workspace()}
    except VSCodeBridgeError as exc:
        return {"source": "vscode", "connected": False, "error": str(exc), "folders": []}


@router.get("/api/vscode/diagnostics")
def vscode_diagnostics():
    try:
        return {"source": "vscode", "connected": True, **bridge_diagnostics()}
    except VSCodeBridgeError as exc:
        return {"source": "vscode", "connected": False, "error": str(exc)}


@router.post("/api/vscode/open-file")
def vscode_open_file(file: str):
    try:
        return {"source": "vscode", "connected": True, **open_file(file)}
    except VSCodeBridgeError as exc:
        return {"source": "vscode", "connected": False, "error": str(exc)}


@router.post("/api/vscode/open-folder")
def vscode_open_folder(folder: str):
    try:
        return {"source": "vscode", "connected": True, **open_folder(folder)}
    except VSCodeBridgeError as exc:
        return {"source": "vscode", "connected": False, "error": str(exc)}


@router.post("/api/vscode/agent-chat")
def vscode_agent_chat(payload: VSCodeAgentRequest):
    try:
        return {"source": "vscode", "connected": True, **agent_chat(payload.message)}
    except VSCodeBridgeError as exc:
        return {"source": "vscode", "connected": False, "error": str(exc)}
