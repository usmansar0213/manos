"""Generic turn-result builders used by nearly every domain in app/turns/*.py.

_deterministic_turn has no dependencies (pure dict builder). _save_chat_result
persists a turn to the conversation store. Both are used so widely across
domains (email, web info, system, media, ...) that they live here instead of
in any single domain module, to avoid those domains importing each other.
"""

from ..memory.conversation_store import get_working_context, save_turn


DATA_SOURCE_LABELS = {
    "espn": "ESPN",
    "espn-club-schedule": "ESPN",
    "wttr.in": "wttr.in",
    "aladhan": "Aladhan API",
    "frankfurter": "Frankfurter API",
    "yahoo-finance": "Yahoo Finance",
    "google-news-rss": "Google News RSS",
    "gmail": "Gmail API",
    "calendar": "Google Calendar",
    "calendar-vscode": "Google Calendar; extracted by VS Code Agent",
    "local-search": "local workspace files/folders",
    "attachment": "user attachment",
    "whatsapp": "WhatsApp integration",
    "marketplace-router": "Tokopedia",
}


def _source_label_for_result(result: dict) -> str | None:
    ai_source = result.get("aiSource")
    if ai_source in DATA_SOURCE_LABELS:
        return DATA_SOURCE_LABELS[ai_source]
    if isinstance(ai_source, str) and ai_source.startswith("espn-"):
        return "ESPN"
    return None


def _append_data_source(result: dict) -> dict:
    result_text = result.get("resultText") or ""
    if not result_text or "Sumber data:" in result_text or "Data source:" in result_text:
        return result
    source_label = _source_label_for_result(result)
    if not source_label:
        return result
    result["resultText"] = f"{result_text.rstrip()}\n\nData source: {source_label}."
    return result


def _save_chat_result(session_id: str, result: dict, route_trace: list[dict] | None = None) -> dict:
    result = _append_data_source(result)
    if route_trace is not None:
        result["routeTrace"] = route_trace
    save_turn(
        session_id,
        "assistant",
        result.get("resultText", ""),
        ai_source=result.get("aiSource"),
        action_type=result.get("actionType"),
        metadata={"workingContext": get_working_context(session_id), "routeTrace": route_trace or []},
    )
    return result

def _deterministic_turn(
    result_text: str,
    *,
    capability: str = "General",
    department: str | None = None,
    agent: str = "Deterministic Router",
    ai_source: str = "deterministic",
    objectives: list[str] | None = None,
    tasks: list[str] | None = None,
    action_type: str | None = None,
) -> dict:
    return {
        "capability": capability,
        "department": department,
        "agent": agent,
        "objectives": objectives or ["Menjawab query operasional secara deterministik"],
        "tasks": tasks or ["Pilih handler lokal/tool yang sesuai", "Kembalikan hasil tanpa model reasoning"],
        "actionType": action_type,
        "resultText": result_text,
        "memoryProposal": None,
        "aiSource": ai_source,
    }
