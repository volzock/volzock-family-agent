from __future__ import annotations

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from itsdangerous import BadSignature, URLSafeSerializer
from pydantic import BaseModel

from family_agent.agents.routes import install as install_agents
from family_agent.calendar.routes import install as install_calendar
from family_agent.chat.routes import install as install_chat
from family_agent.core.approvals import HitlBody
from family_agent.core.runtime import AgentRuntime
from family_agent.files.routes import install as install_files
from family_agent.tasks.routes import install as install_tasks
from family_agent.tasks.routes import install_suggestions

COOKIE = "family_session"


class LoginBody(BaseModel):
    member_id: str
    pin: str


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

    from family_agent.agents.config_files import install as install_config_files
    from family_agent.agents.extensions import install as install_extensions
    from family_agent.files.workspace import install as install_workspace
    from family_agent.integrations.providers import install as install_providers

    install_providers(app, runtime, current_member)
    install_workspace(app, runtime, current_member)
    install_config_files(app, runtime, current_member)

    install_extensions(app, runtime, current_member)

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

    install_agents(app, runtime, current_member)
    install_chat(app, runtime, current_member)
    install_files(app, runtime, current_member)

    @app.get("/api/hitl")
    def hitl_list(request: Request):
        member_id = current_member(request)
        return runtime.hitl.pending_for(member_id)

    @app.post("/api/hitl/{item_id}")
    def hitl_resolve(item_id: str, body: HitlBody, request: Request):
        member_id = current_member(request)
        return runtime.resolve_hitl(item_id, member_id, body.approved)

    install_calendar(app, runtime, current_member)
    install_tasks(app, runtime, current_member)
    install_suggestions(app, runtime, current_member)

    @app.get("/api/notices")
    def notices(request: Request):
        member_id = current_member(request)
        return runtime.sessions.pop_notices(member_id)

    return app
