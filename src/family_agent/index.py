from __future__ import annotations

import sqlite3
from pathlib import Path

from family_agent.db import connect, init_index


class MemoryIndex:
    def __init__(self, path: Path):
        self.conn = connect(path)
        init_index(self.conn)

    def clear(self) -> None:
        self.conn.execute("DELETE FROM memory_fts")
        self.conn.commit()

    def upsert_file(self, path: Path, rel: str, visibility: str, owner: str | None) -> None:
        body = path.read_text(encoding="utf-8") if path.exists() else ""
        self.upsert_text(rel, visibility, owner, path.stem, body)

    def upsert_text(
        self,
        rel: str,
        visibility: str,
        owner: str | None,
        title: str,
        body: str,
    ) -> None:
        self.conn.execute("DELETE FROM memory_fts WHERE path = ?", (rel,))
        self.conn.execute(
            "INSERT INTO memory_fts(path, owner, visibility, title, body) VALUES (?, ?, ?, ?, ?)",
            (rel, owner or "", visibility, title, body),
        )
        self.conn.commit()

    def search(self, query: str, limit: int = 5) -> list[dict]:
        q = query.strip()
        if not q:
            return []
        try:
            rows = self.conn.execute(
                """
                SELECT path, owner, visibility, title,
                       snippet(memory_fts, 4, '[', ']', '…', 16) AS snippet
                FROM memory_fts
                WHERE memory_fts MATCH ?
                LIMIT ?
                """,
                (self._fts_query(q), limit),
            ).fetchall()
        except sqlite3.OperationalError:
            rows = self.conn.execute(
                """
                SELECT path, owner, visibility, title, substr(body, 1, 240) AS snippet
                FROM memory_fts
                WHERE body LIKE ? OR title LIKE ?
                LIMIT ?
                """,
                (f"%{q}%", f"%{q}%", limit),
            ).fetchall()
        return [dict(row) for row in rows]

    def _fts_query(self, query: str) -> str:
        tokens = [t for t in query.replace('"', " ").split() if t]
        if not tokens:
            return query
        return " OR ".join(f'"{t}"' for t in tokens)
