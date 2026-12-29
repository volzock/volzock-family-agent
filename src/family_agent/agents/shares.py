from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

from family_agent.config.io import atomic_write, config_lock


class ShareStore:
    def __init__(self, path: Path):
        self.path = path
        if not path.exists():
            atomic_write(path, "publications: []\nmerges: []\n")
        self.reload()

    def _version(self):
        try:
            stat = self.path.stat()
            return stat.st_ino, stat.st_mtime_ns, stat.st_size
        except FileNotFoundError:
            return None

    def refresh(self):
        with config_lock:
            if self._version() != self.version:
                self.reload()

    def reload(self) -> None:
        self.version = self._version()
        try:
            raw = yaml.safe_load(self.path.read_text(encoding="utf-8")) or {}
            for field in ("merges", "publications"):
                if not all(isinstance(item, dict) for item in raw.get(field, [])):
                    raise ValueError
            if any(not isinstance(item.get("owner"), str) for item in raw.get("publications", [])):
                raise ValueError
            for group in raw.get("merges", []):
                if not isinstance(group.get("members"), list) or not all(
                    isinstance(m, str) for m in group["members"]
                ):
                    raise ValueError
        except (OSError, ValueError, TypeError, AttributeError, yaml.YAMLError):
            # Invalid sharing rules cannot grant access.
            raw = {}
        self.publications: list[dict[str, Any]] = list(raw.get("publications") or [])
        self.merges: list[dict[str, Any]] = list(raw.get("merges") or [])

    def save(self) -> None:
        atomic_write(
            self.path,
            yaml.safe_dump(
                {"publications": self.publications, "merges": self.merges},
                allow_unicode=True,
                sort_keys=False,
            ),
        )
        self.version = self._version()

    def publish(self, owner: str, kind: str, name: str, audience: list[str] | str) -> None:
        self.refresh()
        self.publications = [
            p
            for p in self.publications
            if not (p.get("owner") == owner and p.get("kind") == kind and p.get("name") == name)
        ]
        self.publications.append({"owner": owner, "kind": kind, "name": name, "audience": audience})
        self.save()

    def unpublish(self, owner: str, kind: str | None = None, name: str | None = None) -> None:
        self.refresh()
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
        self.refresh()
        key = tuple(sorted(set(members)))
        self.merges = [m for m in self.merges if tuple(sorted(m.get("members") or [])) != key]
        self.merges.append({"members": list(key)})
        self.save()

    def unmerge(self, member_id: str) -> None:
        self.refresh()
        kept = []
        for item in self.merges:
            members = [m for m in item.get("members") or [] if m != member_id]
            if len(members) >= 2:
                kept.append({"members": members})
        self.merges = kept
        self.save()

    def visible_owners(self, member_id: str) -> set[str]:
        self.refresh()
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
        self.refresh()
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
