"""Scoped source editor. The client never supplies a filesystem path."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path

import yaml
from fastapi import HTTPException, Request, Response

from family_agent.agents.definitions import (
    AGENT_ID,
    FRONTMATTER,
    builtins,
    parse_frontmatter,
    render_markdown,
    spec_from_mapping,
)
from family_agent.agents.extensions import Remote, endpoint
from family_agent.config.io import atomic_write, config_lock, invalid
from family_agent.config.opencode_config import ENV_REF
from family_agent.config.settings import PRESETS_DIR

MAX_BYTES = 256_000
PRESETS = PRESETS_DIR / "skills"


@dataclass
class Source:
    scope: str
    kind: str
    name: str
    path: Path
    fallback: str | None = None

    @property
    def key(self):
        return f"{self.scope}/{self.name}"

    def revision(self):
        try:
            st = self.path.stat()
            return f"{st.st_ino}-{st.st_mtime_ns}-{st.st_size}"
        except FileNotFoundError:
            return "new"

    def raw(self):
        if not self.path.exists() and self.fallback is not None:
            return self.fallback
        if self.path.stat().st_size > MAX_BYTES:
            raise HTTPException(413, "Файл слишком большой для редактора")
        return self.path.read_text(encoding="utf-8")

    def read(self):
        revision = self.revision()
        raw = self.raw()
        protected = False
        if self.kind in ("mcp", "config"):
            obj = json.loads(raw)
            if self.kind == "mcp":
                remote = Remote.model_validate(obj)
                protected = bool(remote.token)
                obj = {"id": remote.id, "url": remote.url}
            else:
                # Deployment MCP commands, environment and filesystem roots stay server-side.
                obj = {k: obj[k] for k in ("default_agent", "agents") if k in obj}
            raw = json.dumps(obj, ensure_ascii=False, indent=2) + "\n"
        return {"source": raw, "protected": protected, "revision": revision}

    def prepare(self, source, token):
        if (
            not isinstance(source, str)
            or not source.strip()
            or len(source.encode()) > MAX_BYTES
            or "\x00" in source
        ):
            raise ValueError
        if self.kind == "mcp":
            obj = json.loads(source)
            old = Remote.model_validate_json(self.raw())
            if set(obj) != {"id", "url"} or obj["id"] != self.path.stem:
                raise ValueError
            remote = Remote.model_validate({**obj, "token": old.token if token is None else token})
            if old.token and old.url != remote.url and token is None:
                raise HTTPException(422, "Адрес изменён. Введите новый токен или удалите прежний.")
            endpoint(remote.url)
            return remote.model_dump_json(indent=2) + "\n"
        if self.kind == "config":
            obj = json.loads(source)
            if (
                not isinstance(obj, dict)
                or set(obj) - {"default_agent", "agents"}
                or ENV_REF.search(json.dumps(obj))
            ):
                raise ValueError
            agents = obj.get("agents", {})
            if not isinstance(agents, dict) or not AGENT_ID.fullmatch(obj.get("default_agent", "general")):
                raise ValueError
            for key, meta in agents.items():
                validate_agent(key, meta)
            original = json.loads(self.raw())
            for key in ("default_agent", "agents"):
                original.pop(key, None)
            return json.dumps({**original, **obj}, ensure_ascii=False, indent=2) + "\n"

        text = source.replace("\r\n", "\n")
        if text.startswith("---"):
            match = FRONTMATTER.match(text)
            if not match:
                raise ValueError
            yaml.load(match.group(1), Loader=yaml.BaseLoader)
        meta, body = parse_frontmatter(text)
        if self.kind == "agent":
            validate_agent(meta.get("name", self.path.stem), meta)
        elif not body or not isinstance(meta.get("description"), str) or not meta["description"].strip():
            raise HTTPException(422, "Укажите description в заголовке и текст навыка после него.")
        return text


def validate_agent(key, meta):
    if any(not isinstance(meta.get(field, ""), str) for field in ("description", "system", "model", "color")):
        raise ValueError
    if not AGENT_ID.fullmatch(key) or not isinstance(meta, dict):
        raise ValueError
    if meta.get("mode", "primary") not in ("primary", "all", "subagent"):
        raise ValueError
    if not 1 <= int(meta.get("steps", 8)) <= 64:
        raise ValueError
    for field in ("tools", "skills", "mcp"):
        value = meta.get(field, [])
        if not isinstance(value, str) and not (
            isinstance(value, list) and all(isinstance(v, str) for v in value)
        ):
            raise ValueError
    spec_from_mapping(key, meta, "family")


def inventory(settings, user):
    personal = settings.users_dir / user
    found = {}

    def add(scope, kind, base, path, fallback=None):
        rel = path.relative_to(base)
        if any(part.startswith(".") for part in rel.parts) or path.resolve() != base.resolve() / rel:
            return
        if base.is_symlink() or (path.exists() and not path.is_file()):
            return
        item = Source(scope, kind, rel.as_posix(), path, fallback)
        found[item.key] = item

    for scope, base in (("me", personal), ("family", settings.family_dir)):
        for path in sorted((base / "agents").rglob("*.md")):
            add(scope, "agent", base, path)
        for folder in ("skills", "extensions/skills") if scope == "me" else ("skills",):
            root = base / folder
            for path in sorted(root.rglob("*.md")):
                if path.name == "SKILL.md" or path.parent == root:
                    add(scope, "skill", base, path)
    for path in sorted((personal / "extensions/mcp").glob("*.json")):
        add("me", "mcp", personal, path)
    add("me", "config", personal, personal / "opencode.json", "{}")
    for key, spec in builtins().items():
        target = personal / "agents" / f"{key}.md"
        if not target.exists():
            add("preset", "agent", personal, target, render_markdown(spec))
    for path in sorted(PRESETS.glob("*/SKILL.md")):
        target = personal / "extensions/skills" / path.parent.name / "SKILL.md"
        if not target.exists():
            add("preset", "skill", personal, target, path.read_text(encoding="utf-8"))
    return found


def install(app, runtime, current_member):
    @app.get("/api/config-files")
    def index(request: Request, response: Response, revision: str = ""):
        user = current_member(request)
        response.headers["Cache-Control"] = "no-store"
        files = inventory(runtime.settings, user)
        rows = [
            {
                "id": f.key,
                "scope": f.scope,
                "kind": f.kind,
                "name": f.name,
                "invalid": invalid(f.path),
                "revision": f.revision(),
            }
            for f in files.values()
        ]
        extra = []
        # Published profiles and skills affect the menu, but their source files
        # are never exposed for editing by the recipient.
        shares = runtime.shares
        for owner in sorted(shares.visible_owners(user) - {user, "family"}):
            base = runtime.settings.users_dir / owner
            for kind, pattern in (
                ("agent", "agents/**/*.md"),
                ("skill", "skills/**/SKILL.md"),
                ("skill", "skills/*.md"),
            ):
                for path in sorted(base.glob(pattern)):
                    key = path.parent.name if path.name == "SKILL.md" else path.stem
                    if shares.shared_with(user, owner, kind, key):
                        try:
                            extra.append((owner, kind, key, path.stat().st_mtime_ns))
                        except FileNotFoundError:
                            pass
            cfg = runtime.capabilities.user_config(owner)
            for section, kind in (
                (cfg.get("agents"), "agent"),
                ((cfg.get("mcp") or {}).get("servers"), "mcp"),
            ):
                if any(shares.shared_with(user, owner, kind, key) for key in (section or {})):
                    for file in ("opencode.json", ".env"):
                        try:
                            extra.append((owner, kind, (base / file).stat().st_mtime_ns))
                        except FileNotFoundError:
                            pass
        for path in [
            runtime.settings.family_dir / "opencode.json",
            runtime.settings.family_dir / ".env",
            runtime.settings.users_dir / user / ".env",
            runtime.settings.shares_yaml,
        ]:
            try:
                extra.append(path.stat().st_mtime_ns)
            except FileNotFoundError:
                extra.append(None)
        current = hashlib.sha256(json.dumps([rows, extra]).encode()).hexdigest()
        if current == revision:
            return {"revision": current}
        return {"revision": current, "files": rows}

    def lookup(request, key):
        item = inventory(runtime.settings, current_member(request)).get(key)
        if not item:
            raise HTTPException(404, "Файл недоступен или перемещён")
        return item

    @app.get("/api/config-files/source")
    def read(request: Request, response: Response, key: str):
        response.headers["Cache-Control"] = "no-store"
        with config_lock:
            try:
                return lookup(request, key).read()
            except (ValueError, TypeError, OSError, KeyError) as exc:
                raise HTTPException(422, "Проверьте формат исходного файла на сервере") from exc

    @app.patch("/api/config-files/source")
    def update(request: Request, response: Response, key: str, body: dict):
        response.headers["Cache-Control"] = "no-store"
        item = lookup(request, key)
        if item.revision() != body.get("revision"):
            raise HTTPException(409, "Файл изменился. Загрузите новую версию перед сохранением.")
        try:
            content = item.prepare(body.get("source"), body.get("token"))
        except json.JSONDecodeError as exc:
            raise HTTPException(422, f"Ошибка JSON в строке {exc.lineno}, столбце {exc.colno}") from exc
        except (ValueError, TypeError, AttributeError, KeyError, yaml.YAMLError, RecursionError) as exc:
            raise HTTPException(422, "Проверьте формат файла, поля и допустимые значения") from exc
        with config_lock:
            current = lookup(request, key)
            if current.revision() != body["revision"]:
                raise HTTPException(409, "Файл изменился. Загрузите новую версию перед сохранением.")
            atomic_write(current.path, content)
        return {"ok": True}
