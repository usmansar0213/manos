"""Skill registry status endpoint."""

from fastapi import APIRouter

from ..skills.registry import skill_registry

router = APIRouter()


@router.get("/api/skills")
def skills_status():
    return {"skills": skill_registry.statuses()}
