from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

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
            "owner": self.owner,
            "path": self.path,
            "primary": self.mode in {"primary", "all"},
            "subagent": self.mode in {"subagent", "all"},
        }


def builtins() -> dict[str, AgentSpec]:
    return {
        "family": AgentSpec(
            id="family",
            description="Домашний агент семьи: память, календарь, задачи, файлы и поиск",
            mode="primary",
            system=(
                "Ты домашний семейный агент. Помогай с памятью, календарём, задачами, "
                "покупками, файлами и поиском. Для узкой работы запускай субагента через subagent."
            ),
            color="#2f5d50",
            owner="family",
        ),
        "planner": AgentSpec(
            id="planner",
            description="Планирует день: календарь, задачи и напоминания",
            mode="all",
            system="Ты планировщик семьи. Смотри календарь и задачи, предлагай реалистичный план. Не меняй чужие личные записи.",
            tools=[
                "search_memory",
                "read_memory",
                "list_tasks",
                "add_task",
                "update_task",
                "complete_task",
                "list_epics",
                "list_events",
                "add_event",
                "update_event",
                "set_reminder",
                "skill",
            ],
            skills=["calendar", "tasks"],
            color="#8a5a2b",
            owner="family",
        ),
        "explore": AgentSpec(
            id="explore",
            description="Ищет в интернете и в семейной памяти, ничего не меняет",
            mode="subagent",
            system="Ты исследователь. Ищи факты через web_search и web_extract, при необходимости читай память. Ничего не записывай.",
            tools=["web_search", "web_extract", "search_memory", "read_memory", "skill"],
            color="#3d6b8c",
            steps=6,
            owner="family",
        ),
    }


def _parse_scalar(value: str) -> Any:
    text = value.strip().strip('"').strip("'")
    if text.lower() in {"true", "false"}:
        return text.lower() == "true"
    if text.isdigit():
        return int(text)
    return text


def parse_frontmatter(raw: str) -> tuple[dict[str, Any], str]:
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
        steps=int(raw.get("steps") or 8),
        owner=owner,
        path=path,
    )


def load_markdown_agents(folder: Path, owner: str) -> dict[str, AgentSpec]:
    found: dict[str, AgentSpec] = {}
    if not folder.exists():
        return found
    for path in sorted(folder.rglob("*.md")):
        meta, body = parse_frontmatter(path.read_text(encoding="utf-8"))
        agent_id = str(meta.get("name") or path.stem)
        spec = spec_from_mapping(agent_id, {**meta, "system": body or meta.get("system") or ""}, owner, str(path))
        found[agent_id] = spec
    return found


def merge_agent(base: AgentSpec, overlay: AgentSpec) -> AgentSpec:
    data = base.as_dict()
    extra = overlay.as_dict()
    for key in ("description", "mode", "system", "model", "color", "owner", "path"):
        if extra.get(key):
            data[key] = extra[key]
    for key in ("skills", "mcp", "tools"):
        if extra.get(key):
            data[key] = extra[key]
    data["hidden"] = extra["hidden"] if overlay.path or overlay.hidden else data["hidden"]
    data["disabled"] = overlay.disabled or data["disabled"]
    if overlay.steps:
        data["steps"] = overlay.steps
    return spec_from_mapping(base.id, data, str(data["owner"]), str(data["path"]))


def render_markdown(spec: AgentSpec) -> str:
    lines = [
        "---",
        f"description: {spec.description}",
        f"mode: {spec.mode}",
        f"color: \"{spec.color}\"",
        f"steps: {spec.steps}",
    ]
    if spec.model:
        lines.append(f"model: {spec.model}")
    if spec.skills:
        lines.append("skills:")
        lines.extend(f"  - {item}" for item in spec.skills)
    if spec.mcp:
        lines.append("mcp:")
        lines.extend(f"  - {item}" for item in spec.mcp)
    if spec.tools:
        lines.append("tools:")
        lines.extend(f"  - {item}" for item in spec.tools)
    lines.append("---")
    lines.append("")
    lines.append(spec.system.strip() or spec.description)
    lines.append("")
    return "\n".join(lines)


def save_agent(folder: Path, spec: AgentSpec) -> Path:
    if not AGENT_ID.match(spec.id):
        raise ValueError("Имя агента: латиница, цифры, дефис")
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{spec.id}.md"
    path.write_text(render_markdown(spec), encoding="utf-8")
    return path


def ensure_config(path: Path) -> dict[str, Any]:
    if path.exists():
        raw = json.loads(path.read_text(encoding="utf-8"))
    else:
        raw = {}
    raw.setdefault("$schema", "https://opencode.ai/config.json")
    raw.setdefault("default_agent", "family")
    raw.setdefault("agents", {})
    raw.setdefault("mcp", {}).setdefault("servers", {})
    raw.setdefault("skills", ["./skills"])
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(raw, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return raw
