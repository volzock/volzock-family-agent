from __future__ import annotations

from family_agent.calendar.acl import CalendarAcl
from family_agent.storage.markdown_ops import (
    CalendarEvent,
    new_id,
    parse_events,
    render_events,
)
from family_agent.storage.memory import MemoryStore


class CalendarStore:
    def __init__(self, memory: MemoryStore, acl: CalendarAcl):
        self.memory = memory
        self.acl = acl

    def family_path(self) -> str:
        return "family/calendar.md"

    def personal_path(self, member_id: str) -> str:
        return f"people/{member_id}/calendar.md"

    def _load(self, member_id: str, path: str) -> list[CalendarEvent]:
        return parse_events(self.memory.read(member_id, path))

    def _save(self, member_id: str, path: str, title: str, events: list[CalendarEvent]) -> None:
        self.memory.write(member_id, path, render_events(title, events))

    def list_events(
        self,
        member_id: str,
        date: str | None = None,
        owner_id: str | None = None,
        month: str | None = None,
    ) -> list[dict]:
        events: list[CalendarEvent] = []
        if owner_id and owner_id != member_id:
            if not self.acl.can_view(owner_id, member_id):
                raise PermissionError("Нет права смотреть этот календарь")
            events.extend(self._load(member_id, self.personal_path(owner_id)))
        else:
            events.extend(self._load(member_id, self.family_path()))
            events.extend(self._load(member_id, self.personal_path(member_id)))
        result = []
        for event in events:
            if date and event.date != date:
                continue
            if month and not event.date.startswith(month):
                continue
            item = event.__dict__.copy()
            item["owner"] = owner_id or (member_id if event.scope == "personal" else "family")
            item["editable"] = not owner_id or owner_id == member_id
            result.append(item)
        result.sort(key=lambda item: (item["date"], item.get("time") or ""))
        return result

    def add_event(
        self,
        member_id: str,
        title: str,
        date: str,
        time: str = "",
        participants: list[str] | None = None,
        reminder: str = "",
        scope: str = "family",
        owner_id: str | None = None,
    ) -> dict:
        if owner_id and owner_id != member_id:
            raise PermissionError("Нельзя редактировать чужой календарь")
        scope = "personal" if scope == "personal" else "family"
        path = self.personal_path(member_id) if scope == "personal" else self.family_path()
        heading = "Личный календарь" if scope == "personal" else "Семейный календарь"
        events = self._load(member_id, path)
        event = CalendarEvent(
            id=new_id("evt"),
            date=date,
            time=time,
            title=title,
            participants=participants or [],
            reminder=reminder,
            scope=scope,
        )
        events.append(event)
        self._save(member_id, path, heading, events)
        return event.__dict__

    def update_event(self, member_id: str, event_id: str, **fields) -> dict:
        for path, heading in (
            (self.family_path(), "Семейный календарь"),
            (self.personal_path(member_id), "Личный календарь"),
        ):
            events = self._load(member_id, path)
            for event in events:
                if event.id == event_id:
                    for key, value in fields.items():
                        if value is not None and hasattr(event, key):
                            setattr(event, key, value)
                    self._save(member_id, path, heading, events)
                    return event.__dict__
        raise KeyError("Событие не найдено или принадлежит чужому календарю")

    def delete_event(self, member_id: str, event_id: str) -> None:
        for path, heading in (
            (self.family_path(), "Семейный календарь"),
            (self.personal_path(member_id), "Личный календарь"),
        ):
            events = self._load(member_id, path)
            kept = [e for e in events if e.id != event_id]
            if len(kept) != len(events):
                self._save(member_id, path, heading, kept)
                return
        raise KeyError("Событие не найдено или принадлежит чужому календарю")
