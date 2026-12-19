from __future__ import annotations

import os
from uuid import uuid4

from family_agent.config import Settings
from family_agent.db import connect, init_state


class SessionStore:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.conn = connect(settings.state_path)
        init_state(self.conn)

    def create_chat(self, member_id: str, title: str = "Новый чат", agent_id: str = "general") -> dict:
        chat_id = f"cht-{uuid4().hex[:10]}"
        self.conn.execute(
            "INSERT INTO chats(id, member_id, title, agent_id) VALUES (?, ?, ?, ?)",
            (chat_id, member_id, title, agent_id or "general"),
        )
        self.conn.commit()
        return self.get_chat(member_id, chat_id)

    def list_chats(self, member_id: str, agent_id: str | None = None) -> list[dict]:
        if agent_id:
            rows = self.conn.execute(
                """
                SELECT id, member_id, title, created_at, updated_at, agent_id, web_search
                FROM chats
                WHERE member_id = ? AND agent_id = ?
                ORDER BY updated_at DESC, created_at DESC
                """,
                (member_id, agent_id),
            ).fetchall()
        else:
            rows = self.conn.execute(
                """
                SELECT id, member_id, title, created_at, updated_at, agent_id, web_search
                FROM chats
                WHERE member_id = ?
                ORDER BY updated_at DESC, created_at DESC
                """,
                (member_id,),
            ).fetchall()
        return [self.normalize(row) for row in rows]

    @staticmethod
    def normalize(row):
        chat = dict(row)
        if chat["agent_id"] == "family":
            chat["agent_id"] = "general"
        return chat

    def switch(self, member_id, chat_id, agent_id):
        self.get_chat(member_id, chat_id)
        self.conn.execute("UPDATE chats SET agent_id=? WHERE id=? AND member_id=?", (agent_id, chat_id, member_id))
        self.select_agent(member_id, agent_id)
        return self.get_chat(member_id, chat_id)

    def get_chat(self, member_id: str, chat_id: str) -> dict:
        row = self.conn.execute(
            "SELECT id, member_id, title, created_at, updated_at, agent_id, web_search FROM chats WHERE id = ?",
            (chat_id,),
        ).fetchone()
        if not row or row["member_id"] != member_id:
            raise KeyError("Чат не найден")
        return self.normalize(row)

    def ensure_chat(self, member_id: str, chat_id: str | None = None) -> str:
        if chat_id:
            return self.get_chat(member_id, chat_id)["id"]
        row = self.conn.execute(
            """
            SELECT id FROM chats
            WHERE member_id = ?
            ORDER BY updated_at DESC, created_at DESC
            LIMIT 1
            """,
            (member_id,),
        ).fetchone()
        if row:
            return row["id"]
        return self.create_chat(member_id, agent_id=self.selected_agent(member_id))["id"]

    def selected_agent(self, member_id: str) -> str:
        row = self.conn.execute(
            "SELECT agent_id FROM member_agents WHERE member_id = ?",
            (member_id,),
        ).fetchone()
        return row["agent_id"] if row and row["agent_id"] != "family" else "general"

    def select_agent(self, member_id: str, agent_id: str) -> str:
        self.conn.execute(
            """
            INSERT INTO member_agents(member_id, agent_id) VALUES (?, ?)
            ON CONFLICT(member_id) DO UPDATE SET agent_id = excluded.agent_id
            """,
            (member_id, agent_id),
        )
        self.conn.commit()
        return agent_id

    def set_web_search(self, member_id: str, chat_id: str, enabled: bool) -> dict:
        chat = self.get_chat(member_id, chat_id)
        self.conn.execute(
            "UPDATE chats SET web_search = ? WHERE id = ?",
            (1 if enabled else 0, chat["id"]),
        )
        self.conn.commit()
        return self.get_chat(member_id, chat_id)

    def _touch_chat(self, chat_id: str, title: str | None = None) -> None:
        if title:
            self.conn.execute(
                """
                UPDATE chats
                SET title = CASE WHEN title IN ('Новый чат', 'Предыдущий чат') THEN ? ELSE title END,
                    updated_at = CURRENT_TIMESTAMP
                WHERE id = ?
                """,
                (title, chat_id),
            )
        else:
            self.conn.execute(
                "UPDATE chats SET updated_at = CURRENT_TIMESTAMP WHERE id = ?",
                (chat_id,),
            )

    def add(self, member_id: str, role: str, content: str, chat_id: str | None = None, *, run=None) -> str:
        chat_id = self.ensure_chat(member_id, chat_id)
        row = self.conn.execute(
            "INSERT INTO messages(member_id, chat_id, role, content) VALUES (?, ?, ?, ?) RETURNING id",
            (member_id, chat_id, role, content),
        ).fetchone()
        title = None
        if role == "user":
            title = content.strip().replace("\n", " ")[:48] or None
        self._touch_chat(chat_id, title)
        self.conn.commit()
        if run:
            run.store.execute("UPDATE agent_runs SET message_id=? WHERE turn_id=?", row["id"], run.id)
        return chat_id

    def history(self, member_id: str, limit: int, chat_id: str | None = None) -> list[dict[str, str]]:
        chat_id = self.ensure_chat(member_id, chat_id)
        rows = self.conn.execute(
            """
            SELECT id, role, content, created_at FROM messages
            WHERE member_id = ? AND chat_id = ?
            ORDER BY id DESC
            LIMIT ?
            """,
            (member_id, chat_id, limit),
        ).fetchall()
        items = [
            {
                "id": row["id"],
                "role": row["role"],
                "content": row["content"],
                "created_at": row["created_at"],
            }
            for row in rows
        ]
        items.reverse()
        return items

    def all_messages(self, member_id: str, chat_id: str | None = None) -> list[dict[str, str]]:
        chat_id = self.ensure_chat(member_id, chat_id)
        rows = self.conn.execute(
            """
            SELECT role, content FROM messages
            WHERE member_id = ? AND chat_id = ?
            ORDER BY id
            """,
            (member_id, chat_id),
        ).fetchall()
        return [{"role": row["role"], "content": row["content"]} for row in rows]

    def summary(self, member_id: str, chat_id: str | None = None) -> str:
        chat_id = self.ensure_chat(member_id, chat_id)
        row = self.conn.execute(
            "SELECT summary FROM chat_summaries WHERE chat_id = ?", (chat_id,)
        ).fetchone()
        return row["summary"] if row else ""

    def set_summary(self, member_id: str, summary: str, chat_id: str | None = None) -> None:
        chat_id = self.ensure_chat(member_id, chat_id)
        self.conn.execute(
            """
            INSERT INTO chat_summaries(chat_id, summary) VALUES (?, ?)
            ON CONFLICT(chat_id) DO UPDATE SET summary = excluded.summary, updated_at = CURRENT_TIMESTAMP
            """,
            (chat_id, summary),
        )
        self.conn.commit()

    def compact_if_needed(self, member_id: str, model, chat_id: str | None = None) -> None:
        chat_id = self.ensure_chat(member_id, chat_id)
        messages = self.all_messages(member_id, chat_id)
        keep = self.settings.compaction_keep_turns
        if len(messages) <= keep + 6:
            return
        older = messages[:-keep]
        blob = "\n".join(f"{m['role']}: {m['content']}" for m in older)
        prompt = [
            {
                "role": "system",
                "content": "Сожми диалог в краткую сводку на русском. Сохрани факты, договорённости и незакрытые просьбы.",
            },
            {"role": "user", "content": blob[:12000]},
        ]
        try:
            summary = model.complete(prompt)
        except Exception:
            summary = blob[:2000]
        self.set_summary(member_id, summary, chat_id)

    def add_notice(self, member_id: str, kind: str, payload: str) -> None:
        if os.getenv("SERVICE") == "agent":
            import json
            from .services.client import rpc

            return rpc("notifications", "add_notice", member_id, kind=kind, payload=json.loads(payload))
        self.conn.execute(
            "INSERT INTO notices(member_id, kind, payload) VALUES (?, ?, ?)",
            (member_id, kind, payload),
        )
        self.conn.commit()

    def pop_notices(self, member_id: str) -> list[dict]:
        if os.getenv("SERVICE") == "agent":
            from .services.client import rpc

            return rpc("notifications", "pop_notices", member_id)
        rows = self.conn.execute(
            "SELECT id, kind, payload FROM notices WHERE member_id = ? AND consumed = 0 ORDER BY id",
            (member_id,),
        ).fetchall()
        ids = [row["id"] for row in rows]
        if ids:
            self.conn.execute(
                f"UPDATE notices SET consumed = 1 WHERE id IN ({','.join('?' * len(ids))})",
                ids,
            )
            self.conn.commit()
        return [dict(row) for row in rows]

    def add_pending_file(self, file_id: str, member_id: str, path: str, filename: str) -> None:
        self.conn.execute(
            "INSERT INTO pending_files(id, member_id, path, filename) VALUES (?, ?, ?, ?)",
            (file_id, member_id, path, filename),
        )
        self.conn.commit()

    def get_pending_file(self, file_id: str) -> dict | None:
        row = self.conn.execute("SELECT * FROM pending_files WHERE id = ?", (file_id,)).fetchone()
        return dict(row) if row else None
