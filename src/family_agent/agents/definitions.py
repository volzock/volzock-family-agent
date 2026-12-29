from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from fnmatch import fnmatchcase
from pathlib import Path
from typing import Any

import yaml

from family_agent.config.io import atomic_write, read_config

FRONTMATTER = re.compile(r"^---\n(.*?)\n---\n?(.*)$", re.S)
AGENT_ID = re.compile(r"^[a-z][a-z0-9_-]{0,40}$")

BUILTIN_TOOLS = [
    "web_search",
    "web_extract",
    "search_memory",
    "read_memory",
    "write_memory",
    "append_memory",
    "list_shopping",
    "add_shopping_item",
    "check_shopping_item",
    "list_tasks",
    "add_task",
    "update_task",
    "complete_task",
    "list_epics",
    "add_epic",
    "update_epic",
    "list_events",
    "add_event",
    "update_event",
    "delete_event",
    "set_reminder",
    "set_morning_digest_time",
    "disable_morning_digest",
    "request_calendar_access",
    "grant_calendar_access",
    "deny_calendar_access",
    "revoke_calendar_access",
    "bash",
    "send_file",
    "skill",
    "add_skill",
    "add_mcp_server",
    "add_agent",
    "list_agents",
    "share_capability",
    "unshare_capability",
    "merge_capabilities",
    "list_capabilities",
    "subagent",
]


@dataclass
class AgentSpec:
    id: str
    description: str
    mode: str = "primary"
    system: str = ""
    model: str = ""
    skills: list[str] = field(default_factory=list)
    mcp: list[str] = field(default_factory=list)
    tools: list[str] = field(default_factory=list)
    color: str = "#2f5d50"
    hidden: bool = False
    disabled: bool = False
    steps: int = 8
    owner: str = "family"
    path: str = ""
    permissions: list[dict[str, str]] = field(default_factory=list)

    def effect(self, action, resource="*"):
        result = "allow"
        for rule in self.permissions:
            if fnmatchcase(action, rule["action"]) and fnmatchcase(resource, rule["resource"]):
                result = rule["effect"]
        return result

    def as_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "description": self.description,
            "mode": self.mode,
            "system": self.system,
            "model": self.model,
            "skills": list(self.skills),
            "mcp": list(self.mcp),
            "tools": list(self.tools),
            "color": self.color,
            "hidden": self.hidden,
            "disabled": self.disabled,
            "steps": self.steps,
            "permissions": self.permissions,
            "owner": self.owner,
            "path": self.path,
            "primary": self.mode in {"primary", "all"},
            "subagent": self.mode in {"subagent", "all"},
        }


def builtins() -> dict[str, AgentSpec]:
    from family_agent.services.client import SYSTEM_TOOLS

    def service(name, description, color, *groups):
        tools = ["read_memory", "search_memory", "skill", "subagent", "list_agents"]
        for group in groups:
            tools.extend(SYSTEM_TOOLS[group].split())
        return AgentSpec(
            name,
            description,
            mode="all",
            color=color,
            tools=tools,
            mcp=["system:" + group for group in groups],
            system=description + ". Уточняй недостающие данные. Другие операции поручай специалистам.",
        )

    return {
        "general": AgentSpec(
            "general",
            "Универсальный семейный помощник",
            system="Простые просьбы выполняй сам. Независимые части сложной задачи поручай специалистам параллельно. Собери единый ответ.",
        ),
        "planner": service("planner", "Планирование, задачи и календарь", "#aa6e32", "tasks", "calendar"),
        "lists": service("lists", "Списки и покупки", "#477ac0", "lists"),
        "notifications": service("notifications", "Напоминания и уведомления", "#9366ba", "notifications"),
        "explore": AgentSpec(
            "explore",
            "Изолированный поиск в интернете",
            mode="subagent",
            tools=["web_search", "web_extract"],
            color="#327c89",
            steps=6,
            system="Ищи и сопоставляй факты. Проверяй выводы по нескольким источникам.",
        ),
    }


def parse_frontmatter(raw: str) -> tuple[dict[str, Any], str]:
    match = FRONTMATTER.match(raw)
    if not match:
        return {}, raw.strip()
    try:
        # Keep scalar strings such as skill names and legacy unquoted descriptions.
        meta = yaml.load(match.group(1), Loader=yaml.BaseLoader) or {}
        if not isinstance(meta, dict):
            raise ValueError("Ожидается заголовок YAML")
        for key in ("hidden", "disabled"):
            if key in meta:
                meta[key] = str(meta[key]).lower() == "true"
        return meta, match.group(2).strip()
    except yaml.YAMLError:
        if "permissions:" in match.group(1):
            raise ValueError("Некорректные правила доступа")
        return _legacy_frontmatter(raw)


def _parse_scalar(value: str) -> Any:
    text = value.strip().strip('"').strip("'")
    if text.lower() in {"true", "false"}:
        return text.lower() == "true"
    if text.isdigit():
        return int(text)
    return text


def _legacy_frontmatter(raw: str) -> tuple[dict[str, Any], str]:
    match = FRONTMATTER.match(raw)
    if not match:
        return {}, raw.strip()
    meta: dict[str, Any] = {}
    current_list: str | None = None
    for line in match.group(1).splitlines():
        if not line.strip():
            continue
        if line.startswith("  - ") or line.startswith("- "):
            if current_list:
                meta.setdefault(current_list, []).append(_parse_scalar(line.split("- ", 1)[1]))
            continue
        if ":" not in line:
            continue
        key, value = line.split(":", 1)
        key = key.strip()
        value = value.strip()
        if value == "":
            meta[key] = []
            current_list = key
        else:
            meta[key] = _parse_scalar(value)
            current_list = None
    return meta, match.group(2).strip()


