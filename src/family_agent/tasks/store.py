from __future__ import annotations

import re

from family_agent.storage.markdown_ops import (
    Epic,
    Task,
    new_id,
    parse_epics,
    parse_tasks,
    render_epics,
    render_tasks,
)
from family_agent.storage.memory import MemoryStore
from family_agent.tasks.subtasks import normalize_subtasks

TIME_RE = re.compile(r"^([01]?\d|2[0-3]):([0-5]\d)$")


def normalize_time(value: str) -> str:
    text = (value or "").strip()
    if not text:
        return ""
    match = TIME_RE.match(text)
    if not match:
        raise ValueError("Время нужно в виде ЧЧ:ММ")
    return f"{int(match.group(1)):02d}:{match.group(2)}"


def check_window(start: str, end: str) -> tuple[str, str]:
    start = normalize_time(start)
    end = normalize_time(end)
    if start and end and start > end:
        raise ValueError("Время начала должно быть раньше окончания")
    return start, end


class TaskStore:
    def __init__(self, memory: MemoryStore):
        self.memory = memory

    def family_path(self) -> str:
        return "family/tasks.md"

    def personal_path(self, member_id: str) -> str:
        return f"people/{member_id}/tasks.md"

    def family_epics_path(self) -> str:
        return "family/epics.md"

    def personal_epics_path(self, member_id: str) -> str:
        return f"people/{member_id}/epics.md"

    def list_epics(self, member_id: str, scope: str | None = None) -> list[dict]:
        epics: list[Epic] = []
        if scope in (None, "family"):
            epics.extend(parse_epics(self.memory.read(member_id, self.family_epics_path())))
        if scope in (None, "personal"):
            epics.extend(parse_epics(self.memory.read(member_id, self.personal_epics_path(member_id))))
        return [epic.__dict__ for epic in epics]

    def add_epic(
        self,
        member_id: str,
        title: str,
        scope: str = "family",
        note: str = "",
        description: str = "",
        status: str = "open",
    ) -> dict:
        scope = "personal" if scope == "personal" else "family"
        path = self.personal_epics_path(member_id) if scope == "personal" else self.family_epics_path()
        heading = "Личные эпики" if scope == "personal" else "Семейные эпики"
        epics = parse_epics(self.memory.read(member_id, path))
        epic = Epic(
            id=new_id("epc"),
            title=title,
            status=status if status in {"open", "done"} else "open",
            author=member_id,
            note=note,
            description=description,
            scope=scope,
        )
        epics.append(epic)
        self.memory.write(member_id, path, render_epics(heading, epics))
        return epic.__dict__

    def _locate_epic(self, member_id: str, epic_id: str) -> tuple[str, str, list[Epic], Epic]:
        for path, heading in (
            (self.family_epics_path(), "Семейные эпики"),
            (self.personal_epics_path(member_id), "Личные эпики"),
        ):
            epics = parse_epics(self.memory.read(member_id, path))
            for epic in epics:
                if epic.id == epic_id or epic.title == epic_id:
                    return path, heading, epics, epic
        raise KeyError("Эпик не найден")

    def update_epic(self, member_id: str, epic_id: str, **fields) -> dict:
        path, heading, epics, epic = self._locate_epic(member_id, epic_id)
        for key, value in fields.items():
            if value is not None and hasattr(epic, key):
                setattr(epic, key, value)
        if epic.status not in {"open", "done"}:
            epic.status = "open"
        self.memory.write(member_id, path, render_epics(heading, epics))
        return epic.__dict__

    def _resolve_epic(self, member_id: str, epic_ref: str, task_scope: str) -> str:
        if not epic_ref:
            return ""
        _, _, _, epic = self._locate_epic(member_id, epic_ref)
        if epic.scope != task_scope:
            raise ValueError("Эпик должен быть того же типа, что и задача")
        return epic.id

    def list_tasks(
        self,
        member_id: str,
        scope: str | None = None,
        mine: bool = False,
        status: str | None = None,
        epic: str | None = None,
    ) -> list[dict]:
        tasks: list[Task] = []
        if scope in (None, "family"):
            tasks.extend(parse_tasks(self.memory.read(member_id, self.family_path())))
        if scope in (None, "personal"):
            tasks.extend(parse_tasks(self.memory.read(member_id, self.personal_path(member_id))))
        result = []
        for task in tasks:
            if status and task.status != status:
                continue
            if epic is not None and task.epic != epic:
                continue
            if mine and task.assignee not in ("", member_id) and task.scope != "personal":
                continue
            result.append(task.__dict__)
        return result

    def add_task(
        self,
        member_id: str,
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
    ) -> dict:
        scope = "personal" if scope == "personal" else "family"
        path = self.personal_path(member_id) if scope == "personal" else self.family_path()
        heading = "Личные задачи" if scope == "personal" else "Семейные задачи"
        tasks = parse_tasks(self.memory.read(member_id, path))
        start, end = check_window(start, end)
        task = Task(
            id=new_id("tsk"),
            title=title,
            status=status if status in {"todo", "doing", "done"} else "todo",
            assignee=assignee,
            due=due,
            start=start,
            end=end,
            author=member_id,
            note=note,
            scope=scope,
            epic=self._resolve_epic(member_id, epic, scope),
            subtasks=normalize_subtasks(subtasks) if subtasks is not None else [],
        )
        tasks.append(task)
        self.memory.write(member_id, path, render_tasks(heading, tasks))
        return task.__dict__

    def _locate(self, member_id: str, task_id: str) -> tuple[str, str, list[Task], Task]:
        for path, heading in (
            (self.family_path(), "Семейные задачи"),
            (self.personal_path(member_id), "Личные задачи"),
        ):
            tasks = parse_tasks(self.memory.read(member_id, path))
            for task in tasks:
                if task.id == task_id:
                    return path, heading, tasks, task
        raise KeyError("Задача не найдена")

    def update_task(self, member_id: str, task_id: str, **fields) -> dict:
        path, heading, tasks, task = self._locate(member_id, task_id)
        if fields.get("subtasks") is not None:
            fields["subtasks"] = normalize_subtasks(fields["subtasks"])
        if "epic" in fields and fields["epic"] is not None:
            fields = {**fields, "epic": self._resolve_epic(member_id, str(fields["epic"]), task.scope)}
        start = fields["start"] if "start" in fields and fields["start"] is not None else task.start
        end = fields["end"] if "end" in fields and fields["end"] is not None else task.end
        if ("start" in fields and fields["start"] is not None) or ("end" in fields and fields["end"] is not None):
            start, end = check_window(str(start or ""), str(end or ""))
            fields = {**fields, "start": start, "end": end}
        for key, value in fields.items():
            if value is not None and hasattr(task, key):
                setattr(task, key, value)
        if task.status not in {"todo", "doing", "done"}:
            task.status = "todo"
        self.memory.write(member_id, path, render_tasks(heading, tasks))
        return task.__dict__

    def complete_task(self, member_id: str, task_id: str) -> dict:
        return self.update_task(member_id, task_id, status="done")
