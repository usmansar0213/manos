"""Client for the local ManOs VS Code Bridge extension."""

import json
import time
import urllib.error
import urllib.parse
import urllib.request

from .config import settings


class VSCodeBridgeError(Exception):
    pass


def _request(path: str, method: str = "GET") -> dict:
    base_url = settings.vscode_bridge_url.rstrip("/")
    request = urllib.request.Request(f"{base_url}{path}", method=method)
    if settings.vscode_bridge_token:
        request.add_header("Authorization", f"Bearer {settings.vscode_bridge_token}")

    try:
        with urllib.request.urlopen(request, timeout=4) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        raise VSCodeBridgeError(f"VS Code bridge merespons {exc.code}: {body}") from exc
    except urllib.error.URLError as exc:
        raise VSCodeBridgeError(f"VS Code bridge belum terhubung di {base_url}: {exc.reason}") from exc


def _post_json(path: str, payload: dict, timeout: int = 120) -> dict:
    base_url = settings.vscode_bridge_url.rstrip("/")
    body = json.dumps(payload).encode("utf-8")
    request = urllib.request.Request(f"{base_url}{path}", data=body, method="POST")
    request.add_header("Content-Type", "application/json")
    if settings.vscode_bridge_token:
        request.add_header("Authorization", f"Bearer {settings.vscode_bridge_token}")

    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        raise VSCodeBridgeError(f"VS Code bridge merespons {exc.code}: {body}") from exc
    except urllib.error.URLError as exc:
        raise VSCodeBridgeError(f"VS Code bridge belum terhubung di {base_url}: {exc.reason}") from exc
    except TimeoutError as exc:
        raise VSCodeBridgeError(f"VS Code bridge timeout saat memproses request di {base_url}") from exc


def _is_transient_agent_chat_error(message: str) -> bool:
    text = (message or "").lower()
    hints = (
        "timeout",
        "timed_out",
        "net::err_timed_out",
        "temporarily unavailable",
        "connection reset",
        "connection aborted",
        "remote end closed",
        "econnreset",
        "502",
        "503",
        "504",
    )
    return any(hint in text for hint in hints)


def bridge_status() -> dict:
    return _request("/status")


def is_extension_bridge(status: dict) -> bool:
    return (
        status.get("ok") is True
        and status.get("bridge") == "manos-vscode-bridge"
        and str(status.get("mode") or "").lower() != "standalone"
    )


def bridge_workspace() -> dict:
    return _request("/workspace")


def bridge_diagnostics() -> dict:
    return _request("/diagnostics")


def open_file(file_path: str) -> dict:
    query = urllib.parse.urlencode({"file": file_path})
    return _request(f"/open-file?{query}", method="POST")


def write_file(file_path: str, content: str, open_in_editor: bool = True) -> dict:
    return _post_json("/write-file", {"file": file_path, "content": content, "open": open_in_editor})


def open_folder(folder_path: str, mode: str = "add-to-workspace") -> dict:
    return _post_json("/open-folder", {"folder": folder_path, "mode": mode})


def agent_chat(message: str) -> dict:
    max_attempts = 3
    backoffs = (0.35, 0.8)
    last_error = None

    for attempt in range(1, max_attempts + 1):
        try:
            return _post_json("/agent-chat", {"message": message}, timeout=90)
        except VSCodeBridgeError as exc:
            last_error = exc
            if attempt >= max_attempts or not _is_transient_agent_chat_error(str(exc)):
                raise
            time.sleep(backoffs[attempt - 1])

    raise VSCodeBridgeError(f"VS Code bridge agent-chat gagal setelah {max_attempts} percobaan: {last_error}")