def _as_list(value: Any) -> list[str]:
    if not value:
        return []
    if isinstance(value, str):
        return [item.strip() for item in value.split(",") if item.strip()]
    return [str(item) for item in value]


def spec_from_mapping(agent_id: str, raw: dict[str, Any], owner: str, path: str = "") -> AgentSpec:
    rules = raw.get("permissions") or []
    if not isinstance(rules, list) or any(
        not isinstance(rule, dict)
        or rule.get("effect") not in ("allow", "ask", "deny")
        or not all(isinstance(rule.get(k), str) and rule[k] for k in ("action", "resource"))
        for rule in rules
    ):
        raise ValueError("Проверьте правила доступа")
    mode = str(raw.get("mode") or "primary")
    if mode not in {"primary", "subagent", "all"}:
        mode = "primary"
    return AgentSpec(
        id=agent_id,
        description=str(raw.get("description") or agent_id),
        mode=mode,
        system=str(raw.get("system") or raw.get("prompt") or ""),
        model=str(raw.get("model") or ""),
        skills=_as_list(raw.get("skills")),
        mcp=_as_list(raw.get("mcp")),
        tools=_as_list(raw.get("tools")),
        color=str(raw.get("color") or "#2f5d50"),
        hidden=bool(raw.get("hidden")),
        disabled=bool(raw.get("disabled")),
        steps=max(1, min(64, int(raw.get("steps") or 8))),
        permissions=rules,
        owner=owner,
        path=path,
    )


# Exact copies shipped before the five-agent preset. Keep modified files as overrides.
LEGACY_PRESETS = {
    "family.md": "7412caa709830fd5d107adeeb58e8e99ad60c3dff1c94fea8a3247f4e9f94476",
    "explore.md": "330d5ecc2ddb5734d1f6f780c3bb4c7737367f2f1f3ab85ab553f705e0df68ff",
    "planner.md": "116689740852b6a44bb06863fd2214e64a39a5bf6796c99f7eadf69fd6fbd1e2",
}


def load_markdown_agents(folder: Path, owner: str) -> dict[str, AgentSpec]:
    found: dict[str, AgentSpec] = {}
    if not folder.exists():
        return found
    for path in sorted(folder.rglob("*.md")):
        if path.is_symlink():
            continue

        def parse(raw):
            if owner == "family" and hashlib.sha256(raw.encode()).hexdigest() == LEGACY_PRESETS.get(path.name):
                return None
            if not raw.strip() or (raw.startswith("---") and not FRONTMATTER.match(raw)):
                raise ValueError("Неполный файл агента")
            meta, body = parse_frontmatter(raw)
            agent_id = str(meta.get("name") or path.stem)
            return spec_from_mapping(
                agent_id, {**meta, "system": body or meta.get("system") or ""}, owner, str(path)
            )
        spec = read_config(path, parse)
        if spec:
            found[spec.id] = spec
    return found


def merge_agent(base: AgentSpec, overlay: AgentSpec) -> AgentSpec:
    data = base.as_dict()
    extra = overlay.as_dict()
    for key in ("description", "mode", "system", "model", "color", "owner", "path"):
        if extra.get(key):
            data[key] = extra[key]
    for key in ("skills", "mcp", "tools", "permissions"):
        if extra.get(key):
            data[key] = extra[key]
    data["hidden"] = extra["hidden"] if overlay.path or overlay.hidden else data["hidden"]
    data["disabled"] = overlay.disabled or data["disabled"]
    if overlay.steps:
        data["steps"] = overlay.steps
    return spec_from_mapping(base.id, data, str(data["owner"]), str(data["path"]))


def render_markdown(spec: AgentSpec) -> str:
    meta = {
        k: v
        for k, v in spec.as_dict().items()
        if k not in {"id", "system", "owner", "path", "primary", "subagent"} and v
    }
    header = yaml.safe_dump(meta, allow_unicode=True, sort_keys=False)
    return f"---\n{header}---\n\n{spec.system.strip() or spec.description}\n"


def save_agent(folder: Path, spec: AgentSpec) -> Path:
    spec_from_mapping(spec.id, spec.as_dict(), spec.owner)
    if spec.mode not in {"primary", "subagent", "all"}:
        raise ValueError("Недопустимый режим")
    if spec.id == "general":
        spec.mode = "primary"
    if spec.id == "explore":
        spec.mode, spec.tools, spec.skills, spec.mcp = "subagent", ["web_search", "web_extract"], [], []
    if not AGENT_ID.match(spec.id):
        raise ValueError("Имя агента: латиница, цифры, дефис")
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{spec.id}.md"
    atomic_write(path, render_markdown(spec))
    return path


def ensure_config(path: Path) -> dict[str, Any]:
    if path.exists():
        raw = json.loads(path.read_text(encoding="utf-8"))
    else:
        raw = {}
    raw.setdefault("$schema", "https://opencode.ai/config.json")
    raw.setdefault("default_agent", "general")
    raw.setdefault("agents", {})
    raw.setdefault("mcp", {}).setdefault("servers", {})
    raw.setdefault("skills", ["./skills"])
    path.parent.mkdir(parents=True, exist_ok=True)
    atomic_write(path, json.dumps(raw, ensure_ascii=False, indent=2) + "\n")
    return raw
