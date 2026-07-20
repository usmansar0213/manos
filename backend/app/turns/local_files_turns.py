"""Local filesystem exploration: search, folder inspection, content
reading/summarising, project-type identification, and VS Code handoff for
folders found on the user's machine.
"""

import html
import os
import re
import time
from pathlib import Path

from ..vscode_bridge_client import VSCodeBridgeError, open_folder
from ..memory.conversation_store import get_working_context, recent_turns
from ..core.patterns import MAX_LOCAL_TEXT_CHARS, WHITESPACE_RE
from ..core.text_utils import _repair_mojibake, _strip_html_to_text


def _normalize_search_text(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", (value or "").lower())

def _local_search_query(message: str) -> str:
    quoted = re.search(r"[\"']([^\"']+)[\"']", message or "")
    if quoted:
        return quoted.group(1).strip()

    text = re.sub(r"\b(?:cari|carikan|temukan|find|search|aplikasi|folder|file|di|laptop|komputer|pc|windows|saya|tolong|dong)\b", " ", message or "", flags=re.IGNORECASE)
    return WHITESPACE_RE.sub(" ", text).strip()

def _local_folder_query(message: str) -> str:
    text = re.sub(r"\b(?:kamu|manos|lihat|cek|periksa|buka|inspect|isi|folder|di|laptop|komputer|pc|saya|tolong|dong)\b", " ", message or "", flags=re.IGNORECASE)
    return WHITESPACE_RE.sub(" ", text).strip()

def _path_matches_query(path: Path, normalized_query: str) -> bool:
    normalized_name = _normalize_search_text(path.name)
    return bool(normalized_query and normalized_query in normalized_name)

def _scan_tree_for_paths(root: Path, normalized_query: str, deadline: float, limit: int) -> list[Path]:
    matches = []
    stack = [root]
    ignored = {"node_modules", ".git", "Windows", "$Recycle.Bin", "System Volume Information"}

    while stack and len(matches) < limit and time.monotonic() < deadline:
        current = stack.pop()
        try:
            with os.scandir(current) as entries:
                for entry in entries:
                    if len(matches) >= limit or time.monotonic() >= deadline:
                        break
                    try:
                        entry_path = Path(entry.path)
                        if _path_matches_query(entry_path, normalized_query):
                            matches.append(entry_path)
                        if entry.is_dir(follow_symlinks=False) and entry.name not in ignored:
                            stack.append(entry_path)
                    except OSError:
                        continue
        except OSError:
            continue

    return matches

def _find_local_paths(query: str, limit: int = 12, seconds: int = 8) -> list[Path]:
    normalized_query = _normalize_search_text(query)
    if not normalized_query:
        return []

    roots = [
        Path("C:/"),
        Path.home() / "Desktop",
        Path.home() / "Downloads",
        Path(os.environ.get("APPDATA", "")),
        Path(os.environ.get("LOCALAPPDATA", "")),
        Path("C:/Program Files"),
        Path("C:/Program Files (x86)"),
    ]
    matches = []

    for root in roots:
        if root.exists():
            try:
                for child in root.iterdir():
                    if _path_matches_query(child, normalized_query):
                        matches.append(child)
            except OSError:
                continue

    deadline = time.monotonic() + seconds
    for root in roots[1:]:
        if len(matches) >= limit or time.monotonic() >= deadline or not root.exists():
            continue
        matches.extend(_scan_tree_for_paths(root, normalized_query, deadline, limit - len(matches)))

    seen = set()
    unique_matches = []
    for match in matches:
        key = str(match).lower()
        if key in seen:
            continue
        seen.add(key)
        unique_matches.append(match)
    return unique_matches

def _handoff_folder_to_vscode(folder: Path) -> tuple[str, dict]:
    try:
        payload = open_folder(str(folder))
        if payload.get("ok"):
            return (
                f"\n\nI also added this folder to the VS Code workspace so it can be analyzed by VS Code AI: {folder}",
                {"lastVscodeFolder": str(folder), "vscodeHandoff": "ready"},
            )
        return (
            f"\n\nI found the folder, but VS Code could not take over yet: {payload.get('error') or 'invalid bridge response'}.",
            {"lastVscodeFolder": str(folder), "vscodeHandoff": "failed"},
        )
    except VSCodeBridgeError as exc:
        return (
            f"\n\nI found the folder, but handoff to VS Code has not succeeded yet: {exc}",
            {"lastVscodeFolder": str(folder), "vscodeHandoff": "failed", "vscodeHandoffError": str(exc)},
        )

def _local_file_search_turn(message: str) -> dict:
    query = _local_search_query(message)
    if not _normalize_search_text(query):
        result_text = "I could not detect the app/file name to search. Please mention it, for example: search for the Mama Storia app on my laptop."
    else:
        unique_matches = _find_local_paths(query)

        if unique_matches:
            items = []
            for index, match in enumerate(unique_matches[:8], start=1):
                kind = "folder" if match.is_dir() else "file"
                items.append(f"{index}. {match} ({kind})")
            result_text = f"I found {len(unique_matches)} results for \"{query}\":\n" + "\n".join(items)
            handoff_folder = next((match for match in unique_matches if match.is_dir()), None)
            handoff_text, handoff_patch = _handoff_folder_to_vscode(handoff_folder) if handoff_folder else ("", {})
            result_text += handoff_text
            context_patch = {
                "lastLocalSearchQuery": query,
                "lastLocalSearchResults": [str(match) for match in unique_matches[:12]],
                "lastLocalFolder": str(handoff_folder or unique_matches[0]),
                "lastSkill": "local-search",
                **handoff_patch,
            }
        else:
            result_text = f"I could not find results for \"{query}\" in common locations on this laptop. If you know a specific drive/folder, share the path and I will check directly."
            context_patch = {"lastLocalSearchQuery": query, "lastLocalSearchResults": [], "lastSkill": "local-search"}

    return {
        "capability": "Automation",
        "department": "platform",
        "agent": "Local Search Tool",
        "objectives": ["Mencari file/folder lokal di laptop"],
        "tasks": ["Cek root drive", "Cek folder user dan aplikasi umum", "Laporkan path yang cocok"],
        "actionType": None,
        "resultText": result_text,
        "memoryProposal": None,
        "aiSource": "local-search",
        "contextPatch": context_patch if _normalize_search_text(query) else {"lastSkill": "local-search"},
    }

def _inspect_local_folder_turn(message: str) -> dict:
    query = _local_folder_query(message)
    matches = [match for match in _find_local_paths(query, limit=8, seconds=8) if match.is_dir()]

    if not query:
        result_text = "Which folder should I inspect? Example: inspect the Mama Storia folder."
    elif not matches:
        result_text = f"I could not find a matching folder for \"{query}\" in common locations on this laptop."
    else:
        folder = matches[0]
        try:
            children = sorted(folder.iterdir(), key=lambda item: (not item.is_dir(), item.name.lower()))[:20]
            lines = []
            for child in children:
                kind = "folder" if child.is_dir() else "file"
                size = "" if child.is_dir() else f" - {child.stat().st_size:,} bytes"
                lines.append(f"- {child.name} ({kind}{size})")
            extra = "" if len(children) < 20 else "\n- ..."
            result_text = f"I inspected this folder: {folder}\n\nTop contents:\n" + "\n".join(lines) + extra
            handoff_text, handoff_patch = _handoff_folder_to_vscode(folder)
            result_text += handoff_text
            context_patch = {
                "lastInspectedFolder": str(folder),
                "lastLocalFolder": str(folder),
                "lastLocalFolderChildren": [child.name for child in children],
                "lastSkill": "local-search",
                **handoff_patch,
            }
        except OSError as exc:
            result_text = f"I found folder {folder}, but I could not read its contents yet: {exc}"
            context_patch = {"lastInspectedFolder": str(folder), "lastLocalFolder": str(folder), "lastSkill": "local-search"}
    if not query or not matches:
        context_patch = {"lastSkill": "local-search"}

    return {
        "capability": "Automation",
        "department": "platform",
        "agent": "Local File Tool",
        "objectives": ["Melihat isi folder lokal"],
        "tasks": ["Cari folder yang cocok", "Baca isi folder teratas", "Laporkan hasil"],
        "actionType": None,
        "resultText": result_text,
        "memoryProposal": None,
        "aiSource": "local-search",
        "contextPatch": context_patch,
    }

def _visible_html_source(value: str) -> str:
    text = re.sub(r"<script\b[^>]*>.*?</script>", " ", value or "", flags=re.IGNORECASE | re.DOTALL)
    return re.sub(r"<style\b[^>]*>.*?</style>", " ", text, flags=re.IGNORECASE | re.DOTALL)

def _read_local_text_file(path: Path, limit: int = MAX_LOCAL_TEXT_CHARS) -> str:
    for encoding in ("utf-8", "utf-8-sig", "latin-1"):
        try:
            return path.read_text(encoding=encoding, errors="replace")[:limit]
        except UnicodeError:
            continue
    return path.read_text(encoding="utf-8", errors="replace")[:limit]

def _menu_pack_folder(folder: Path) -> Path:
    direct_child = folder / "tjsl_user_menu_html_pack"
    if direct_child.exists() and direct_child.is_dir():
        return direct_child
    return folder

def _extract_html_title(path: Path, content: str) -> str:
    for pattern in (r"<title[^>]*>(.*?)</title>", r"<h1[^>]*>(.*?)</h1>", r"<h2[^>]*>(.*?)</h2>"):
        match = re.search(pattern, content, flags=re.IGNORECASE | re.DOTALL)
        if match:
            return _strip_html_to_text(match.group(1), limit=120)
    return path.stem.replace("-", " ").title()

def _extract_page_function(path: Path) -> str:
    try:
        content = _visible_html_source(_read_local_text_file(path))
    except OSError:
        return "cannot be read yet"

    labels = [_strip_html_to_text(item, limit=80) for item in re.findall(r"<label[^>]*>(.*?)</label>", content, flags=re.IGNORECASE | re.DOTALL)]
    buttons = [_strip_html_to_text(item, limit=80) for item in re.findall(r"<button[^>]*>(.*?)</button>", content, flags=re.IGNORECASE | re.DOTALL)]
    headings = [_strip_html_to_text(item, limit=80) for item in re.findall(r"<h[1-3][^>]*>(.*?)</h[1-3]>", content, flags=re.IGNORECASE | re.DOTALL)]

    details = [item for item in dict.fromkeys(headings + labels + buttons) if item]
    if details:
        return "; ".join(details[:5])
    return _strip_html_to_text(content, limit=220) or "HTML page without clear primary text"

def _extract_sidebar_menus(folder: Path) -> list[dict]:
    sidebar = folder / "sidebar.html"
    if not sidebar.exists():
        return []
    try:
        content = _read_local_text_file(sidebar)
    except OSError:
        return []

    menus = []
    for detail_match in re.finditer(r"<details[^>]*>\s*<summary>(.*?)</summary>(.*?)</details>", content, flags=re.IGNORECASE | re.DOTALL):
        group = _strip_html_to_text(detail_match.group(1), limit=80) or "Menu"
        body = detail_match.group(2)
        for href, label in re.findall(r"<a\s+[^>]*href=[\"']([^\"']+)[\"'][^>]*>(.*?)</a>", body, flags=re.IGNORECASE | re.DOTALL):
            menus.append({"group": group, "href": html.unescape(href).strip(), "label": _strip_html_to_text(label, limit=100)})

    if not menus:
        for href, label in re.findall(r"<a\s+[^>]*href=[\"']([^\"']+)[\"'][^>]*>(.*?)</a>", content, flags=re.IGNORECASE | re.DOTALL):
            menus.append({"group": "Menu", "href": html.unescape(href).strip(), "label": _strip_html_to_text(label, limit=100)})
    return menus

def _summarize_menu_pack(folder: Path) -> tuple[str, dict]:
    pack_folder = _menu_pack_folder(folder)
    menus = _extract_sidebar_menus(pack_folder)
    html_files = {path.name.lower(): path for path in sorted(pack_folder.glob("*.html"))}

    if menus:
        grouped: dict[str, list[str]] = {}
        for menu in menus:
            target = html_files.get(Path(menu["href"]).name.lower())
            function_text = _extract_page_function(target) if target else "page file not found"
            grouped.setdefault(menu["group"], []).append(f"- {menu['label']}: {function_text}")

        sections = []
        for group, items in grouped.items():
            sections.append(f"{group}:\n" + "\n".join(items[:12]))
        result_text = f"I read the menu files in {pack_folder}. Detected menu functions:\n\n" + "\n\n".join(sections)
    else:
        summaries = []
        for path in list(html_files.values())[:30]:
            try:
                content = _read_local_text_file(path)
                title = _extract_html_title(path, content)
            except OSError:
                title = path.stem.replace("-", " ").title()
            summaries.append(f"- {title}: {_extract_page_function(path)}")
        result_text = f"I read {len(summaries)} HTML files in {pack_folder}. Page function summary:\n" + "\n".join(summaries)

    context_patch = {
        "lastInspectedFolder": str(pack_folder),
        "lastLocalFolder": str(pack_folder),
        "lastLocalReadFiles": [str(path) for path in list(html_files.values())[:30]],
        "lastSkill": "local-content-read",
    }
    return result_text, context_patch

def _read_local_content_turn(message: str, session_id: str) -> dict:
    folder_value = _local_folder_from_message_or_context(message, session_id)
    if not folder_value:
        result_text = "I do not have local folder/file context to read yet. Ask me to inspect a folder first, for example: inspect folder C:\\CSR apps."
        context_patch = {"lastSkill": "local-content-read"}
    else:
        folder = Path(folder_value)
        if not folder.exists() or not folder.is_dir():
            result_text = f"The last remembered folder cannot be read: {folder}"
            context_patch = {"lastSkill": "local-content-read"}
        else:
            try:
                result_text, context_patch = _summarize_menu_pack(folder)
            except OSError as exc:
                result_text = f"I found folder {folder}, but I could not read its file contents yet: {exc}"
                context_patch = {"lastInspectedFolder": str(folder), "lastLocalFolder": str(folder), "lastSkill": "local-content-read"}

    return {
        "capability": "Automation",
        "department": "platform",
        "agent": "Local File Tool",
        "objectives": ["Membaca isi file lokal", "Merangkum fungsi menu aplikasi"],
        "tasks": ["Ambil folder lokal terakhir", "Baca sidebar dan file HTML", "Rangkum menu dan fungsi"],
        "actionType": None,
        "resultText": result_text,
        "memoryProposal": None,
        "aiSource": "local-search",
        "contextPatch": context_patch,
    }

def _identify_project_folder(folder: Path) -> str:
    names = {child.name.lower(): child for child in folder.iterdir()} if folder.exists() else {}
    signals = []
    kind = "folder/project lokal"

    if "package.json" in names:
        kind = "aplikasi Node.js/JavaScript"
        signals.append("package.json")
    if "requirements.txt" in names or "pyproject.toml" in names or any(child.suffix == ".py" for child in folder.iterdir() if child.is_file()):
        kind = "project Python"
        signals.append("file Python/requirements")
    if "pubspec.yaml" in names:
        kind = "aplikasi Flutter/Dart"
        signals.append("pubspec.yaml")
    if "manage.py" in names:
        kind = "aplikasi Django"
        signals.append("manage.py")
    if ".venv" in names:
        signals.append("virtual environment Python .venv")
    if ".git" in names:
        signals.append("repository Git")

    children = sorted(folder.iterdir(), key=lambda item: (not item.is_dir(), item.name.lower()))[:10]
    lines = [f"- {child.name} ({'folder' if child.is_dir() else 'file'})" for child in children]
    signal_text = ", ".join(dict.fromkeys(signals)) if signals else "belum ada marker framework yang jelas"
    return f"Folder {folder} looks like {kind}. Detected signals: {signal_text}.\n\nTop contents:\n" + "\n".join(lines)

def _clean_local_path_candidate(value: str) -> Path:
    cleaned = re.sub(r"[`'\".,;:]+$", "", (value or "").strip().strip('`"\''))
    return Path(cleaned.rstrip())

def _last_folder_from_history(session_id: str) -> str | None:
    for turn in reversed(recent_turns(session_id, limit=12)):
        content = turn.get("content") or ""
        for match in re.finditer(r"[A-Za-z]:\\[^\n\r()]+", content):
            candidate = _clean_local_path_candidate(match.group(0))
            if candidate.exists() and candidate.is_dir():
                return str(candidate)
    return None

def _identify_last_local_app_turn(session_id: str) -> dict:
    working_context = get_working_context(session_id)
    folder_value = working_context.get("lastInspectedFolder") or working_context.get("lastLocalFolder") or _last_folder_from_history(session_id)
    if not folder_value:
        result_text = "I do not have context for the last folder yet. Ask me to search or inspect a folder first, for example: search for the chatbot folder."
    else:
        folder = Path(folder_value)
        if not folder.exists() or not folder.is_dir():
            result_text = f"The last remembered path cannot be read as a folder: {folder}"
        else:
            try:
                result_text = _identify_project_folder(folder)
            except OSError as exc:
                result_text = f"I found folder {folder}, but I could not identify its contents yet: {exc}"

    return {
        "capability": "Automation",
        "department": "platform",
        "agent": "Local File Tool",
        "objectives": ["Mengidentifikasi jenis aplikasi dari folder lokal terakhir"],
        "tasks": ["Baca marker project", "Cek isi folder", "Simpulkan tipe aplikasi"],
        "actionType": None,
        "resultText": result_text,
        "memoryProposal": None,
        "aiSource": "local-search",
    }

def _local_folder_from_message_or_context(message: str, session_id: str) -> str | None:
    for match in re.finditer(r"[A-Za-z]:\\[^\n\r]+", message or ""):
        candidate = _clean_local_path_candidate(match.group(0))
        if candidate.exists() and candidate.is_dir():
            return str(candidate)

    working_context = get_working_context(session_id)
    folder_value = working_context.get("lastInspectedFolder") or working_context.get("lastLocalFolder") or _last_folder_from_history(session_id)
    if folder_value:
        candidate = Path(folder_value)
        if candidate.exists() and candidate.is_dir():
            return str(candidate)
    return None

def _open_last_local_folder_in_vscode_turn(message: str, session_id: str) -> dict:
    folder_value = _local_folder_from_message_or_context(message, session_id)
    if not folder_value:
        result_text = "I do not have a local folder to open in VS Code yet. Ask me to search or inspect a folder first."
    else:
        try:
            payload = open_folder(folder_value)
            if payload.get("ok"):
                result_text = f"I added this folder to the VS Code workspace: {folder_value}"
            else:
                result_text = f"VS Code could not open folder {folder_value} yet: {payload.get('error') or 'invalid bridge response'}."
        except VSCodeBridgeError as exc:
            result_text = f"I found folder {folder_value}, but VS Code Bridge could not open it yet: {exc}"

    return {
        "capability": "Automation",
        "department": "platform",
        "agent": "VS Code Agent",
        "objectives": ["Membuka folder lokal di workspace VS Code"],
        "tasks": ["Ambil folder lokal terakhir", "Panggil VS Code Bridge open-folder"],
        "actionType": None,
        "resultText": result_text,
        "memoryProposal": None,
        "aiSource": "vscode",
    }

def _drive_access_turn() -> dict:
    drives = []
    for letter in "ABCDEFGHIJKLMNOPQRSTUVWXYZ":
        root = Path(f"{letter}:/")
        if root.exists():
            drives.append(str(root))

    drive_text = ", ".join(drives) if drives else "no filesystem drives detected yet"
    return {
        "capability": "Automation",
        "department": "platform",
        "agent": "Local File Tool",
        "objectives": ["Menjelaskan kemampuan akses file dan drive lokal"],
        "tasks": ["Cek drive filesystem yang tersedia", "Jelaskan batas akses file lokal"],
        "actionType": None,
        "resultText": (
            f"Yes, as long as the drive is visible to Windows and OS permissions allow access. "
            f"Currently detected drives from ManOs: {drive_text}. "
            "I can search, read metadata, and help open files/folders through the local backend. "
            "For file contents, I can read text/structured files of reasonable size; areas requiring admin permission, locked files, or unmounted drives are still inaccessible."
        ),
        "memoryProposal": None,
        "aiSource": "local-search",
    }

def _local_file_stats_turn(message: str, session_id: str) -> dict:
    folder_value = _local_folder_from_message_or_context(message, session_id) or str(Path("C:/Manos/manos-app"))
    folder = Path(folder_value)
    if not folder.exists() or not folder.is_dir():
        return _deterministic_turn(f"I do not have a valid folder to check files: {folder_value}", capability="Automation", department="platform", agent="Local File Tool", ai_source="local-search")
    files = []
    deadline = time.monotonic() + 4
    try:
        for root, dirs, names in os.walk(folder):
            dirs[:] = [item for item in dirs if item not in {"node_modules", ".git", ".venv", "dist", "__pycache__"}]
            for name in names:
                if time.monotonic() > deadline:
                    break
                path = Path(root) / name
                try:
                    stat = path.stat()
                    files.append((path, stat.st_size, stat.st_mtime))
                except OSError:
                    continue
            if time.monotonic() > deadline:
                break
    except OSError as exc:
        return _deterministic_turn(f"I could not read folder {folder}: {exc}", capability="Automation", department="platform", agent="Local File Tool", ai_source="local-search")
    if not files:
        result_text = f"I could not find files in {folder}."
    elif re.search(r"\b(?:terbesar|largest|paling\s+besar)\b", message or "", re.IGNORECASE):
        selected = sorted(files, key=lambda item: item[1], reverse=True)[:8]
        result_text = f"Largest files in {folder}:\n" + "\n".join(f"{index}. {path} - {size:,} bytes" for index, (path, size, _mtime) in enumerate(selected, start=1))
    else:
        selected = sorted(files, key=lambda item: item[2], reverse=True)[:8]
        result_text = f"Newest files in {folder}:\n" + "\n".join(f"{index}. {path} - {datetime.fromtimestamp(mtime).strftime('%Y-%m-%d %H:%M:%S')}" for index, (path, _size, mtime) in enumerate(selected, start=1))
    return _deterministic_turn(result_text, capability="Automation", department="platform", agent="Local File Tool", ai_source="local-search")
