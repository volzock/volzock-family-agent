from dataclasses import asdict

from psycopg.types.json import Jsonb

from family_agent.calendar.acl import CalendarAcl
from family_agent.storage.markdown_ops import CalendarEvent, Epic, Task, new_id
from family_agent.tasks.store import check_window
from family_agent.tasks.subtasks import normalize_subtasks

from .lists import Conflict, label


class Rules(CalendarAcl):
    def __init__(self, db):
        self.db = db
        row = db.execute("SELECT * FROM access_rules WHERE id=1 FOR UPDATE").fetchone()
        self.requests = row["requests"]
        self.grants = row["grants"]

    def save(self):
        self.db.execute(
            "UPDATE access_rules SET grants=%s, requests=%s WHERE id=1",
            (Jsonb(self.grants), Jsonb(self.requests)),
        )


class Planner:
    def __init__(self, conn, user, family):
        self.db = conn
        self.user = user

    def _visible(self, kind, owner=None):
        if owner and owner != self.user:
            if kind != "event" or not self.can_view(owner):
                raise PermissionError("Нет права смотреть этот календарь")
            rows = self.db.execute(
                "SELECT * FROM records WHERE kind=%s AND owner=%s ORDER BY position", (kind, owner)
            )
        else:
            rows = self.db.execute(
                "SELECT * FROM records WHERE kind=%s AND (owner IS NULL OR owner=%s) ORDER BY position",
                (kind, self.user),
            )
        return [dict(r["body"], version=r["version"]) for r in rows]

    def export_markdown(self):
        from family_agent.storage.markdown_ops import (
            render_epics,
            render_events,
            render_tasks,
        )

        documents = {}
        for kind, name, heading, record_type, render in (
            ("task", "tasks", "Задачи", Task, render_tasks),
            ("epic", "epics", "Эпики", Epic, render_epics),
            ("event", "calendar", "Календарь", CalendarEvent, render_events),
        ):
            rows = self._visible(kind)
            for scope in ("personal", "family"):
                selected = [
                    record_type(**{k: v for k, v in row.items() if k != "version"})
                    for row in rows
                    if row["scope"] == scope
                ]
                documents[f"{scope}/{name}.md"] = render(heading, selected)
        return documents

    def _save(self, kind, obj, version=None):
        body = asdict(obj)
        if obj.scope not in ("personal", "family"):
            raise ValueError("Неверная область")
        body["title"] = label(obj.title)
        if kind == "task":
            if obj.status not in ("todo", "doing", "done"):
                raise ValueError("Неверный статус")
            body["start"], body["end"] = check_window(obj.start, obj.end)
            body["subtasks"] = normalize_subtasks(obj.subtasks)
            if obj.epic:
                epic = next(
                    (
                        e
                        for e in self.list_epics()
                        if obj.epic in (e["id"], e["title"]) and e["scope"] == obj.scope
                    ),
                    None,
                )
                if not epic:
                    raise ValueError("Проверьте эпик и область видимости")
                body["epic"] = epic["id"]
        if kind == "event" and not obj.date:
            raise ValueError("Нужна дата")
        if version is None:
            self.db.execute(
                "INSERT INTO records(kind,id,owner,body) VALUES(%s,%s,%s,%s)",
                (kind, obj.id, self.user if obj.scope == "personal" else None, Jsonb(body)),
            )
            return dict(body, version=1)
        if not self.db.execute(
            "UPDATE records SET body=%s,version=version+1 WHERE id=%s AND version=%s",
            (Jsonb(body), obj.id, version),
        ).rowcount:
            raise Conflict("Запись изменилась")
        return dict(body, version=version + 1)

    def _edit(self, kind, id, fields, version):
        row = self.db.execute(
            """SELECT * FROM records WHERE id=%s AND kind=%s AND
            (owner IS NULL OR owner=%s) FOR UPDATE""",
            (id, kind, self.user),
        ).fetchone()
        if not row:
            raise KeyError("Запись не найдена")
        if version is not None and row["version"] != version:
            raise Conflict("Запись изменилась")
        if fields is None:
            self.db.execute("DELETE FROM records WHERE id=%s", (id,))
            return {"ok": True}
        cls = {"task": Task, "epic": Epic, "event": CalendarEvent}[kind]
        body = row["body"]
        for key, value in fields.items():
            if key not in body or key in ("id", "author", "scope"):
                raise ValueError("Поле недоступно")
            if value is not None:
                body[key] = value
        return self._save(kind, cls(**body), row["version"])

    def list_tasks(
        self,
        mine: bool = False,
        scope: str | None = None,
        status: str | None = None,
        epic: str | None = None,
    ):
        return [
            t
            for t in self._visible("task")
            if (not scope or t["scope"] == scope)
            and (not status or t["status"] == status)
            and (epic is None or t["epic"] == epic)
            and (not mine or t["assignee"] in ("", self.user) or t["scope"] == "personal")
        ]

    def add_task(
        self,
        title: str,
        scope: str = "family",
        assignee: str = "",
        due: str = "",
        start: str = "",
        end: str = "",
        note: str = "",
        status: str = "todo",
        epic: str = "",
        subtasks: list[dict] | None = None,
    ):
        return self._save(
            "task",
            Task(
                new_id("tsk"),
                title,
                status,
                assignee,
                due,
                start,
                end,
                self.user,
                note,
                scope,
                epic,
                subtasks or [],
            ),
        )

    def update_task(self, task_id: str, fields: dict, version: int | None = None):
        return self._edit("task", task_id, fields, version)

    def complete_task(self, task_id: str, version: int | None = None):
        return self.update_task(task_id, {"status": "done"}, version)

    def list_epics(self):
        return self._visible("epic")

    def add_epic(self, title: str, scope: str = "family", note: str = "", description: str = ""):
        return self._save(
            "epic",
            Epic(
                new_id("epc"), title, author=self.user, scope=scope, note=note, description=description
            ),
        )

    def update_epic(self, epic_id: str, fields: dict, version: int | None = None):
        return self._edit("epic", epic_id, fields, version)

    def list_events(
        self, date: str | None = None, month: str | None = None, owner_id: str | None = None
    ):
        events = [
            dict(
                e,
                owner=owner_id or (self.user if e["scope"] == "personal" else "family"),
                editable=not owner_id or owner_id == self.user,
            )
            for e in self._visible("event", owner_id)
            if (not date or e["date"] == date) and (not month or e["date"].startswith(month))
        ]
        return sorted(events, key=lambda e: (e["date"], e["time"]))

    def add_event(
        self,
        title: str,
        date: str,
        time: str = "",
        participants: list[str] | None = None,
        reminder: str = "",
        scope: str = "family",
    ):
        return self._save(
            "event",
            CalendarEvent(new_id("evt"), date, time, title, participants or [], reminder, scope),
        )

    def update_event(self, event_id: str, fields: dict, version: int | None = None):
        return self._edit("event", event_id, fields, version)

    def delete_event(self, event_id: str, version: int | None = None):
        return self._edit("event", event_id, None, version)

    def can_view(self, owner_id: str):
        return Rules(self.db).can_view(owner_id, self.user)

    def pending_for(self):
        return Rules(self.db).pending_for(self.user)

    def outgoing_for(self):
        return Rules(self.db).outgoing_for(self.user)

    def grants_of(self):
        return Rules(self.db).grants_of(self.user)

    def request_calendar_access(self, owner_id: str):
        from .delivery import enqueue

        if owner_id == self.user:
            raise ValueError("Это ваш календарь")
        acl = Rules(self.db)
        existing = acl.outgoing_for(self.user)
        item = acl.request(owner_id, self.user)
        if item not in existing:
            enqueue(
                self.db,
                "notifications",
                "add_notice",
                owner_id,
                {
                    "kind": "calendar_request",
                    "payload": {
                        "id": item["id"],
                        "requester": self.user,
                        "text": f"{self.user} просит доступ к календарю",
                    },
                },
            )
        return item

    def grant_calendar_access(self, viewer_id: str, days: int | None = None):
        return Rules(self.db).grant(self.user, viewer_id=viewer_id, days=days)

    def deny_calendar_access(self, requester_id: str):
        Rules(self.db).deny(self.user, requester_id)
        return {"ok": True}

    def revoke_calendar_access(self, viewer_id: str):
        Rules(self.db).revoke(self.user, viewer_id=viewer_id)
        return {"ok": True}
