from __future__ import annotations

from pathlib import Path

import pytest

from family_agent.config.settings import load_settings


@pytest.fixture()
def home(tmp_path: Path):
    data = tmp_path / "data"
    (data / "memory" / "family").mkdir(parents=True)
    for name in ("people.md", "household.md", "facts.md", "calendar.md", "shopping.md", "tasks.md", "epics.md"):
        (data / "memory" / "family" / name).write_text(f"# {name}\n", encoding="utf-8")
    for member in ("papa", "mama"):
        folder = data / "memory" / "people" / member
        folder.mkdir(parents=True)
        for name in ("profile.md", "notes.md", "calendar.md", "tasks.md", "epics.md"):
            (folder / name).write_text(f"# {member} {name}\n", encoding="utf-8")
        user = data / "users" / member
        user.mkdir(parents=True)
        (user / "opencode.json").write_text(
            '{"mcp":{"servers":{}},"skills":["./skills"]}\n', encoding="utf-8"
        )
        (user / ".env").write_text(f"SECRET_{member.upper()}=only-{member}\n", encoding="utf-8")
    family = data / "family"
    family.mkdir()
    (family / "opencode.json").write_text('{"mcp":{"servers":{}},"skills":["./skills"]}\n', encoding="utf-8")
    skill = family / "skills" / "shopping" / "SKILL.md"
    skill.parent.mkdir(parents=True)
    skill.write_text(
        "---\nname: Покупки\ndescription: Вести список покупок\n---\n\nТело навыка покупок.\n",
        encoding="utf-8",
    )
    papa_skill = data / "users" / "papa" / "skills" / "secret-skill" / "SKILL.md"
    papa_skill.parent.mkdir(parents=True)
    papa_skill.write_text(
        "---\nname: Secret\ndescription: Личный навык папы\n---\n\nСекрет папы.\n",
        encoding="utf-8",
    )
    (data / "family.yaml").write_text(
        """
members:
  - id: papa
    name: Папа
    role: parent
    pin: "1111"
    morning_digest_time: "07:30"
  - id: mama
    name: Мама
    role: parent
    pin: "2222"
    morning_digest_time: "08:00"
""".strip(),
        encoding="utf-8",
    )
    (data / "calendar_acl.yaml").write_text("grants: []\nrequests: []\n", encoding="utf-8")
    (data / "shares.yaml").write_text("publications: []\nmerges: []\n", encoding="utf-8")
    (tmp_path / "run.yaml").write_text(
        f"""
timezone: Europe/Moscow
paths:
  data: {data}
  memory: {data / "memory"}
  files: {data / "files"}
  index: {data / "index.sqlite"}
files:
  max_upload_mb: 1
bash:
  timeout_sec: 5
hitl:
  timeout_sec: 2
context:
  memory_hits: 5
  recent_turns: 4
  tool_output_max_bytes: 400
  compaction_keep_turns: 2
web:
  backend: ""
  search_backend: ""
  extract_backend: ""
  cache_ttl_sec: 300
  extract_char_limit: 15000
server:
  host: 127.0.0.1
  port: 8000
""".strip(),
        encoding="utf-8",
    )
    settings = load_settings(tmp_path)
    return settings
