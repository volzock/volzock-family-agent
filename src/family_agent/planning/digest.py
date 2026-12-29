from __future__ import annotations

from datetime import date, datetime
from zoneinfo import ZoneInfo

from family_agent.calendar.store import CalendarStore
from family_agent.chat.identity import Member
from family_agent.config.settings import Settings
from family_agent.tasks.store import TaskStore


class DigestBuilder:
    def __init__(self, settings: Settings, calendar: CalendarStore, tasks: TaskStore):
        self.settings = settings
        self.calendar = calendar
        self.tasks = tasks

    def today(self) -> str:
        return datetime.now(ZoneInfo(self.settings.timezone)).date().isoformat()

    def build(self, member: Member) -> str:
        today = self.today()
        events = self.calendar.list_events(member.id, date=today)
        family_tasks = []
        personal_tasks = []
        for task in self.tasks.list_tasks(member.id):
            if task["status"] == "done":
                continue
            due = task.get("due") or ""
            overdue = bool(due and due < today)
            due_today = due == today
            if not (overdue or due_today):
                continue
            if task.get("scope") == "personal":
                personal_tasks.append(task)
            elif task.get("assignee") in ("", member.id):
                family_tasks.append(task)
        lines = [f"План на {today} для {member.name}:"]
        if events:
            lines.append("Календарь:")
            for event in events:
                stamp = f"{event.get('time') or ''} {event.get('title')}".strip()
                lines.append(f"- {stamp}")
        if family_tasks or personal_tasks:
            lines.append("Задачи:")
            for task in family_tasks + personal_tasks:
                mark = "просрочено" if task.get("due") and task["due"] < today else task.get("due")
                window = ""
                if task.get("start") or task.get("end"):
                    window = f", {task.get('start') or '…'}–{task.get('end') or '…'}"
                lines.append(f"- {task['title']} ({mark}{window})")
        if len(lines) == 1:
            lines.append("сегодня в календаре и задачах ничего нет")
        return "\n".join(lines)
