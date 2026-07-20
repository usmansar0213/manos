import json
import os
import sqlite3
from pathlib import Path
from typing import Any


# MANOS_DATA_DIR lets deployment/tests point the SQLite store somewhere else
# than the default backend/data folder. This matters in particular for
# automated tests: they must NOT share the same manos_memory.db as a real
# running backend, since concurrent WAL-mode SQLite access from an
# environment that can't reliably delete/rename files (e.g. a synced/virtual
# filesystem) corrupts the -wal/-shm sidecar files and eventually makes the
# database unopenable. See backend/tests/conftest.py, which sets this env
# var to an isolated temp directory before any test imports the app.
DATA_DIR = Path(os.environ.get("MANOS_DATA_DIR") or Path(__file__).resolve().parents[2] / "data")
DB_PATH = DATA_DIR / "manos_memory.db"


def _connect() -> sqlite3.Connection:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(DB_PATH)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA journal_mode=WAL")
    _ensure_schema(connection)
    return connection


def _ensure_schema(connection: sqlite3.Connection) -> None:
    connection.executescript(
        """
        CREATE TABLE IF NOT EXISTS conversations (
            id TEXT PRIMARY KEY,
            title TEXT,
            working_context_json TEXT NOT NULL DEFAULT '{}',
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS conversation_turns (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            conversation_id TEXT NOT NULL,
            role TEXT NOT NULL,
            content TEXT NOT NULL,
            ai_source TEXT,
            action_type TEXT,
            metadata_json TEXT NOT NULL DEFAULT '{}',
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (conversation_id) REFERENCES conversations(id)
        );

        -- Long-Term Memory (BRD 6.12): entri hanya ditulis setelah user
        -- konfirmasi eksplisit di UI (lihat routers/memory.py). Persisten
        -- lintas refresh browser dan lintas channel (desktop/mobile), beda
        -- dari sebelumnya yang cuma React state di frontend.
        CREATE TABLE IF NOT EXISTS memory_entries (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            conversation_id TEXT NOT NULL,
            label TEXT,
            value TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );

        -- Audit Trail (BRD 11.13/14.4): riwayat keputusan approval & event
        -- sistem lain. Sama seperti memory_entries, ini dulunya cuma React
        -- state dan hilang tiap refresh.
        CREATE TABLE IF NOT EXISTS audit_log_entries (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            conversation_id TEXT NOT NULL,
            status TEXT NOT NULL,
            detail TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        """
    )
    connection.commit()


def ensure_conversation(conversation_id: str, title: str | None = None) -> None:
    with _connect() as connection:
        connection.execute(
            """
            INSERT INTO conversations (id, title)
            VALUES (?, ?)
            ON CONFLICT(id) DO UPDATE SET updated_at = CURRENT_TIMESTAMP
            """,
            (conversation_id, title),
        )
        connection.commit()


def save_turn(
    conversation_id: str,
    role: str,
    content: str,
    ai_source: str | None = None,
    action_type: str | None = None,
    metadata: dict[str, Any] | None = None,
) -> None:
    ensure_conversation(conversation_id)
    with _connect() as connection:
        connection.execute(
            """
            INSERT INTO conversation_turns
            (conversation_id, role, content, ai_source, action_type, metadata_json)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (conversation_id, role, content, ai_source, action_type, json.dumps(metadata or {}, ensure_ascii=False)),
        )
        connection.execute(
            "UPDATE conversations SET updated_at = CURRENT_TIMESTAMP WHERE id = ?",
            (conversation_id,),
        )
        connection.commit()


def recent_turns(conversation_id: str, limit: int = 12) -> list[dict[str, Any]]:
    ensure_conversation(conversation_id)
    with _connect() as connection:
        rows = connection.execute(
            """
            SELECT role, content, ai_source, action_type, metadata_json, created_at
            FROM conversation_turns
            WHERE conversation_id = ?
            ORDER BY id DESC
            LIMIT ?
            """,
            (conversation_id, limit),
        ).fetchall()

    turns = []
    for row in reversed(rows):
        turns.append(
            {
                "role": row["role"],
                "content": row["content"],
                "aiSource": row["ai_source"],
                "actionType": row["action_type"],
                "metadata": json.loads(row["metadata_json"] or "{}"),
                "createdAt": row["created_at"],
            }
        )
    return turns


def get_working_context(conversation_id: str) -> dict[str, Any]:
    ensure_conversation(conversation_id)
    with _connect() as connection:
        row = connection.execute(
            "SELECT working_context_json FROM conversations WHERE id = ?",
            (conversation_id,),
        ).fetchone()
    if not row:
        return {}
    return json.loads(row["working_context_json"] or "{}")


def update_working_context(conversation_id: str, updates: dict[str, Any]) -> dict[str, Any]:
    context = get_working_context(conversation_id)
    context.update({key: value for key, value in updates.items() if value is not None})
    with _connect() as connection:
        connection.execute(
            """
            UPDATE conversations
            SET working_context_json = ?, updated_at = CURRENT_TIMESTAMP
            WHERE id = ?
            """,
            (json.dumps(context, ensure_ascii=False), conversation_id),
        )
        connection.commit()
    return context


def save_memory_entry(conversation_id: str, label: str | None, value: str) -> dict[str, Any]:
    ensure_conversation(conversation_id)
    with _connect() as connection:
        cursor = connection.execute(
            "INSERT INTO memory_entries (conversation_id, label, value) VALUES (?, ?, ?)",
            (conversation_id, label, value),
        )
        connection.commit()
        row = connection.execute(
            "SELECT id, label, value, created_at FROM memory_entries WHERE id = ?",
            (cursor.lastrowid,),
        ).fetchone()
    return {"id": f"mem-{row['id']}", "label": row["label"], "value": row["value"], "createdAt": row["created_at"]}


def list_memory_entries(conversation_id: str) -> list[dict[str, Any]]:
    with _connect() as connection:
        rows = connection.execute(
            "SELECT id, label, value, created_at FROM memory_entries WHERE conversation_id = ? ORDER BY id ASC",
            (conversation_id,),
        ).fetchall()
    return [
        {"id": f"mem-{row['id']}", "label": row["label"], "value": row["value"], "createdAt": row["created_at"]}
        for row in rows
    ]


def save_audit_entry(conversation_id: str, status: str, detail: str) -> dict[str, Any]:
    ensure_conversation(conversation_id)
    with _connect() as connection:
        cursor = connection.execute(
            "INSERT INTO audit_log_entries (conversation_id, status, detail) VALUES (?, ?, ?)",
            (conversation_id, status, detail),
        )
        connection.commit()
        row = connection.execute(
            "SELECT id, status, detail, created_at FROM audit_log_entries WHERE id = ?",
            (cursor.lastrowid,),
        ).fetchone()
    return {
        "id": f"audit-{row['id']}",
        "status": row["status"],
        "detail": row["detail"],
        "timestamp": row["created_at"],
    }


def list_audit_entries(conversation_id: str) -> list[dict[str, Any]]:
    with _connect() as connection:
        rows = connection.execute(
            "SELECT id, status, detail, created_at FROM audit_log_entries WHERE conversation_id = ? ORDER BY id ASC",
            (conversation_id,),
        ).fetchall()
    return [
        {"id": f"audit-{row['id']}", "status": row["status"], "detail": row["detail"], "timestamp": row["created_at"]}
        for row in rows
    ]
