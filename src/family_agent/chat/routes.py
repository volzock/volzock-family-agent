from __future__ import annotations

import asyncio
import json

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from family_agent.integrations.llm import ModelUnavailable
from family_agent.integrations.providers import validate_selection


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


def install(app: FastAPI, runtime, current_member):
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
