"""Persistensi Long-Term Memory (BRD 6.12) dan Audit Log (BRD 11.13/14.4).

Sebelumnya kedua state ini hanya hidup di React state frontend dan hilang
setiap refresh browser. Endpoint di sini menyimpannya ke SQLite (tabel
memory_entries/audit_log_entries di conversation_store.py) per sessionId,
supaya tetap ada setelah refresh dan bisa diakses dari channel lain
(desktop/mobile) yang memakai sessionId yang sama -- lihat CATATAN_PROYEK.md.
"""

from fastapi import APIRouter

from ..core.patterns import DEFAULT_SESSION_ID
from ..memory.conversation_store import (
    list_audit_entries,
    list_memory_entries,
    save_audit_entry,
    save_memory_entry,
)
from ..models.chat import AuditEntryCreate, MemoryEntryCreate

router = APIRouter()


@router.get("/api/memory")
def get_memory(sessionId: str = DEFAULT_SESSION_ID):
    return {"memory": list_memory_entries(sessionId)}


@router.post("/api/memory")
def post_memory(payload: MemoryEntryCreate):
    entry = save_memory_entry(payload.sessionId or DEFAULT_SESSION_ID, payload.label, payload.value)
    return entry


@router.get("/api/audit")
def get_audit(sessionId: str = DEFAULT_SESSION_ID):
    return {"auditLog": list_audit_entries(sessionId)}


@router.post("/api/audit")
def post_audit(payload: AuditEntryCreate):
    entry = save_audit_entry(payload.sessionId or DEFAULT_SESSION_ID, payload.status, payload.detail)
    return entry
