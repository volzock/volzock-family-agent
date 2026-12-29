from __future__ import annotations

import os
import sqlite3
from pathlib import Path


def connect(path: Path) -> sqlite3.Connection:
    if os.getenv("SERVICE") == "agent":
        from family_agent.services.storage import StateDatabase

        return StateDatabase()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def init_state(conn: sqlite3.Connection) -> None:
    if not isinstance(conn, sqlite3.Connection):
        return
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS chat_folders (
            id TEXT PRIMARY KEY, member_id TEXT NOT NULL, name TEXT NOT NULL,
            name_key TEXT NOT NULL, UNIQUE(member_id, name_key)
        );
        CREATE TABLE IF NOT EXISTS chats (
            id TEXT PRIMARY KEY,
            member_id TEXT NOT NULL,
            title TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            agent_id TEXT NOT NULL DEFAULT 'family',
            web_search INTEGER NOT NULL DEFAULT 1
        );
        CREATE TABLE IF NOT EXISTS member_agents (
            member_id TEXT PRIMARY KEY,
            agent_id TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS messages (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            member_id TEXT NOT NULL,
            chat_id TEXT,
            role TEXT NOT NULL,
            content TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS summaries (
            member_id TEXT PRIMARY KEY,
            summary TEXT NOT NULL,
            updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS chat_summaries (
            chat_id TEXT PRIMARY KEY,
            summary TEXT NOT NULL,
            updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS hitl (
            id TEXT PRIMARY KEY,
            member_id TEXT NOT NULL,
            approver_id TEXT NOT NULL,
            kind TEXT NOT NULL,
            payload TEXT NOT NULL,
            status TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            expires_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS reminders (
            id TEXT PRIMARY KEY,
            member_id TEXT,
            audience TEXT NOT NULL,
            fire_at TEXT NOT NULL,
            text TEXT NOT NULL,
            delivered INTEGER NOT NULL DEFAULT 0
        );
        CREATE TABLE IF NOT EXISTS pending_files (
            id TEXT PRIMARY KEY,
            member_id TEXT NOT NULL,
            path TEXT NOT NULL,
            filename TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS notices (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            member_id TEXT NOT NULL,
            kind TEXT NOT NULL,
            payload TEXT NOT NULL,
            consumed INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        """
    )
    conn.commit()
    from family_agent.core.runs import SCHEMA
    conn.execute(SCHEMA)
    conn.execute("CREATE INDEX IF NOT EXISTS agent_runs_chat ON agent_runs(member_id, chat_id, started)")
    migrate_state(conn)


def _columns(conn: sqlite3.Connection, table: str) -> set[str]:
    return {row[1] for row in conn.execute(f"PRAGMA table_info({table})")}


def migrate_state(conn: sqlite3.Connection) -> None:
    if "chats" in {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}:
        if "agent_id" not in _columns(conn, "chats"):
            conn.execute("ALTER TABLE chats ADD COLUMN agent_id TEXT NOT NULL DEFAULT 'family'")
        if "folder_id" not in _columns(conn, "chats"):
            conn.execute("ALTER TABLE chats ADD COLUMN folder_id TEXT NOT NULL DEFAULT ''")
        if "model" not in _columns(conn, "chats"):
            conn.execute("ALTER TABLE chats ADD COLUMN model TEXT NOT NULL DEFAULT ''")
        if "web_search" not in _columns(conn, "chats"):
            conn.execute("ALTER TABLE chats ADD COLUMN web_search INTEGER NOT NULL DEFAULT 1")
    if "chat_id" not in _columns(conn, "pending_files"):
        conn.execute("ALTER TABLE pending_files ADD COLUMN chat_id TEXT")
    if "chat_id" not in _columns(conn, "messages"):
        conn.execute("ALTER TABLE messages ADD COLUMN chat_id TEXT")
    members = [
        row[0]
        for row in conn.execute(
            "SELECT DISTINCT member_id FROM messages WHERE chat_id IS NULL OR chat_id = ''"
        )
    ]
    for member_id in members:
        chat_id = f"cht-legacy-{member_id}"
        conn.execute(
            """
            INSERT OR IGNORE INTO chats(id, member_id, title)
            VALUES (?, ?, ?)
            """,
            (chat_id, member_id, "Предыдущий чат"),
        )
        conn.execute(
            "UPDATE messages SET chat_id = ? WHERE member_id = ? AND (chat_id IS NULL OR chat_id = '')",
            (chat_id, member_id),
        )
        summary = conn.execute(
            "SELECT summary FROM summaries WHERE member_id = ?", (member_id,)
        ).fetchone()
        if summary:
            conn.execute(
                """
                INSERT OR IGNORE INTO chat_summaries(chat_id, summary)
                VALUES (?, ?)
                """,
                (chat_id, summary[0]),
            )
    conn.commit()


def init_index(conn: sqlite3.Connection) -> None:
    if not isinstance(conn, sqlite3.Connection):
        return
    conn.executescript(
        """
        CREATE VIRTUAL TABLE IF NOT EXISTS memory_fts USING fts5(
            path,
            owner,
            visibility,
            title,
            body,
            tokenize = 'unicode61'
        );
        """
    )
    conn.commit()
