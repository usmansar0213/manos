"""Pydantic request/response models for the FastAPI routers."""

import re
from pydantic import BaseModel, field_validator


class ChatContext(BaseModel):
    emails: list = []
    documents: list = []
    calendar: list = []

class ChatRequest(BaseModel):
    message: str
    tone: str = "formal"
    sessionId: str = "default"
    context: ChatContext = ChatContext()

    @field_validator("message")
    @classmethod
    def sanitize_message(cls, v: str) -> str:
        """Sanitize input: remove control chars, null bytes, normalize whitespace."""
        if not v:
            return ""
        # Remove null bytes dan control characters (0x00-0x08, 0x0B-0x0C, 0x0E-0x1F)
        v = re.sub(r"[\x00-\x08\x0B\x0C\x0E-\x1F\x7F]", " ", v)
        # Normalize whitespace (multiple spaces -> single space, trim)
        v = re.sub(r"\s+", " ", v).strip()
        return v[:10000]  # Limit to 10K chars

    @field_validator("tone")
    @classmethod
    def validate_tone(cls, v: str) -> str:
        """Ensure tone is one of allowed values."""
        return v if v in ("formal", "santai") else "formal"

    @field_validator("sessionId")
    @classmethod
    def sanitize_session_id(cls, v: str) -> str:
        """Sanitize session ID: alphanumeric + hyphen only."""
        return re.sub(r"[^a-zA-Z0-9_-]", "", v) or "default"

class VSCodeAgentRequest(BaseModel):
    message: str

class TTSRequest(BaseModel):
    text: str
    lang: str = "id-ID"

class STTResponse(BaseModel):
    text: str

class ApprovalExecuteRequest(BaseModel):
    actionType: str
    payload: dict = {}

class MemoryEntryCreate(BaseModel):
    sessionId: str = "default"
    label: str | None = None
    value: str

class AuditEntryCreate(BaseModel):
    sessionId: str = "default"
    status: str
    detail: str
