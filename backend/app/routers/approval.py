"""Executes a previously-proposed skill action (send_email, create_calendar_event,
open_media, ...) once the user has approved it in the UI."""

from fastapi import APIRouter, HTTPException

from ..skills.base import SkillExecutionError
from ..skills.registry import skill_registry
from ..models.chat import ApprovalExecuteRequest

router = APIRouter()


@router.post("/api/approval/execute")
def execute_approved_action(payload: ApprovalExecuteRequest):
    try:
        return skill_registry.execute_approved(payload.actionType, payload.payload)
    except SkillExecutionError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
