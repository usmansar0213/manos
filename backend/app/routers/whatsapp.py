"""WhatsApp Cloud API status/messages endpoints and webhook verify/receive."""

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import PlainTextResponse

from ..config import settings
from ..whatsapp_client import refresh_local_inbox, list_messages, store_webhook_payload, whatsapp_settings_status, check_api_connection

router = APIRouter()


@router.get("/api/whatsapp/status")
def whatsapp_status():
    return whatsapp_settings_status()


@router.get("/api/whatsapp/check")
def whatsapp_check():
    """Verifikasi token WhatsApp dengan memanggil Meta Graph API."""
    return check_api_connection()


@router.get("/api/whatsapp/messages")
def whatsapp_messages(limit: int = 10):
    return {"source": "whatsapp", "messages": list_messages(limit=limit)}


@router.post("/api/whatsapp/refresh")
def whatsapp_refresh():
    return refresh_local_inbox()


@router.get("/api/whatsapp/webhook", response_class=PlainTextResponse)
def whatsapp_webhook_verify(
    mode: str | None = Query(default=None, alias="hub.mode"),
    verify_token: str | None = Query(default=None, alias="hub.verify_token"),
    challenge: str | None = Query(default=None, alias="hub.challenge"),
):
    if mode == "subscribe" and verify_token == settings.whatsapp_verify_token and challenge:
        return challenge
    raise HTTPException(status_code=403, detail="WhatsApp webhook verification failed")


@router.post("/api/whatsapp/webhook")
async def whatsapp_webhook_receive(request: Request):
    payload = await request.json()
    messages = store_webhook_payload(payload)
    return {"status": "ok", "stored": len(messages)}
