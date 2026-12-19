"""Authenticated private HTTP and Streamable HTTP MCP transports over the same operations."""

import inspect
import os
import threading
from contextlib import AsyncExitStack, asynccontextmanager

from fastapi import FastAPI, HTTPException, Request
from fastapi.encoders import jsonable_encoder
from itsdangerous import BadSignature
from mcp.server.mcpserver import Context, MCPServer
from psycopg.types.json import Jsonb
from pydantic import ValidationError, validate_call
from starlette.concurrency import run_in_threadpool

from .client import GROUPS, SYSTEM_TOOLS, signer
from .delivery import worker
from .lists import Conflict, Lists
from .notifications import Notifications
from .planner import Planner
from .profiles import Profiles
from .storage import pool

DOMAINS = {
    "planner": Planner,
    "lists": Lists,
    "notifications": Notifications,
    "identity": Profiles,
}
ACCOUNT_ACTIONS = {
    "get_session",
    "edit_self",
    "list_accounts",
    "create_account",
    "edit_account",
    "change_access",
    "delete_account",
}
PRIVATE = {
    "identity": {
        *ACCOUNT_ACTIONS,
        "telegram_session",
        "members",
        "login",
        "preferences",
        "avatar",
        "replace_avatar",
        "clean_avatar",
        "registration_result",
    },
    "notifications": {"add_notice", "pop_notices"},
    "planner": {
        "export_markdown",
        "can_view",
        "pending_for",
        "outgoing_for",
        "grants_of",
    },
    "lists": set(),
}


def principal(request, service):
    try:
        sender, user, key = signer(service).loads(
            request.headers.get("authorization", "").removeprefix("Bearer "),
            max_age=600,
        )
    except BadSignature:
        raise HTTPException(403, "Нужна служебная авторизация")
    return sender, user, key


def invoke(service, action, auth, args, mcp=False):
    sender, user, key = auth
    allowed = {"agent", "gateway"}
    if action == "members":
        allowed.update({"telegram", "notifications", "planner", "lists"})
    if action in ("list_tasks", "list_events"):
        allowed.add("notifications")
    if action == "add_notice":
        allowed.add("planner")
    if action == "registration_result":
        allowed = {"agent"}
    if action == "clean_avatar":
        allowed = {"identity"}
    if action in ACCOUNT_ACTIONS:
        allowed = {"gateway"}
    if action == "telegram_session":
        allowed = {"telegram"}
    if sender not in allowed or (not user and action != "members"):
        raise PermissionError("Доступ запрещён")
    if (
        mcp
        and action.startswith(("update_", "complete_", "delete_event"))
        and args.get("version") is None
    ):
        raise ValueError("Сначала получите текущую версию записи")
    with pool().connection() as db:
        target = DOMAINS[service](db, user, os.getenv("FAMILY_ID", "home"))
        fn = validate_call(getattr(target, action))
        if action.startswith(
            ("list_", "get_", "can_", "pending_", "outgoing_", "grants_")
        ) or action in (
            "members",
            "avatar",
            "login",
            "telegram_session",
            "export_markdown",
        ):
            return jsonable_encoder(fn(**args))
        marker = f"{sender}:{user}:{action}:{key}"
        if not db.execute(
            "INSERT INTO inbox(id) VALUES(%s) ON CONFLICT DO NOTHING", (marker,)
        ).rowcount:
            return db.execute(
                "SELECT result FROM inbox WHERE id=%s", (marker,)
            ).fetchone()["result"]
        result = jsonable_encoder(fn(**args))
        db.execute("UPDATE inbox SET result=%s WHERE id=%s", (Jsonb(result), marker))
        return result


def tool_handler(service, action):
    method = getattr(DOMAINS[service], action)
    params = list(inspect.signature(method).parameters.values())[1:]

    async def execute(ctx: Context, **args):
        auth = principal(ctx.request_context.request, service)
        try:
            return await run_in_threadpool(invoke, service, action, auth, args, True)
        except (ValueError, KeyError, PermissionError) as exc:
            return {
                "error": str(exc)
                if not isinstance(exc, ValidationError)
                else "Проверьте параметры"
            }

    execute.__signature__ = inspect.Signature(
        [
            inspect.Parameter(
                "ctx", inspect.Parameter.POSITIONAL_OR_KEYWORD, annotation=Context
            ),
            *params,
        ]
    )
    execute.__annotations__ = {
        p.name: p.annotation for p in execute.__signature__.parameters.values()
    }
    return execute


def application(service):
    mounts = []
    actions = PRIVATE[service].copy()
    for group, owner in GROUPS.items():
        if owner != service:
            continue
        server = MCPServer(group, log_level="WARNING")
        for action in SYSTEM_TOOLS[group].split():
            actions.add(action)
            server.add_tool(
                tool_handler(service, action), name=action, structured_output=False
            )
        mounts.append(
            server.streamable_http_app(
                streamable_http_path="/mcp/" + group,
                stateless_http=True,
                json_response=True,
                host="0.0.0.0",
            )
        )

    @asynccontextmanager
    async def lifespan(app):
        async with AsyncExitStack() as stack:
            for mount in mounts:
                await stack.enter_async_context(mount.router.lifespan_context(mount))
            stop = threading.Event()
            threading.Thread(target=worker, args=(service, stop), daemon=True).start()
            try:
                yield
            finally:
                stop.set()

    app = FastAPI(lifespan=lifespan)
    for mount in mounts:
        app.router.routes.extend(mount.routes)

    @app.get("/health")
    def health():
        with pool().connection() as db:
            db.execute("SELECT 1 FROM inbox LIMIT 1")
        return {"ok": True}

    @app.post("/internal/{action}")
    def internal(action: str, request: Request, body: dict):
        if action not in actions:
            raise HTTPException(404, "Неизвестная операция")
        try:
            return invoke(service, action, principal(request, service), body)
        except ValidationError:
            raise HTTPException(422, "Проверьте параметры")
        except (ValueError, KeyError, PermissionError) as exc:
            raise HTTPException(
                {Conflict: 409, KeyError: 404, PermissionError: 403}.get(
                    type(exc), 400
                ),
                str(exc),
            )

    return app
