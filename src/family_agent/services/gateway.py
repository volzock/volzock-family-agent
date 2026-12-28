"""Public REST facade. Never forward caller-supplied internal credentials."""

import base64
import os

import httpx
from fastapi import FastAPI, HTTPException, Request, Response, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, StreamingResponse
from itsdangerous import BadSignature, URLSafeSerializer
from opentelemetry.propagate import inject
from pydantic import BaseModel
from starlette.concurrency import run_in_threadpool

from family_agent.api import COOKIE, LoginBody

from .accounts import AccessChange, Account, AccountEdit, PersonalEdit
from .client import rpc, url
from .lists import Conflict


class ListBody(BaseModel, extra="forbid"):
    title: str
    scope: str = "personal"


class Rename(BaseModel):
    title: str
    version: int


class Change(BaseModel, extra="forbid"):
    version: int
    text: str | None = None
    done: bool | None = None
    position: int | None = None


def errors(app):
    async def handler(request, exc):
        return JSONResponse(
            {"detail": str(exc)},
            status_code={KeyError: 404, PermissionError: 403, Conflict: 409}.get(
                type(exc), 400
            ),
        )

    for exc in (KeyError, ValueError, PermissionError):
        app.add_exception_handler(exc, handler)

    @app.exception_handler(httpx.HTTPError)
    async def offline(request, exc):
        return JSONResponse({"detail": "Сервис временно недоступен"}, status_code=503)


