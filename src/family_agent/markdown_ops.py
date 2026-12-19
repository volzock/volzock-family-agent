from __future__ import annotations

import re
import uuid
from dataclasses import dataclass, field


CHECKBOX = re.compile(r"^- \[([ xX])\] (.+)$")


def parse_checklist(text: str) -> list[dict]:
    items = []
    for line in text.splitlines():
        match = CHECKBOX.match(line.strip())
        if match:
            items.append({"done": match.group(1).lower() == "x", "text": match.group(2).strip()})
    return items


def render_checklist(title: str, items: list[dict]) -> str:
    lines = [f"# {title}", ""]
    for item in items:
        mark = "x" if item.get("done") else " "
        lines.append(f"- [{mark}] {item['text']}")
    lines.append("")
    return "\n".join(lines)


@dataclass
class CalendarEvent:
    id: str
    date: str
    time: str = ""
    title: str = ""
    participants: list[str] = field(default_factory=list)
    reminder: str = ""
    scope: str = "family"


EVENT_HEADER = re.compile(r"^## \[([^\]]+)\]\s+(\d{4}-\d{2}-\d{2})(?:\s+(\d{2}:\d{2}))?\s*$")


def parse_events(text: str) -> list[CalendarEvent]:
    events: list[CalendarEvent] = []
    current: CalendarEvent | None = None
    for raw in text.splitlines():
        line = raw.rstrip()
        header = EVENT_HEADER.match(line)
        if header:
            if current:
                events.append(current)
            current = CalendarEvent(
                id=header.group(1),
                date=header.group(2),
                time=header.group(3) or "",
            )
            continue
        if current is None:
            continue
        if line.startswith("title:"):
            current.title = line.split(":", 1)[1].strip()
        elif line.startswith("participants:"):
            value = line.split(":", 1)[1].strip()
            current.participants = [p.strip() for p in value.split(",") if p.strip()]
        elif line.startswith("reminder:"):
            current.reminder = line.split(":", 1)[1].strip()
        elif line.startswith("scope:"):
            current.scope = line.split(":", 1)[1].strip() or current.scope
        elif line.startswith("## "):
            events.append(current)
            current = None
    if current:
        events.append(current)
    return events


def render_events(title: str, events: list[CalendarEvent]) -> str:
    lines = [f"# {title}", ""]
    for event in events:
        stamp = f"{event.date} {event.time}".strip()
        lines.append(f"## [{event.id}] {stamp}")
        lines.append(f"title: {event.title}")
        lines.append(f"participants: {', '.join(event.participants)}")
        lines.append(f"reminder: {event.reminder}")
        lines.append(f"scope: {event.scope}")
        lines.append("")
    return "\n".join(lines)


@dataclass
class Task:
    id: str
    title: str
    status: str = "todo"
    assignee: str = ""
    due: str = ""
    start: str = ""
    end: str = ""
    author: str = ""
    note: str = ""
    scope: str = "family"
    epic: str = ""
    subtasks: list[dict] = field(default_factory=list)


TASK_HEADER = re.compile(r"^## \[([^\]]+)\]\s+(.+)$")


def parse_tasks(text: str) -> list[Task]:
    tasks: list[Task] = []
    current: Task | None = None
    section = ""
    for raw in text.splitlines():
        line = raw.rstrip()
        header = TASK_HEADER.match(line)
        if header:
            if current:
                tasks.append(current)
            section = ""
            current = Task(id=header.group(1), title=header.group(2).strip())
            continue
        if current is None:
            continue
        if section == "note" and raw.startswith("  "):
            current.note += "\n" + raw[2:]
            continue
        if section == "subtasks" and CHECKBOX.match(line):
            current.subtasks.extend(parse_checklist(line))
            continue
        section = ""
        if line == "subtasks:":
            section = "subtasks"
        elif line.startswith("status:"):
            current.status = line.split(":", 1)[1].strip() or "todo"
        elif line.startswith("assignee:"):
            current.assignee = line.split(":", 1)[1].strip()
        elif line.startswith("due:"):
            current.due = line.split(":", 1)[1].strip()
        elif line.startswith("start:"):
            current.start = line.split(":", 1)[1].strip()
        elif line.startswith("end:"):
            current.end = line.split(":", 1)[1].strip()
        elif line.startswith("author:"):
            current.author = line.split(":", 1)[1].strip()
        elif line.startswith("note:"):
            section = "note"
            current.note = line.split(":", 1)[1].strip()
        elif line.startswith("scope:"):
            current.scope = line.split(":", 1)[1].strip() or current.scope
        elif line.startswith("epic:"):
            current.epic = line.split(":", 1)[1].strip()
    if current:
        tasks.append(current)
    return tasks


def render_tasks(title: str, tasks: list[Task]) -> str:
    lines = [f"# {title}", ""]
    for task in tasks:
        lines.append(f"## [{task.id}] {task.title}")
        lines.append(f"status: {task.status}")
        lines.append(f"assignee: {task.assignee}")
        lines.append(f"due: {task.due}")
        lines.append(f"start: {task.start}")
        lines.append(f"end: {task.end}")
        lines.append(f"author: {task.author}")
        lines.append("note: " + "\n  ".join(task.note.splitlines()))
        lines.append(f"scope: {task.scope}")
        lines.append(f"epic: {task.epic}")
        if task.subtasks:
            lines.append("subtasks:")
            for item in task.subtasks:
                mark = "x" if item["done"] else " "
                lines.append(f"- [{mark}] {item['text']}")
        lines.append("")
    return "\n".join(lines)


@dataclass
class Epic:
    id: str
    title: str
    status: str = "open"
    author: str = ""
    note: str = ""
    description: str = ""
    scope: str = "family"


def parse_epics(text: str) -> list[Epic]:
    epics: list[Epic] = []
    current: Epic | None = None
    for raw in text.splitlines():
        line = raw.rstrip()
        header = TASK_HEADER.match(line)
        if header:
            if current:
                epics.append(current)
            current = Epic(id=header.group(1), title=header.group(2).strip())
            continue
        if current is None:
            continue
        if line.startswith("status:"):
            current.status = line.split(":", 1)[1].strip() or "open"
        elif line.startswith("author:"):
            current.author = line.split(":", 1)[1].strip()
        elif line.startswith("note:"):
            current.note = line.split(":", 1)[1].strip()
        elif line.startswith("description:"):
            current.description = line.split(":", 1)[1].strip()
        elif line.startswith("scope:"):
            current.scope = line.split(":", 1)[1].strip() or current.scope
    if current:
        epics.append(current)
    return epics


def render_epics(title: str, epics: list[Epic]) -> str:
    lines = [f"# {title}", ""]
    for epic in epics:
        lines.append(f"## [{epic.id}] {epic.title}")
        lines.append(f"status: {epic.status}")
        lines.append(f"author: {epic.author}")
        lines.append(f"note: {epic.note}")
        lines.append(f"description: {epic.description}")
        lines.append(f"scope: {epic.scope}")
        lines.append("")
    return "\n".join(lines)


def new_id(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:8]}"
