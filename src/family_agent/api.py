from __future__ import annotations

import asyncio
import json
from pathlib import Path

from fastapi import FastAPI, Form, HTTPException, Request, Response, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, StreamingResponse
from itsdangerous import BadSignature, URLSafeSerializer
from pydantic import BaseModel, Field

from family_agent.agents import (
    builtins,
    parse_frontmatter,
    render_markdown,
    spec_from_mapping,
)
from family_agent.llm import ModelUnavailable
from family_agent.runtime import AgentRuntime
from family_agent.subtasks import suggest_subtasks
from family_agent.tools import ToolError

COOKIE = "family_session"


class LoginBody(BaseModel):
    member_id: str
    pin: str


class ChatBody(BaseModel):
    text: str
    chat_id: str | None = None
    agent_id: str | None = None
    web_search: bool | None = None
    session_id: str | None = None


class RunControl(BaseModel):
    prompt: str | None = Field(default=None, min_length=1, max_length=4000)


class FolderBody(BaseModel):
    name: str = Field(min_length=1, max_length=80)


class DeleteChatsBody(BaseModel):
    ids: list[str] = Field(min_length=1)


class ChatPatchBody(BaseModel):
    folder_id: str | None = None
    model: str | None = Field(default=None, max_length=320)
    web_search: bool | None = None


class ChatCreateBody(BaseModel):
    folder_id: str = ""
    title: str | None = None
    agent_id: str | None = None


class AgentSource(BaseModel):
    source: str = Field(max_length=64000)


class AgentBody(BaseModel):
    id: str | None = None
    description: str | None = None
    mode: str | None = None
    system: str | None = None
    skills: list[str] | None = None
    mcp: list[str] | None = None
    tools: list[str] | None = None
    color: str | None = None
    scope: str | None = None
    model: str | None = None
    steps: int | None = Field(default=None, ge=1, le=64)
    permissions: list[dict[str, str]] | None = None


class AgentSelectBody(BaseModel):
    chat_id: str | None = None
    agent_id: str


class EventBody(BaseModel):
    title: str | None = None
    date: str | None = None
    time: str | None = None
    scope: str | None = None
    reminder: str | None = None
    participants: list[str] | None = None


class HitlBody(BaseModel):
    approved: bool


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


