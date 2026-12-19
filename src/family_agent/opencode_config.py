from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any

from dotenv import dotenv_values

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
    if not path.exists():
        return {"default_agent": "family", "agents": {}, "mcp": {"servers": {}}, "skills": []}
    raw = json.loads(path.read_text(encoding="utf-8"))
    return subst(raw, env)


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
