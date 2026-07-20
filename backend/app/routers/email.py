"""Raw Gmail read endpoints (status/inbox/unreplied) -- distinct from the
NLU-driven email turns in app/turns/email_turns.py used by /api/chat."""

from fastapi import APIRouter

from ..gmail_client import GmailIntegrationError, get_profile, list_inbox, list_unreplied

router = APIRouter()


@router.get("/api/email/status")
def email_status():
    from ..gmail_client import gmail_settings_status

    status = gmail_settings_status()
    try:
        profile = get_profile()
        return {"connected": True, "profile": profile, **status}
    except GmailIntegrationError as exc:
        return {"connected": False, "error": str(exc), **status}


@router.get("/api/email/inbox")
def email_inbox(query: str = "in:inbox", max_results: int = 10):
    try:
        return {"source": "gmail", "emails": list_inbox(query=query, max_results=max_results)}
    except GmailIntegrationError as exc:
        return {"source": "fallback", "error": str(exc), "emails": []}


@router.get("/api/email/unreplied")
def email_unreplied(max_results: int = 10):
    try:
        return {"source": "gmail", "emails": list_unreplied(max_results=max_results)}
    except GmailIntegrationError as exc:
        return {"source": "fallback", "error": str(exc), "emails": []}
