"""Main /api/chat endpoint: intent classifier routing, deterministic fallback
lanes (backend_app/vscode/web), then a general VS Code Agent / Gemini
fallback. All actual domain logic lives in app/turns/*.py and
app/routing/dispatcher.py -- this module only wires the request lifecycle
(save user turn -> route -> save assistant turn)."""

from fastapi import APIRouter

from ..memory.conversation_store import save_turn
from ..models.chat import ChatRequest
from ..core.patterns import DEFAULT_SESSION_ID
from ..core.text_utils import _strip_manos_command_frame
from ..core.turn_helpers import _save_chat_result
from ..routing.dispatcher import _policy_route_turn, _quality_gate_result
from ..turns.vscode_turns import _vscode_agent_turn

router = APIRouter()


@router.post("/api/chat")
def chat(payload: ChatRequest):
    session_id = payload.sessionId or DEFAULT_SESSION_ID
    framed_message = _strip_manos_command_frame(payload.message)
    if framed_message != payload.message:
        payload = payload.model_copy(update={"message": framed_message})
    save_turn(session_id, "user", payload.message)

    policy_result, route_trace = _policy_route_turn(payload, session_id)
    if policy_result:
        policy_result, route_trace = _quality_gate_result(payload, session_id, policy_result, route_trace)
        return _save_chat_result(session_id, policy_result, route_trace)

    result = _vscode_agent_turn(payload.message, session_id, payload.tone)
    result, route_trace = _quality_gate_result(payload, session_id, result, route_trace)
    return _save_chat_result(session_id, result, route_trace)
