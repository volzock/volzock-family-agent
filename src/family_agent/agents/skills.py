from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from family_agent.config.io import read_config

FRONTMATTER = re.compile(r"^---\n(.*?)\n---\n(.*)$", re.S)


@dataclass
class Skill:
    id: str
    name: str
    description: str
    body: str
    path: Path
    owner: str
    supporting: list[str]


def parse_skill(path: Path, owner: str) -> Skill | None:
    return read_config(path, lambda text: _parse(path, owner, text))


def _parse(path, owner, text):
    name = path.parent.name if path.name == "SKILL.md" else path.stem
    description = ""
    body = text
    match = FRONTMATTER.match(text)
    meta = {}
    if match:
        for line in match.group(1).splitlines():
            if ":" in line:
                key, value = line.split(":", 1)
                meta[key.strip()] = value.strip().strip('"')
        body = match.group(2).strip()
        name = meta.get("name") or name
        description = meta.get("description") or ""
    if not description:
        raise ValueError("Нет описания навыка")
    skill_id = path.parent.name if path.name == "SKILL.md" else path.stem
    supporting = []
    if path.name == "SKILL.md":
        for child in sorted(path.parent.rglob("*")):
            if child.is_file() and child.name != "SKILL.md":
                supporting.append(str(child.relative_to(path.parent)))
    return Skill(
        id=skill_id,
        name=name,
        description=description,
        body=body,
        path=path,
        owner=owner,
        supporting=supporting[:10],
    )


def discover_skills(roots: list[tuple[str, Path]]) -> dict[str, Skill]:
    found: dict[str, Skill] = {}
    for owner, root in roots:
        if not root.exists():
            continue
        for path in root.rglob("*"):
            if path.name == "SKILL.md" or (path.suffix == ".md" and path.parent == root):
                if path.is_symlink():
                    continue
                skill = parse_skill(path, owner)
                if skill:
                    found[f"{owner}:{skill.id}" if owner != "family" else skill.id] = skill
                    found[skill.id] = skill
    return found
