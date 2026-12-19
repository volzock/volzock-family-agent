from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml


class ShareStore:
    def __init__(self, path: Path):
        self.path = path
        self.reload()

    def reload(self) -> None:
        if not self.path.exists():
            self.path.write_text("publications: []\nmerges: []\n", encoding="utf-8")
        raw = yaml.safe_load(self.path.read_text(encoding="utf-8")) or {}
        self.publications: list[dict[str, Any]] = list(raw.get("publications") or [])
        self.merges: list[dict[str, Any]] = list(raw.get("merges") or [])

    def save(self) -> None:
        self.path.write_text(
            yaml.safe_dump(
                {"publications": self.publications, "merges": self.merges},
                allow_unicode=True,
                sort_keys=False,
            ),
            encoding="utf-8",
        )

    def publish(self, owner: str, kind: str, name: str, audience: list[str] | str) -> None:
        self.publications = [
            p
            for p in self.publications
            if not (p.get("owner") == owner and p.get("kind") == kind and p.get("name") == name)
        ]
        self.publications.append(
            {"owner": owner, "kind": kind, "name": name, "audience": audience}
        )
        self.save()

    def unpublish(self, owner: str, kind: str | None = None, name: str | None = None) -> None:
        kept = []
        for item in self.publications:
            if item.get("owner") != owner:
                kept.append(item)
                continue
            if kind and item.get("kind") != kind:
                kept.append(item)
                continue
            if name and item.get("name") != name:
                kept.append(item)
        self.publications = kept
        self.save()

    def merge(self, members: list[str]) -> None:
        key = tuple(sorted(set(members)))
        self.merges = [m for m in self.merges if tuple(sorted(m.get("members") or [])) != key]
        self.merges.append({"members": list(key)})
        self.save()

    def unmerge(self, member_id: str) -> None:
        kept = []
        for item in self.merges:
            members = [m for m in item.get("members") or [] if m != member_id]
            if len(members) >= 2:
                kept.append({"members": members})
        self.merges = kept
        self.save()

    def visible_owners(self, member_id: str) -> set[str]:
        owners = {member_id, "family"}
        for item in self.publications:
            audience = item.get("audience")
            if audience == "family" or (isinstance(audience, list) and member_id in audience):
                owners.add(item["owner"])
        for item in self.merges:
            members = item.get("members") or []
            if member_id in members:
                owners.update(members)
        return owners

    def shared_with(self, member_id: str, owner: str, kind: str, name: str) -> bool:
        if owner in {member_id, "family"}:
            return True
        for item in self.publications:
            if item.get("owner") == owner and item.get("kind") == kind and item.get("name") == name:
                audience = item.get("audience")
                if audience == "family" or (isinstance(audience, list) and member_id in audience):
                    return True
        for item in self.merges:
            members = item.get("members") or []
            if member_id in members and owner in members:
                return True
        return False
