from __future__ import annotations

from fastapi import FastAPI, HTTPException, Request
from pydantic import BaseModel, Field

from family_agent.tasks.subtasks import suggest_subtasks


class SubtaskBody(BaseModel):
    text: str
    done: bool = False


class SuggestionBody(BaseModel):
    title: str
    note: str = ""
    existing: list[str] = Field(default_factory=list)


class TaskBody(BaseModel):
    subtasks: list[SubtaskBody] | None = None
    title: str | None = None
    status: str | None = None
    assignee: str | None = None
    due: str | None = None
    start: str | None = None
    end: str | None = None
    note: str | None = None
    scope: str | None = None
    epic: str | None = None
    id: str | None = None


class EpicBody(BaseModel):
    title: str | None = None
    status: str | None = None
    note: str | None = None
    description: str | None = None
    scope: str | None = None


def install(app: FastAPI, runtime, current_member):
    @app.get("/api/tasks")
    def list_tasks(request: Request, mine: bool = False):
        member_id = current_member(request)
        return runtime.tasks.list_tasks(member_id, mine=mine)

    @app.post("/api/tasks")
    def add_task(body: TaskBody, request: Request):
        member_id = current_member(request)
        if not body.title:
            raise HTTPException(400, "Нужно название")
        try:
            return runtime.tasks.add_task(
                member_id,
                title=body.title,
                status=body.status or "todo",
                subtasks=[item.model_dump() for item in body.subtasks or []],
                scope=body.scope or "family",
                assignee=body.assignee or "",
                due=body.due or "",
                start=body.start or "",
                end=body.end or "",
                note=body.note or "",
                epic=body.epic or "",
            )
        except KeyError as exc:
            raise HTTPException(404, str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc

    @app.patch("/api/tasks/{task_id}")
    def patch_task(task_id: str, body: TaskBody, request: Request):
        member_id = current_member(request)
        try:
            return runtime.tasks.update_task(
                member_id,
                task_id=task_id,
                subtasks=[item.model_dump() for item in body.subtasks]
                if body.subtasks is not None
                else None,
                title=body.title,
                status=body.status,
                assignee=body.assignee,
                due=body.due,
                start=body.start,
                end=body.end,
                note=body.note,
                epic=body.epic,
            )
        except KeyError as exc:
            raise HTTPException(404, str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc

    @app.get("/api/epics")
    def list_epics(request: Request):
        member_id = current_member(request)
        return runtime.tasks.list_epics(member_id)

    @app.post("/api/epics")
    def add_epic(body: EpicBody, request: Request):
        member_id = current_member(request)
        if not body.title:
            raise HTTPException(400, "Нужно название")
        return runtime.tasks.add_epic(
            member_id,
            title=body.title,
            scope=body.scope or "family",
            note=body.note or "",
            description=body.description or "",
        )

    @app.patch("/api/epics/{epic_id}")
    def patch_epic(epic_id: str, body: EpicBody, request: Request):
        member_id = current_member(request)
        try:
            return runtime.tasks.update_epic(
                member_id,
                epic_id=epic_id,
                title=body.title,
                status=body.status,
                note=body.note,
                description=body.description,
            )
        except KeyError as exc:
            raise HTTPException(404, str(exc)) from exc


def install_suggestions(app: FastAPI, runtime, current_member):
    @app.post("/api/tasks/suggest-subtasks")
    def suggest(body: SuggestionBody, request: Request):
        current_member(request)
        if not body.title.strip():
            raise HTTPException(400, "Введите название задачи")
        try:
            items = suggest_subtasks(runtime.model, body.title, body.note, body.existing)
        except ValueError as exc:
            raise HTTPException(502, "Не удалось разобрать ответ модели. Попробуйте ещё раз.") from exc
        except Exception as exc:
            raise HTTPException(502, "Модель недоступна. Проверьте подключение и настройки модели.") from exc
        return {"suggestions": items}
