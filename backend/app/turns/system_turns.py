"""Local diagnostics: port checks, ManOs component status summary, and
endpoint latency measurement."""

import socket
import time
import re
from urllib.parse import urlparse
from urllib.request import Request as UrlRequest, urlopen

from ..config import settings
from ..gmail_client import GmailIntegrationError, get_profile
from ..openai_client import openai_configured
from ..vscode_bridge_client import VSCodeBridgeError, bridge_status, is_extension_bridge
from ..whatsapp_client import whatsapp_settings_status
from ..core.patterns import (
    ATTACHMENT_FOLLOWUP_RE,
    ATTACHMENT_STUDY_RE,
    EMAIL_LATEST_DIRECT_RE,
    EMAIL_SEARCH_DIRECT_RE,
    EMAIL_STATUS_DIRECT_RE,
    EMAIL_UNREPLIED_DIRECT_RE,
    FOOTBALL_WORLD_CUP_SCHEDULE_RE,
    LATENCY_DIAGNOSTIC_RE,
    LOCAL_INSPECT_FOLDER_RE,
    LOCAL_SEARCH_RE,
    MANOS_STATUS_RE,
    PRESENTATION_CREATION_RE,
    VSCODE_CREATION_RE,
    WEB_FX_RE,
    WEB_NEWS_RE,
    WEB_STOCK_RE,
    WEB_WEATHER_RE,
    WHITESPACE_RE,
    is_small_talk_message,
)
from ..core.turn_helpers import _deterministic_turn


def _port_listening(host: str, port: int, timeout: float = 0.4) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def _url_host_port(url: str, default_port: int) -> tuple[str, int]:
    parsed = urlparse(url)
    return parsed.hostname or "127.0.0.1", parsed.port or default_port


def _bridge_status_text() -> str:
    try:
        status = bridge_status()
    except VSCodeBridgeError as exc:
        return f"down ({exc})"
    if is_extension_bridge(status):
        if status.get("agentConnected") is False:
            error = (status.get("languageModel") or {}).get("error") or "VS Code Language Model/Copilot is not available yet"
            return f"extension host is active, but the agent is not ready yet ({error})"
        model = status.get("model") or {}
        model_text = f", model {model.get('name') or model.get('id')}" if model else ""
        return f"active via VS Code extension host{model_text}"
    if status.get("mode") == "standalone":
        return "standalone fallback is active; VS Code Agent/Copilot is not connected yet"
    return f"bridge responds, but mode is not recognized ({status.get('bridge') or 'unknown'})"


def _manos_status_turn() -> dict:
    backend_host, backend_port = _url_host_port(settings.backend_url, 8001)
    frontend_host, frontend_port = _url_host_port(settings.frontend_url, 5173)
    backend_ok = _port_listening(backend_host, backend_port)
    frontend_ok = _port_listening(frontend_host, frontend_port)
    bridge_text = _bridge_status_text()
    try:
        profile = get_profile()
        gmail_text = f"active ({profile.get('emailAddress')})"
    except GmailIntegrationError as exc:
        gmail_text = f"not active yet ({exc})"
    whatsapp_status = whatsapp_settings_status()
    whatsapp_text = "active" if whatsapp_status.get("configured") else "not configured yet"
    if openai_configured():
        ai_text = f"active (GPT: {settings.openai_model})"
    elif settings.is_configured:
        ai_text = f"active (Gemini: {settings.gemini_model})"
    else:
        ai_text = "not configured yet"
    voice_text = "active" if openai_configured() else "local TTS fallback active, STT API not configured yet"

    result_text = (
        "Current ManOs status:\n"
        f"1. Backend FastAPI: {'active' if backend_ok else 'down'} - {settings.backend_url}\n"
        f"2. Frontend Vite: {'active' if frontend_ok else 'down'} - {settings.frontend_url}\n"
        f"3. VS Code Bridge: {bridge_text} - {settings.vscode_bridge_url}\n"
        f"4. AI: {ai_text}\n"
        f"5. Voice API: {voice_text}\n"
        f"6. Gmail: {gmail_text}\n"
        f"7. WhatsApp: {whatsapp_text}"
    )
    return _deterministic_turn(
        result_text,
        capability="Automation",
        department="platform",
        agent="System Status Tool",
        ai_source="system-status",
        objectives=["Memeriksa koneksi utama ManOs"],
        tasks=["Cek port backend/frontend/bridge", "Cek konfigurasi AI, API Voice, Gmail, WhatsApp"],
    )

