"""Small deterministic routers for memory and voice-control intents that
don't yet have full execution wired up."""

import re

from ..core.turn_helpers import _deterministic_turn


def _memory_turn(message: str) -> dict:
    if re.search(r"\bhapus\b", message or "", re.IGNORECASE):
        text = "Memory deletion request detected, but deletion must go through approval and the dedicated memory UI/endpoint. I have not executed deletion."
    elif re.search(r"\b(?:ingat\s+bahwa|simpan)\b", message or "", re.IGNORECASE):
        text = "Memory save request detected. Permanent memory still uses proposal/approval in the UI, so I have not auto-saved from this router."
    else:
        text = "Memory view request detected, but the user memory list endpoint is not available in this backend yet."
    return _deterministic_turn(text, capability="Memory", department="memory", agent="Memory Router", ai_source="memory-router")

def _voice_control_turn(message: str) -> dict:
    return _deterministic_turn(
        "Voice control request detected deterministically. Right now speaker and mic are controlled in the frontend via voice/microphone buttons; text commands are not auto-executed yet to avoid changing browser state without UI confirmation.",
        capability="Automation",
        department="platform",
        agent="Voice Control Router",
        ai_source="voice-router",
    )