def create_app(runtime: AgentRuntime) -> FastAPI:
    app = FastAPI(title="Family Agent")
    signer = URLSafeSerializer(runtime.settings.session_secret, salt="family-agent")
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    def current_member(request: Request) -> str:
        token = request.cookies.get(COOKIE)
        if not token:
            raise HTTPException(401, "Нужен вход")
        try:
            data = signer.loads(token)
        except BadSignature as exc:
            raise HTTPException(401, "Сессия недействительна") from exc
        return data["member_id"]

    from .config_files import install as install_config_files
    from .extensions import install
    from .providers import install as install_providers
    from .providers import validate_selection
    from .workspace import install as install_workspace

    install_providers(app, runtime, current_member)
    install_workspace(app, runtime, current_member)
    install_config_files(app, runtime, current_member)

    install(app, runtime, current_member)

    @app.get("/api/health")
    def health():
        return {"ok": True}

    @app.get("/api/members")
    def members():
        return [
            {"id": m.id, "name": m.name, "role": m.role}
            for m in runtime.identity.family.members
        ]

    @app.post("/api/login")
    def login(body: LoginBody, response: Response):
        try:
            member = runtime.identity.authenticate_web(body.member_id, body.pin)
        except (KeyError, PermissionError) as exc:
            raise HTTPException(403, str(exc)) from exc
        token = signer.dumps({"member_id": member.id})
        response.set_cookie(COOKIE, token, httponly=True, samesite="lax")
        return {"id": member.id, "name": member.name}

    @app.post("/api/logout")
    def logout(response: Response):
        response.delete_cookie(COOKIE)
        return {"ok": True}

    @app.get("/api/me")
    def me(request: Request):
        member_id = current_member(request)
        member = runtime.identity.family.by_id(member_id)
        return {
            "id": member.id,
            "name": member.name,
            "morning_digest_time": member.morning_digest_time,
            "pending_digest": member.pending_digest,
        }

    @app.get("/api/agents")
    def list_agents(request: Request):
        member_id = current_member(request)
        selected = runtime.sessions.selected_agent(member_id)
        items = []
        for agent_id, spec in runtime.capabilities.agents_for(member_id).items():
            if spec.hidden:
                continue
            item = spec.as_dict()
            item.pop("path", None)
            item["source"] = render_markdown(spec)
            item["id"] = agent_id
            item["selected"] = agent_id == selected
            items.append(item)
        skills = runtime.capabilities.skills_for(member_id)
        servers = set(runtime.capabilities.mcp_servers_for(member_id))
        if runtime.distributed:
            from .services.client import GROUPS

            servers.update("system:" + name for name in GROUPS)
        return {
            "selected": selected,
            "model": runtime.settings.openai_model,
            "presets": {k: v.as_dict() for k,v in builtins().items()},
            "default_agent": runtime.capabilities.default_agent_id(member_id),
            "agents": items,
            "skills": sorted({skill.id for skill in skills.values()}),
            "mcp": sorted(servers),
            "tools": runtime.tools.names([]),
        }

    @app.post("/api/agents/{agent_id}/preview")
    def preview_agent(agent_id: str, body: AgentSource, request: Request):
        member_id = current_member(request)
        try:
            meta, prompt = parse_frontmatter(body.source)
            return spec_from_mapping(agent_id, {**meta, "system": prompt}, member_id).as_dict()
        except (ValueError, TypeError) as exc:
            raise HTTPException(400, "Проверьте YAML и правила доступа") from exc

    @app.post("/api/agents")
    def add_agent(body: AgentBody, request: Request):
        member_id = current_member(request)
        try:
            message = runtime.tools.tool_add_agent(
                member_id,
                {
                    "id": body.id,
                    **body.model_dump(include={"steps", "model", "permissions"}, exclude_none=True),
                    "description": body.description or body.id,
                    "mode": body.mode or "primary",
                    "system": body.system or body.description or body.id,
                    "skills": body.skills or [],
                    "mcp": body.mcp or [],
                    "tools": body.tools or [],
                    "color": body.color or "#2f5d50",
                    "scope": body.scope or "personal",
                },
            )
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        return {"ok": True, "message": message}

    @app.patch("/api/agents/{agent_id}")
    def patch_agent(agent_id: str, body: AgentBody, request: Request):
        member_id = current_member(request)
        try:
            message = runtime.tools.tool_update_agent(
                member_id,
                agent_id,
                {
                    **body.model_dump(include={"steps", "model", "permissions"}, exclude_none=True),
                    "description": body.description,
                    "mode": body.mode,
                    "system": body.system,
                    **body.model_dump(include={"skills","mcp","tools"}, exclude_none=True),
                    "color": body.color,
                    "scope": body.scope,
                },
            )
        except (ValueError, ToolError) as exc:
            raise HTTPException(400, str(exc)) from exc
        return {"ok": True, "message": message}

    @app.post("/api/agents/select")
    def select_agent(body: AgentSelectBody, request: Request):
        member_id = current_member(request)
        try:
            chat_id = runtime.sessions.ensure_chat(member_id, body.chat_id)
            chat = runtime.switch_agent(member_id, chat_id, body.agent_id)
        except (ValueError, KeyError) as exc:
            raise HTTPException(400, str(exc)) from exc
        return {"agent_id": chat["agent_id"], "chat": chat}

    @app.get("/api/chat-folders")
    def list_folders(request: Request):
        return runtime.sessions.list_folders(current_member(request))

    @app.post("/api/chat-folders")
    def create_folder(body: FolderBody, request: Request):
        try:
            return runtime.sessions.save_folder(current_member(request), body.name)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc

    @app.patch("/api/chat-folders/{folder_id}")
    def rename_folder(folder_id: str, body: FolderBody, request: Request):
        try:
            return runtime.sessions.save_folder(current_member(request), body.name, folder_id)
        except KeyError as exc:
            raise HTTPException(404, exc.args[0]) from exc
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc

    @app.delete("/api/chat-folders/{folder_id}")
    def delete_folder(folder_id: str, request: Request):
        try:
            runtime.sessions.delete_folder(current_member(request), folder_id)
        except KeyError as exc:
            raise HTTPException(404, exc.args[0]) from exc
        return {"ok": True}

    def remove_chats(request, ids):
        try:
            runtime.sessions.delete_chats(current_member(request), ids)
        except KeyError as exc:
            raise HTTPException(404, exc.args[0]) from exc
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc
        return {"ok": True}

    @app.delete("/api/chats/{chat_id}")
    def delete_chat(chat_id: str, request: Request):
        return remove_chats(request, [chat_id])

    @app.post("/api/chats/delete")
    def delete_chats(body: DeleteChatsBody, request: Request):
        return remove_chats(request, body.ids)

    @app.get("/api/chats")
    def list_chats(request: Request):
        member_id = current_member(request)
        return runtime.sessions.list_chats(member_id) or [
            runtime.sessions.create_chat(member_id, agent_id=runtime.capabilities.default_agent_id(member_id))
        ]

    @app.post("/api/chats")
    def create_chat(body: ChatCreateBody, request: Request):
        member_id = current_member(request)
        agent_id = body.agent_id or runtime.capabilities.default_agent_id(member_id)
        if agent_id == "family":
            agent_id = "general"
        spec = runtime.capabilities.agents_for(member_id).get(agent_id)
        if not spec or spec.hidden or spec.mode == "subagent":
            raise HTTPException(400, "Этого агента нельзя выбрать основным")
        try:
            chat = runtime.sessions.create_chat(member_id, body.title or "Новый чат", agent_id, body.folder_id)
        except KeyError as exc:
            raise HTTPException(404, exc.args[0]) from exc
        runtime.sessions.select_agent(member_id, agent_id)
        return chat

    @app.get("/api/chats/{chat_id}/runs")
    def runs(chat_id: str, request: Request):
        member = current_member(request)
        return runtime.runs.list(member, chat_id)

    @app.post("/api/chats/{chat_id}/runs/{run_id}")
    def control(chat_id: str, run_id: str, body: RunControl, request: Request):
        try:
            runtime.runs.control(current_member(request), chat_id, run_id, body.prompt)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        except KeyError as exc:
            raise HTTPException(404, str(exc)) from exc
        return {"ok": True}

    @app.patch("/api/chats/{chat_id}")
    def patch_chat(chat_id: str, body: ChatPatchBody, request: Request):
        member_id = current_member(request)
        try:
            if body.model is not None:
                validate_selection(runtime.settings, member_id, body.model)
            if body.folder_id is not None:
                runtime.sessions.move_chat(member_id, chat_id, body.folder_id)
            if body.model is not None:
                runtime.sessions.set_model(member_id, chat_id, body.model)
            if body.web_search is None:
                return runtime.sessions.get_chat(member_id, chat_id)
            return runtime.sessions.set_web_search(member_id, chat_id, body.web_search)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        except KeyError as exc:
            raise HTTPException(404, str(exc)) from exc

    @app.get("/api/chats/{chat_id}")
    def get_chat(chat_id: str, request: Request):
        member_id = current_member(request)
        try:
            chat = runtime.sessions.get_chat(member_id, chat_id)
        except KeyError as exc:
            raise HTTPException(404, str(exc)) from exc
        return {
            **chat,
            "messages": runtime.sessions.history(member_id, 500, chat_id),
        }

    @app.get("/api/history")
    def history(request: Request, chat_id: str | None = None):
        member_id = current_member(request)
        try:
            return runtime.sessions.history(member_id, 500, chat_id)
        except KeyError as exc:
            raise HTTPException(404, str(exc)) from exc

    def reply_to_chat(body, member_id, on_delta=None, on_start=None):
        try:
            reply = runtime.reply(
                member_id,
                body.text,
                chat_id=body.chat_id,
                agent_id=body.agent_id,
                web_search=body.web_search,
                session_id=body.session_id,
                on_delta=on_delta,
                on_start=on_start,
            )
        except ModelUnavailable as exc:
            raise HTTPException(503, str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        except KeyError as exc:
            raise HTTPException(404, str(exc)) from exc
        chat_id = runtime.sessions.ensure_chat(member_id, body.chat_id)
        return {
            "text": reply.text,
            "files": reply.files,
            "notices": reply.notices,
            "hitl": reply.hitl,
            "chat_id": chat_id,
        }

    @app.post("/api/chat")
    def chat(body: ChatBody, request: Request):
        return reply_to_chat(body, current_member(request))

    @app.post("/api/chat/stream")
    async def stream_chat(body: ChatBody, request: Request):
        member_id = current_member(request)

        async def events():
            loop = asyncio.get_running_loop()
            queue = asyncio.Queue()

            def send(event):
                loop.call_soon_threadsafe(queue.put_nowait, event)

            def generate():
                try:
                    result = reply_to_chat(
                        body,
                        member_id,
                        lambda text: send({"type": "delta" if text else "reset", "text": text}),
                        lambda uid: send({"type": "run", "id": uid}),
                    )
                    send({"type": "done", **result})
                except HTTPException as exc:
                    send({"type": "error", "detail": exc.detail})
                except Exception:  # noqa: BLE001 - never expose provider exceptions to the browser
                    send(
                        {"type": "error", "detail": "Не удалось получить ответ агента"}
                    )

            # A disconnected browser must not interrupt a tool or replay the turn.
            worker = asyncio.create_task(asyncio.to_thread(generate))
            try:
                while True:
                    try:
                        event = await asyncio.wait_for(queue.get(), 15)
                    except TimeoutError:
                        yield "\n"
                        continue
                    yield json.dumps(event, ensure_ascii=False) + "\n"
                    if event["type"] in ("done", "error"):
                        break
            finally:
                await asyncio.shield(worker)

        return StreamingResponse(
            events(),
            media_type="application/x-ndjson",
            headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
        )

    @app.post("/api/upload")
    def upload(
        request: Request,
        file: UploadFile,
        path: str | None = Form(None),
        personal: bool = Form(False),
        chat_id: str | None = Form(None),
    ):
        member_id = current_member(request)
        if chat_id:
            runtime.sessions.get_chat(member_id, chat_id)
        data = file.file.read(runtime.settings.max_upload_bytes + 1)
        if runtime.distributed:
            from uuid import uuid4

            from .services.uploads import upload as store_upload

            return store_upload(
                runtime,
                member_id,
                request.headers.get("idempotency-key") or uuid4().hex,
                chat_id,
                file.filename or "file.bin",
                data,
                path,
                personal,
            )
        virtual = runtime.fs.save_upload(
            member_id, file.filename or "file.bin", data, dest_virtual=path, personal=personal
        )
        try:
            reply = runtime.reply(member_id, f"Я загрузил файл {virtual}", chat_id=chat_id)
        except KeyError as exc:
            raise HTTPException(404, str(exc)) from exc
        return {
            "path": virtual,
            "text": reply.text,
            "files": reply.files,
            "chat_id": runtime.sessions.ensure_chat(member_id, chat_id),
        }

    @app.get("/api/files/{file_id}")
    def download(file_id: str, request: Request):
        member_id = current_member(request)
        item = runtime.sessions.get_pending_file(file_id)
        if not item or item["member_id"] != member_id:
            raise HTTPException(404, "Файл не найден")
        path = Path(item["path"])
        runtime.fs.assert_allowed(member_id, path)
        return FileResponse(path, filename=item["filename"])

    @app.get("/api/hitl")
    def hitl_list(request: Request):
        member_id = current_member(request)
        return runtime.hitl.pending_for(member_id)

    @app.post("/api/hitl/{item_id}")
    def hitl_resolve(item_id: str, body: HitlBody, request: Request):
        member_id = current_member(request)
        return runtime.resolve_hitl(item_id, member_id, body.approved)

    @app.get("/api/calendar-requests")
    def calendar_requests(request: Request):
        member_id = current_member(request)
        return runtime.calendar_acl.pending_for(member_id)

    @app.post("/api/calendar-requests/{requester_id}")
    def calendar_decide(requester_id: str, body: HitlBody, request: Request):
        member_id = current_member(request)
        if body.approved:
            runtime.calendar_acl.grant(member_id, viewer_id=requester_id)
        else:
            runtime.calendar_acl.deny(member_id, requester_id)
        return {"ok": True}

    @app.get("/api/calendar")
    def list_calendar(request: Request, month: str | None = None, owner: str | None = None):
        member_id = current_member(request)
        owner_id = owner if owner and owner != member_id else None
        try:
            return runtime.calendar.list_events(member_id, owner_id=owner_id, month=month)
        except PermissionError as exc:
            raise HTTPException(403, str(exc)) from exc

    @app.post("/api/calendar")
    def add_calendar_event(body: EventBody, request: Request):
        member_id = current_member(request)
        if not body.title or not body.date:
            raise HTTPException(400, "Нужны название и дата")
        return runtime.calendar.add_event(
            member_id,
            title=body.title,
            date=body.date,
            time=body.time or "",
            participants=body.participants or [],
            reminder=body.reminder or "",
            scope=body.scope or "family",
        )

    @app.patch("/api/calendar/{event_id}")
    def patch_calendar_event(event_id: str, body: EventBody, request: Request):
        member_id = current_member(request)
        try:
            return runtime.calendar.update_event(
                member_id,
                event_id=event_id,
                title=body.title,
                date=body.date,
                time=body.time,
                reminder=body.reminder,
            )
        except KeyError as exc:
            raise HTTPException(404, str(exc)) from exc

    @app.delete("/api/calendar/{event_id}")
    def delete_calendar_event(event_id: str, request: Request):
        member_id = current_member(request)
        try:
            runtime.calendar.delete_event(member_id, event_id)
        except KeyError as exc:
            raise HTTPException(404, str(exc)) from exc
        return {"ok": True}

    @app.get("/api/calendar-access")
    def calendar_access(request: Request):
        member_id = current_member(request)
        viewable = []
        for member in runtime.identity.family.members:
            if member.id == member_id:
                continue
            viewable.append(
                {
                    "id": member.id,
                    "name": member.name,
                    "allowed": runtime.calendar_acl.can_view(member.id, member_id),
                    "pending": any(
                        item.get("owner") == member.id
                        for item in runtime.calendar_acl.outgoing_for(member_id)
                    ),
                }
            )
        return {
            "viewable": viewable,
            "grants": runtime.calendar_acl.grants_of(member_id),
        }

    @app.post("/api/calendar-access/{owner_id}")
    def request_calendar_access(owner_id: str, request: Request):
        member_id = current_member(request)
        if owner_id == member_id:
            raise HTTPException(400, "Это ваш календарь")
        try:
            runtime.identity.family.by_id(owner_id)
        except KeyError as exc:
            raise HTTPException(404, "Человек не найден") from exc
        item = runtime.calendar_acl.request(owner_id, member_id)
        if runtime.distributed:
            return item
        requester = runtime.identity.family.by_id(member_id)
        runtime._notify(
            owner_id,
            "calendar_request",
            {
                "id": item["id"],
                "text": f"{requester.name} просит посмотреть твой календарь. Разрешить только просмотр?",
                "requester": member_id,
            },
        )
        return item

    @app.post("/api/calendar-access/{viewer_id}/revoke")
    def revoke_calendar_access(viewer_id: str, request: Request):
        member_id = current_member(request)
        runtime.calendar_acl.revoke(member_id, viewer_id=viewer_id)
        return {"ok": True}

    @app.get("/api/tasks")
    def list_tasks(request: Request, mine: bool = False):
        member_id = current_member(request)
        return runtime.tasks.list_tasks(member_id, mine=mine)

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

    @app.get("/api/notices")
    def notices(request: Request):
        member_id = current_member(request)
        return runtime.sessions.pop_notices(member_id)

    return app
