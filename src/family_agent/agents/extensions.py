"""Private, user-managed extensions kept separate from deployment configuration."""

import ipaddress
import os
import re
import socket
from tempfile import NamedTemporaryFile
from typing import Literal

import httpx2
from fastapi import HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from family_agent.agents.skills import discover_skills
from family_agent.config.io import config_lock, read_config
from family_agent.config.settings import PRESETS_DIR

SLUG = r"^[a-zA-Z0-9][a-zA-Z0-9_-]{0,63}$"
Kind = Literal["mcp", "skills"]


class Entry(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    id: str = Field(pattern=SLUG)


class Remote(Entry):
    url: str = Field(max_length=2048)
    token: str = Field(default="", pattern=r"^[!-~]*$", max_length=4096)


class Instructions(Entry):
    description: str = Field(min_length=1, max_length=300, pattern=r"^[^\r\n]+$")
    body: str = Field(min_length=1, max_length=64000)


def endpoint(value):
    try:
        url = httpx2.URL(value)
        if (
            url.scheme != "https"
            or not url.host
            or url.userinfo
            or url.fragment
            or url.query
            or url.port == 0
            or "\\" in value
            or "{" in value
        ):
            raise ValueError
        addresses = [
            ipaddress.ip_address(i[4][0])
            for i in socket.getaddrinfo(
                url.host, url.port or 443, type=socket.SOCK_STREAM
            )
        ]
        if not addresses or any(
            not ip.is_global or ip.is_multicast or ip.is_reserved for ip in addresses
        ):
            raise ValueError
        return url, str(addresses[0])
    except (OSError, ValueError, httpx2.InvalidURL, OverflowError) as exc:
        raise ValueError(
            "Укажите публичный HTTPS-адрес без параметров, логина и пароля"
        ) from exc


def private_servers(base):
    result = {}
    for path in (base / "extensions" / "mcp").glob("*.json"):
        if path.is_symlink():
            continue
        remote = read_config(path, Remote.model_validate_json)
        if not remote or remote.id != path.stem:
            continue
        data = remote.model_dump()
        result[path.stem] = {
            "type": "remote",
            "url": data["url"],
            "managed": True,
            "headers": {"Authorization": "Bearer " + data["token"]}
            if data.get("token")
            else {},
        }
    return result


def location(settings, user, kind):
    return settings.users_dir / user / "extensions" / kind


def entry_path(root, kind, key):
    return root / (key + ".json") if kind == "mcp" else root / key / "SKILL.md"


def install(app, runtime, current_member):
    @app.get("/api/extensions")
    def index(request: Request):
        user = current_member(request)
        servers = private_servers(runtime.settings.users_dir / user)
        skills = discover_skills([(user, location(runtime.settings, user, "skills"))])
        return {
            "mcp": [
                {"id": key, "url": spec["url"], "authenticated": bool(spec["headers"])}
                for key, spec in sorted(servers.items())
            ],
            "skills": [
                {"id": key, "description": s.description, "body": s.body}
                for key, s in sorted(skills.items())
                if key == s.id
            ],
        }

    @app.post("/api/extensions/{kind}", status_code=201)
    async def create(kind: Kind, request: Request):
        from starlette.concurrency import run_in_threadpool

        user = current_member(request)
        try:
            form = (Remote if kind == "mcp" else Instructions).model_validate_json(
                await request.body()
            )
        except ValidationError as exc:
            raise HTTPException(
                422, "Проверьте идентификатор и заполнение полей"
            ) from exc
        return await run_in_threadpool(save, user, kind, form)

    def save(user, kind, form):
        if kind == "mcp":
            try:
                endpoint(form.url)
            except ValueError as exc:
                raise HTTPException(422, str(exc)) from exc
            exists = f"{user}:{form.id}" in runtime.capabilities.mcp_servers_for(user)
            content = form.model_dump_json()
        else:
            previous = runtime.capabilities.skills_for(user).get(form.id)
            exists = previous and not previous.path.is_relative_to(PRESETS_DIR)
            content = f"---\nname: {form.id}\ndescription: {form.description}\n---\n\n{form.body}\n"
        if exists:
            raise HTTPException(409, "Этот идентификатор уже занят")
        root = location(runtime.settings, user, kind)
        path = entry_path(root, kind, form.id)
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        with NamedTemporaryFile(dir=path.parent, mode="w", encoding="utf-8") as tmp:
            tmp.write(content)
            tmp.flush()
            try:
                os.link(tmp.name, path)
            except FileExistsError as exc:
                raise HTTPException(409, "Этот идентификатор уже занят") from exc
        return {"id": form.id}

    @app.delete("/api/extensions/{kind}/{key}")
    def delete(kind: Kind, key: str, request: Request):
        user = current_member(request)
        if not re.fullmatch(SLUG, key):
            raise HTTPException(422, "Недопустимый идентификатор")
        try:
            with config_lock:
                entry_path(location(runtime.settings, user, kind), kind, key).unlink()
        except FileNotFoundError as exc:
            raise HTTPException(404, "Запись не найдена") from exc
        return {"ok": True}
