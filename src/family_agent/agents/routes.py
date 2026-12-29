from __future__ import annotations

from fastapi import FastAPI, HTTPException, Request
from pydantic import BaseModel, Field

from family_agent.agents.availability import describe, targets
from family_agent.agents.definitions import (
    builtins,
    parse_frontmatter,
    render_markdown,
    spec_from_mapping,
)
from family_agent.core.tools import ToolError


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


def install(app: FastAPI, runtime, current_member):
    @app.get("/api/agents")
    def list_agents(request: Request):
        member_id = current_member(request)
        selected = runtime.sessions.selected_agent(member_id)
        items = []
        agents = runtime.capabilities.agents_for(member_id)
        for agent_id, spec in agents.items():
            if spec.hidden:
                continue
            item = spec.as_dict()
            item.pop("path", None)
            item["source"] = render_markdown(spec)
            item["id"] = agent_id
            item["selected"] = agent_id == selected
            item["delegates"] = list(targets(agents, spec, [agent_id], runtime.settings.max_depth, True))
            items.append(item)
        skills = runtime.capabilities.skills_for(member_id)
        servers = set(runtime.capabilities.mcp_servers_for(member_id))
        if runtime.distributed:
            from family_agent.services.client import GROUPS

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

    @app.get("/api/agents/{agent_id}/availability")
    def availability(agent_id: str, request: Request, web_enabled: bool = True):
        try:
            return describe(runtime, current_member(request), agent_id, web_enabled)
        except KeyError as exc:
            raise HTTPException(404, "Агент недоступен") from exc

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
