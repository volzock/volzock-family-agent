from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from family_agent.config.settings import Settings


@dataclass
class Member:
    id: str
    name: str
    role: str
    telegram_user_id: int | None
    pin: str
    morning_digest_time: str | None = None
    morning_digest_enabled: bool = True
    pending_digest: str | None = None
    avatar: str | None = None


@dataclass
class Family:
    members: list[Member] = field(default_factory=list)

    def by_id(self, member_id: str) -> Member:
        for member in self.members:
            if member.id == member_id:
                return member
        raise KeyError(f"Неизвестный член семьи: {member_id}")

    def by_telegram(self, telegram_user_id: int) -> Member | None:
        for member in self.members:
            if member.telegram_user_id == telegram_user_id:
                return member
        return None

    def by_name(self, name: str) -> Member | None:
        needle = name.strip().lower()
        for member in self.members:
            if member.name.lower() == needle or member.id.lower() == needle:
                return member
        aliases = {
            "папа": "papa",
            "мама": "mama",
            "отец": "papa",
            "мать": "mama",
        }
        mapped = aliases.get(needle)
        if mapped:
            try:
                return self.by_id(mapped)
            except KeyError:
                return None
        return None


def _as_int(value: Any) -> int | None:
    if value in (None, "", "null"):
        return None
    return int(value)


def load_family(path: Path) -> Family:
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    members = []
    for item in raw.get("members") or []:
        members.append(
            Member(
                id=str(item["id"]),
                name=str(item.get("name") or item["id"]),
                role=str(item.get("role") or "member"),
                telegram_user_id=_as_int(item.get("telegram_user_id")),
                pin=str(item.get("pin") or ""),
                morning_digest_time=item.get("morning_digest_time"),
                morning_digest_enabled=bool(item.get("morning_digest_enabled", True)),
                pending_digest=item.get("pending_digest"),
            )
        )
    return Family(members=members)


def save_family(path: Path, family: Family) -> None:
    payload = {
        "members": [
            {
                "id": m.id,
                "name": m.name,
                "role": m.role,
                "telegram_user_id": m.telegram_user_id,
                "pin": m.pin,
                "morning_digest_time": m.morning_digest_time,
                "morning_digest_enabled": m.morning_digest_enabled,
                "pending_digest": m.pending_digest,
            }
            for m in family.members
        ]
    }
    path.write_text(yaml.safe_dump(payload, allow_unicode=True, sort_keys=False), encoding="utf-8")


class IdentityStore:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.reload()

    def reload(self) -> None:
        example = self.settings.data_dir / "family.yaml.example"
        if not self.settings.family_yaml.exists() and example.exists():
            self.settings.family_yaml.write_text(example.read_text(encoding="utf-8"), encoding="utf-8")
        self.family = load_family(self.settings.family_yaml)

    def save(self) -> None:
        save_family(self.settings.family_yaml, self.family)

    def save_member(self, member):
        self.save()

    def authenticate_web(self, member_id: str, pin: str) -> Member:
        member = self.family.by_id(member_id)
        if member.pin != pin:
            raise PermissionError("Неверный PIN")
        return member