def application():
    app = FastAPI()
    errors(app)

    @app.exception_handler(RequestValidationError)
    async def invalid_input(request, exc):
        # Validation errors can include the submitted PIN.
        return JSONResponse({"detail": "Проверьте значения полей"}, status_code=422)

    signer = URLSafeSerializer(os.environ["SESSION_SECRET"], salt="family-agent")

    def cookie(response, user, version):
        response.set_cookie(
            COOKIE,
            signer.dumps({"member_id": user, "version": version}),
            httponly=True,
            samesite="lax",
        )

    @app.middleware("http")
    async def authorize(request, call_next):
        path = request.url.path.rstrip("/")
        public = path in ("/api/health", "/api/login", "/api/logout", "/api/members")
        request.state.profile = None
        if not public or path == "/api/members" and COOKIE in request.cookies:
            try:
                session = signer.loads(request.cookies.get(COOKIE, ""))
                request.state.profile = await run_in_threadpool(
                    rpc,
                    "identity",
                    "get_session",
                    session["member_id"],
                    version=session.get("version", 0),
                )
            except (BadSignature, PermissionError, KeyError):
                if not public:
                    response = JSONResponse(
                        {"detail": "Войдите снова"}, status_code=401
                    )
                    response.delete_cookie(COOKIE)
                    return response
            except httpx.HTTPError:
                return JSONResponse(
                    {"detail": "Профили временно недоступны"}, status_code=503
                )
        return await call_next(request)

    def current(request):
        if request.state.profile is None:
            raise HTTPException(401, "Нужен вход")
        return request.state.profile["id"]

    @app.post("/api/login")
    def login(body: LoginBody, response: Response):
        auth = rpc("identity", "login", body.member_id, pin=body.pin)
        member = rpc("identity", "get_session", body.member_id, version=auth["version"])
        cookie(response, member["id"], auth["version"])
        return {"id": member["id"], "name": member["name"]}

    @app.post("/api/logout")
    def logout(response: Response):
        response.delete_cookie(COOKIE)
        return {"ok": True}

    @app.get("/api/members")
    def members(request: Request):
        try:
            current(request)
            keys = ("id", "name", "role", "avatar")
        except HTTPException:
            keys = ("id", "name", "role")
        return [{k: m[k] for k in keys} for m in rpc("identity", "members")]

    @app.get("/api/me")
    def me(request: Request):
        return {**request.state.profile, "services": True}

    @app.patch("/api/me")
    def edit_self(request: Request, response: Response, body: PersonalEdit):
        user = current(request)
        updated = rpc("identity", "edit_self", user, form=body.model_dump())
        cookie(response, user, updated["version"])
        return {**updated["profile"], "services": True}

    @app.get("/api/admin/users")
    def users(request: Request):
        return rpc("identity", "list_accounts", current(request))

    @app.post("/api/admin/users", status_code=201)
    def create_user(request: Request, body: Account):
        return rpc(
            "identity", "create_account", current(request), form=body.model_dump()
        )

    @app.patch("/api/admin/users/{member_id}")
    def edit_user(request: Request, member_id: str, body: AccountEdit):
        return rpc(
            "identity",
            "edit_account",
            current(request),
            member_id=member_id,
            form=body.model_dump(),
        )

    @app.patch("/api/admin/users/{member_id}/access")
    def access(request: Request, member_id: str, body: AccessChange):
        return rpc(
            "identity",
            "change_access",
            current(request),
            member_id=member_id,
            form=body.model_dump(),
        )

    @app.delete("/api/admin/users/{member_id}")
    def delete_user(request: Request, member_id: str, revision: int):
        return rpc(
            "identity",
            "delete_account",
            current(request),
            member_id=member_id,
            revision=revision,
        )

    @app.post("/api/me/avatar")
    def replace(request: Request, file: UploadFile):
        user = current(request)
        data = file.file.read(5 * 1024**2 + 1)
        if len(data) > 5 * 1024**2:
            raise HTTPException(413, "Размер файла до 5 МБ")
        return rpc(
            "identity", "replace_avatar", user, data=base64.b64encode(data).decode()
        )

    @app.get("/api/avatars/{member_id}")
    def avatar(request: Request, member_id: str):
        data = rpc("identity", "avatar", current(request), member_id=member_id)
        return Response(
            base64.b64decode(data["data"]),
            media_type="image/jpeg",
            headers={"Cache-Control": "private, no-store"},
        )

    @app.get("/api/planner/export")
    def export(request: Request):
        import io
        import zipfile

        data = io.BytesIO()
        documents = rpc("planner", "export_markdown", current(request))
        with zipfile.ZipFile(data, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            for name, text in documents.items():
                archive.writestr(name, text)
        return Response(
            data.getvalue(),
            media_type="application/zip",
            headers={
                "Cache-Control": "private, no-store",
                "Content-Disposition": "attachment; filename=planner.zip",
            },
        )

    @app.get("/api/notifications")
    def notifications(request: Request):
        return rpc("notifications", "list_notifications", current(request))

    @app.post("/api/notifications/{notice_id}/read")
    def mark_read(request: Request, notice_id: int):
        return rpc(
            "notifications",
            "mark_notification_read",
            current(request),
            notice_id=notice_id,
        )

    @app.get("/api/lists")
    def lists(request: Request):
        return rpc("lists", "list_lists", current(request))

    @app.post("/api/lists")
    def create(request: Request, body: ListBody):
        return rpc("lists", "create_list", current(request), **body.model_dump())

    @app.get("/api/lists/{list_id}")
    def get(request: Request, list_id: str):
        return rpc("lists", "get_list", current(request), list_id=list_id)

    @app.patch("/api/lists/{list_id}")
    def rename(request: Request, list_id: str, body: Rename):
        return rpc(
            "lists",
            "rename_list",
            current(request),
            list_id=list_id,
            **body.model_dump(),
        )

    @app.delete("/api/lists/{list_id}")
    def delete(request: Request, list_id: str, version: int):
        return rpc(
            "lists", "delete_list", current(request), list_id=list_id, version=version
        )

    @app.post("/api/lists/{list_id}/items")
    def add(request: Request, list_id: str, body: Change):
        return rpc(
            "lists",
            "add_item",
            current(request),
            list_id=list_id,
            **body.model_dump(exclude_none=True),
        )

    @app.patch("/api/lists/{list_id}/items/{item_id}")
    def patch(request: Request, list_id: str, item_id: str, body: Change):
        fields = body.model_dump(exclude_none=True, exclude={"version"})
        if len(fields) != 1:
            raise ValueError("Укажите одно изменение")
        action = {
            "text": "update_item",
            "done": "set_item_done",
            "position": "move_item",
        }[next(iter(fields))]
        return rpc(
            "lists",
            action,
            current(request),
            list_id=list_id,
            item_id=item_id,
            version=body.version,
            **fields,
        )

    @app.delete("/api/lists/{list_id}/items/{item_id}")
    def remove(request: Request, list_id: str, item_id: str, version: int):
        return rpc(
            "lists",
            "remove_item",
            current(request),
            list_id=list_id,
            item_id=item_id,
            version=version,
        )

    # Reuse the same REST contracts in both deployment modes.
    from types import SimpleNamespace

    from family_agent.api import create_app

    from .client import RemotePlanner
    from .profiles import RemoteIdentity

    class Directory:
        @property
        def family(self):
            return RemoteIdentity().family

    planner = RemotePlanner()
    facade = SimpleNamespace(
        identity=Directory(),
        tasks=planner,
        calendar=planner,
        calendar_acl=planner,
        settings=SimpleNamespace(session_secret=os.environ["SESSION_SECRET"]),
        distributed=True,
    )
    for route in create_app(facade).routes:
        if (
            route.path.startswith(("/api/tasks", "/api/epics", "/api/calendar"))
            and route.path != "/api/tasks/suggest-subtasks"
        ):
            app.router.routes.append(route)

    @app.api_route("/api/{path:path}", methods=["GET", "POST", "PATCH", "DELETE"])
    async def proxy(request: Request, path: str):
        if path != "health":
            current(request)
        if ".." in path or "%" in path or "\\" in path:
            raise HTTPException(400, "Недопустимый путь")
        headers = {
            k: v
            for k, v in request.headers.items()
            if k in ("content-type", "cookie", "idempotency-key")
        }
        inject(headers)
        if path == "chat/stream" and request.method == "POST":
            body = await request.body()
            client = httpx.AsyncClient(timeout=360, trust_env=False)
            try:
                upstream = await client.send(
                    client.build_request(
                        "POST",
                        url("agent") + "/api/chat/stream",
                        headers=headers,
                        content=body,
                    ),
                    stream=True,
                )
            except BaseException:
                await client.aclose()
                raise

            async def chunks():
                try:
                    async for chunk in upstream.aiter_bytes():
                        yield chunk
                finally:
                    await upstream.aclose()
                    await client.aclose()

            return StreamingResponse(
                chunks(),
                status_code=upstream.status_code,
                media_type=upstream.headers.get("content-type"),
                headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
            )
        async with httpx.AsyncClient(timeout=360, trust_env=False) as client:
            response = await client.request(
                request.method,
                url("agent") + "/api/" + path,
                params=request.query_params,
                headers=headers,
                content=await request.body(),
            )
        return Response(
            response.content,
            response.status_code,
            headers={
                k: v
                for k, v in response.headers.items()
                if k
                in (
                    "content-type",
                    "set-cookie",
                    "content-disposition",
                    "cache-control",
                )
            },
        )

    return app