def _measure_url_latency(url: str, timeout: float = 4.0) -> tuple[bool, int | None, str | None]:
    start = time.perf_counter()
    try:
        request = UrlRequest(url, headers={"User-Agent": "ManOs/0.1 latency check"})
        with urlopen(request, timeout=timeout) as response:
            response.read(512)
            elapsed_ms = int((time.perf_counter() - start) * 1000)
            return True, elapsed_ms, str(getattr(response, "status", "ok"))
    except Exception as exc:  # noqa: BLE001 - diagnostic text
        elapsed_ms = int((time.perf_counter() - start) * 1000)
        return False, elapsed_ms, str(exc)

def _latency_diagnostic_turn() -> dict:
    checks = [
        ("Backend /api/health", f"{settings.backend_url}/api/health"),
        ("Frontend", f"{settings.frontend_url}/"),
        ("VS Code Bridge", f"{settings.vscode_bridge_url}/status"),
    ]
    lines = []
    for label, url in checks:
        ok, elapsed_ms, detail = _measure_url_latency(url)
        status = "ok" if ok else "failed"
        lines.append(f"- {label}: {status}, {elapsed_ms} ms ({detail})")
    lines.append("- Simple greetings use manos-fastpath, so Gemini/VS Code is not called.")
    return _deterministic_turn(
        "Quick latency diagnostics:\n" + "\n".join(lines),
        capability="Automation",
        department="platform",
        agent="Latency Diagnostic Tool",
        ai_source="latency-diagnostic",
        objectives=["Mengukur endpoint lokal utama"],
        tasks=["Ping backend", "Ping frontend", "Ping VS Code Bridge"],
    )

def _route_introspection_turn(message: str) -> dict:
    sample = re.sub(r"\b(?:query\s+ini|jalur|route|routing|trace|tampilkan|masuk|apa|mana|kenapa|pakai)\b", " ", message or "", flags=re.IGNORECASE)
    sample = WHITESPACE_RE.sub(" ", sample).strip(" :'\"")
    target = sample if len(sample) >= 3 else message
    if is_small_talk_message(target or ""):
        route = "fastpath -> manos-fastpath"
    elif EMAIL_STATUS_DIRECT_RE.search(target or "") or EMAIL_UNREPLIED_DIRECT_RE.search(target or "") or EMAIL_LATEST_DIRECT_RE.search(target or "") or EMAIL_SEARCH_DIRECT_RE.search(target or ""):
        route = "backend_app -> gmail"
    elif ATTACHMENT_STUDY_RE.search(target or "") or ATTACHMENT_FOLLOWUP_RE.search(target or ""):
        route = "backend_app -> attachment"
    elif MANOS_STATUS_RE.search(target or "") or LATENCY_DIAGNOSTIC_RE.search(target or ""):
        route = "backend_app -> system diagnostic"
    elif VSCODE_CREATION_RE.search(target or "") or PRESENTATION_CREATION_RE.search(target or "") or LOCAL_SEARCH_RE.search(target or "") or LOCAL_INSPECT_FOLDER_RE.search(target or ""):
        route = "vscode/local -> file or generation tool"
    elif FOOTBALL_WORLD_CUP_SCHEDULE_RE.search(target or "") or WEB_WEATHER_RE.search(target or "") or WEB_FX_RE.search(target or "") or WEB_STOCK_RE.search(target or "") or WEB_NEWS_RE.search(target or ""):
        route = "web -> realtime lookup"
    else:
        route = "fallback -> VS Code Agent, lalu Gemini jika bridge mati"
    return _deterministic_turn(
        f"Estimated deterministic route for this query: {route}.",
        capability="Automation",
        department="platform",
        agent="Route Trace Tool",
        ai_source="route-introspection",
    )
