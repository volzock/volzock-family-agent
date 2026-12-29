import json
import os
from datetime import datetime
from uuid import uuid4
from zoneinfo import ZoneInfo

from .lists import label


class Notifications:
    def __init__(self, conn, user, family):
        self.db = conn
        self.user = user

    def list_notifications(self):
        rows = self.db.execute(
            "SELECT id,kind,payload FROM notices WHERE member_id=%s AND consumed=0 AND kind NOT IN ('hitl','calendar_request') ORDER BY id DESC",
            (self.user,),
        ).fetchall()
        return [
            {
                "id": row["id"],
                "kind": row["kind"],
                "text": json.loads(row["payload"]).get("text", row["kind"]),
            }
            for row in rows
        ]

    def mark_notification_read(self, notice_id: int):
        if not self.db.execute(
            "UPDATE notices SET consumed=1 WHERE member_id=%s AND id=%s", (self.user, notice_id)
        ).rowcount:
            raise KeyError("Уведомление не найдено")
        return {"ok": True}

    def pop_notices(self):
        return self.db.execute(
            "UPDATE notices SET consumed=1 WHERE member_id=%s AND consumed=0 RETURNING id,kind,payload",
            (self.user,),
        ).fetchall()

    def add_notice(self, kind: str, payload: dict):
        from .delivery import enqueue

        if kind not in ("hitl", "calendar_request"):
            self.db.execute(
                "INSERT INTO notices(member_id,kind,payload) VALUES(%s,%s,%s)",
                (self.user, kind, json.dumps(payload, ensure_ascii=False)),
            )
        enqueue(self.db, "telegram", "notify", self.user, {"kind": kind, "payload": payload})
        return {"ok": True}

    def list_reminders(self):
        return self.db.execute(
            "SELECT id,fire_at,text FROM reminders WHERE member_id=%s AND delivered=0 ORDER BY fire_at",
            (self.user,),
        ).fetchall()

    def set_reminder(self, text: str, fire_at: str):
        stamp = datetime.fromisoformat(fire_at)
        if stamp.tzinfo is None:
            stamp = stamp.replace(tzinfo=ZoneInfo(os.getenv("TZ", "Europe/Moscow")))
        return self.db.execute(
            """INSERT INTO reminders(id,member_id,audience,fire_at,text)
            VALUES(%s,%s,%s,%s,%s) RETURNING id,fire_at""",
            (uuid4().hex, self.user, self.user, stamp, label(text)),
        ).fetchone()

    def cancel_reminder(self, reminder_id: str):
        if not self.db.execute(
            "DELETE FROM reminders WHERE member_id=%s AND id=%s AND delivered=0",
            (self.user, reminder_id),
        ).rowcount:
            raise KeyError("Напоминание не найдено")
        return {"ok": True}


def tick(db):
    for row in db.execute(
        "UPDATE reminders SET delivered=1 WHERE delivered=0 AND fire_at<=now() RETURNING member_id,text"
    ).fetchall():
        Notifications(db, row["member_id"], None).add_notice(
            "reminder", {"text": "Напоминание: " + row["text"]}
        )


def digests():
    from types import SimpleNamespace

    from family_agent.chat.identity import Member
    from family_agent.planning.digest import DigestBuilder

    from .client import RemotePlanner, rpc
    from .storage import pool

    tz = os.getenv("TZ", "Europe/Moscow")
    now = datetime.now(ZoneInfo(tz))
    planner = RemotePlanner()
    builder = DigestBuilder(SimpleNamespace(timezone=tz), planner, planner)
    for m in rpc("identity", "members"):
        if not m["morning_digest_enabled"] or not m["morning_digest_time"]:
            continue
        if m["morning_digest_time"].zfill(5) != now.strftime("%H:%M"):
            continue
        key = m["id"] + ":" + now.date().isoformat()
        text = builder.build(Member(**m, pin=""))
        with pool().connection() as db:
            if db.execute(
                "INSERT INTO schedules(id) VALUES(%s) ON CONFLICT DO NOTHING", (key,)
            ).rowcount:
                Notifications(db, m["id"], None).add_notice("digest", {"text": text})
