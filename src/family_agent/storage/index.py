from __future__ import annotations

import sqlite3
from pathlib import Path

from family_agent.storage.db import connect, init_index


class MemoryIndex:
    def __init__(self, path: Path):
        self.conn = connect(path)
        init_index(self.conn)

    def clear(self) -> None:
        self.conn.execute("DELETE FROM memory_fts")
        self.conn.commit()

    def remove_file(self, rel: str) -> None:
        self.conn.execute("DELETE FROM memory_fts WHERE path = ?", (rel,))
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
        if not isinstance(self.conn, sqlite3.Connection):
            self.conn.execute(
                """INSERT INTO memory_fts(path,owner,visibility,title,body) VALUES(?,?,?,?,?)
                ON CONFLICT(path) DO UPDATE SET owner=excluded.owner,visibility=excluded.visibility,
                title=excluded.title,body=excluded.body""",
                (rel, owner or "", visibility, title, body),
            )
            return
        self.conn.execute("DELETE FROM memory_fts WHERE path = ?", (rel,))
        self.conn.execute(
            "INSERT INTO memory_fts(path, owner, visibility, title, body) VALUES (?, ?, ?, ?, ?)",
            (rel, owner or "", visibility, title, body),
        )
        self.conn.commit()

    def search(self, query: str, limit: int = 5, member_id: str | None = None) -> list[dict]:
        q = query.strip()
        if not q:
            return []
        if not isinstance(self.conn, sqlite3.Connection):
            return self.conn.execute(
                """SELECT path,owner,visibility,title,
                ts_headline('russian',body,query) AS snippet FROM memory_fts,
                websearch_to_tsquery('russian',?) query WHERE document @@ query
                AND (visibility='family' OR owner=?) ORDER BY ts_rank(document,query) DESC LIMIT ?""",
                (" OR ".join(q.split()), member_id, limit),
            ).fetchall()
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
