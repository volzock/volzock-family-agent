from __future__ import annotations

import json
from datetime import datetime, timedelta
from typing import Any
from uuid import uuid4

from family_agent.config.settings import Settings
from family_agent.storage.db import connect, init_state


class HitlStore:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.conn = connect(settings.state_path)
        init_state(self.conn)

    def create(
        self,
        member_id: str,
        approver_id: str,
        kind: str,
        payload: dict[str, Any],
    ) -> dict[str, Any]:
        item_id = uuid4().hex[:12]
        expires = (datetime.now() + timedelta(seconds=self.settings.hitl_timeout_sec)).isoformat(
            timespec="seconds"
        )
        self.conn.execute(
            """
            INSERT INTO hitl(id, member_id, approver_id, kind, payload, status, expires_at)
            VALUES (?, ?, ?, ?, ?, 'pending', ?)
            """,
            (item_id, member_id, approver_id, kind, json.dumps(payload, ensure_ascii=False), expires),
        )
        self.conn.commit()
        return self.get(item_id)

    def get(self, item_id: str) -> dict[str, Any]:
        row = self.conn.execute("SELECT * FROM hitl WHERE id = ?", (item_id,)).fetchone()
        if not row:
            raise KeyError(item_id)
        data = dict(row)
        data["payload"] = json.loads(data["payload"])
        return data

    def pending_for(self, member_id: str) -> list[dict[str, Any]]:
        self.expire_old()
        rows = self.conn.execute(
            "SELECT * FROM hitl WHERE approver_id = ? AND status = 'pending' ORDER BY created_at",
            (member_id,),
        ).fetchall()
        result = []
        for row in rows:
            data = dict(row)
            data["payload"] = json.loads(data["payload"])
            result.append(data)
        return result

    def resolve(self, item_id: str, approver_id: str, approved: bool) -> dict[str, Any]:
        item = self.get(item_id)
        if item["approver_id"] != approver_id:
            raise PermissionError("Подтвердить может только назначенный человек")
        now = datetime.now().isoformat(timespec="seconds")
        self.conn.execute(
            """UPDATE hitl SET status=CASE WHEN expires_at<=? THEN 'expired' ELSE ? END
               WHERE id=? AND approver_id=? AND status='pending'""",
            (now, "approved" if approved else "denied", item_id, approver_id),
        )
        self.conn.commit()
        return self.get(item_id)

    def expire_old(self) -> None:
        now = datetime.now().isoformat(timespec="seconds")
        self.conn.execute(
            "UPDATE hitl SET status = 'expired' WHERE status = 'pending' AND expires_at <= ?",
            (now,),
        )
        self.conn.commit()
