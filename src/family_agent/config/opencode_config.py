from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any

from dotenv import dotenv_values

from family_agent.agents.definitions import spec_from_mapping
from family_agent.config.io import read_config

ENV_REF = re.compile(r"\{env:([A-Z0-9_]+)\}")


def load_env_file(path: Path) -> dict[str, str]:
    if not path.exists():
        return {}
    values = dotenv_values(path)
    return {k: v for k, v in values.items() if k and v is not None}


def subst(value: Any, env: dict[str, str]) -> Any:
    if isinstance(value, str):

        def repl(match: re.Match[str]) -> str:
            key = match.group(1)
            return env.get(key) or os.environ.get(key, "")

        return ENV_REF.sub(repl, value)
    if isinstance(value, list):
        return [subst(v, env) for v in value]
    if isinstance(value, dict):
        return {k: subst(v, env) for k, v in value.items()}
    return value


def load_opencode(path: Path, env: dict[str, str]) -> dict[str, Any]:
    def parse(text):
        raw = json.loads(text)
        for key, agent in (raw.get("agents") or {}).items():
            spec_from_mapping(key, agent or {}, "family")
        servers = (raw.get("mcp") or {}).get("servers") or {}
        if not all(isinstance(s, dict) for s in servers.values()):
            raise ValueError("Неверный формат MCP")
        if not isinstance(raw.get("skills", []), list) or not all(
            isinstance(v, str) for v in raw.get("skills", [])
        ):
            raise ValueError("Неверный формат навыков")
        return raw

    return subst(read_config(path, parse, {}), env)


def skill_roots(config: dict[str, Any], base: Path) -> list[Path]:
    roots = []
    default = base / "skills"
    if default.exists():
        roots.append(default)
    for item in config.get("skills") or []:
        path = Path(item)
        if not path.is_absolute():
            path = (base / path).resolve()
        roots.append(path)
    return roots
