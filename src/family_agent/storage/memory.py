from __future__ import annotations

import os
from pathlib import Path

from family_agent.calendar.acl import CalendarAcl
from family_agent.config.settings import Settings
from family_agent.storage.index import MemoryIndex

FAMILY_FILES = {
    "people.md",
    "household.md",
    "facts.md",
    "calendar.md",
    "shopping.md",
    "tasks.md",
    "epics.md",
}


class MemoryStore:
    def __init__(self, settings: Settings, index: MemoryIndex, calendar_acl: CalendarAcl):
        self.settings = settings
        self.index = index
        self.calendar_acl = calendar_acl
        self.root = settings.memory_dir

    def rel(self, path: Path) -> str:
        return str(path.resolve().relative_to(self.root.resolve())).replace("\\", "/")

    def resolve(self, rel_path: str) -> Path:
        clean = rel_path.lstrip("/").replace("\\", "/")
        path = (self.root / clean).resolve()
        if not path.is_relative_to(self.root.resolve()):
            raise PermissionError("Путь вне памяти")
        return path

    def classify(self, rel_path: str) -> tuple[str, str | None]:
        rel_path = self.rel(self.resolve(rel_path))
        if os.getenv("SERVICE") == "agent" and (
            rel_path == "family/shopping.md"
            or (
                Path(rel_path).name in {"tasks.md", "calendar.md", "epics.md"}
                and (
                    (rel_path.startswith("family/") and rel_path.count("/") == 1)
                    or (rel_path.startswith("people/") and rel_path.count("/") == 2)
                )
            )
        ):
            raise PermissionError("Используйте системный MCP")
        if rel_path.startswith("files/"):
            raise PermissionError("Используйте файловые инструменты")
        if rel_path.startswith("family/"):
            return "family", None
        parts = rel_path.split("/")
        if len(parts) >= 3 and parts[0] == "people":
            return "personal", parts[1]
        raise PermissionError("Неизвестный путь памяти")

    def can_read(self, member_id: str, rel_path: str) -> bool:
        visibility, owner = self.classify(rel_path)
        if visibility == "family":
            return True
        if owner == member_id:
            return True
        name = Path(rel_path).name
        if name == "calendar.md" and owner:
            return self.calendar_acl.can_view(owner, member_id)
        return False

    def can_write(self, member_id: str, rel_path: str) -> bool:
        visibility, owner = self.classify(rel_path)
        if visibility == "family":
            return True
        return owner == member_id

    def read(self, member_id: str, rel_path: str) -> str:
        if not self.can_read(member_id, rel_path):
            raise PermissionError("Нет доступа к этому файлу памяти")
        path = self.resolve(rel_path)
        if not path.exists():
            return ""
        return path.read_text(encoding="utf-8")

    def write(self, member_id: str, rel_path: str, content: str) -> None:
        if not self.can_write(member_id, rel_path):
            raise PermissionError("Нельзя писать в этот файл памяти")
        path = self.resolve(rel_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        self.index.upsert_file(path, self.rel(path), *self._meta(rel_path))

    def append(self, member_id: str, rel_path: str, content: str) -> None:
        current = self.read(member_id, rel_path) if self.resolve(rel_path).exists() else ""
        joined = current.rstrip() + ("\n\n" if current.strip() else "") + content.strip() + "\n"
        self.write(member_id, rel_path, joined)

    def search(self, member_id: str, query: str, limit: int) -> list[dict]:
        hits = self.index.search(query, limit=limit * 3, member_id=member_id)
        visible = []
        for hit in hits:
            if hit["path"].startswith("files/"):
                if hit["visibility"] == "family" or hit["owner"] == member_id:
                    visible.append(hit)
            elif self.can_read(member_id, hit["path"]):
                visible.append(hit)
            if len(visible) >= limit:
                break
        return visible

    def rebuild(self) -> None:
        self.index.clear()
        if not self.root.exists():
            return
        for path in self.root.rglob("*.md"):
            rel = self.rel(path)
            try:
                visibility, owner = self._meta(rel)
            except PermissionError:
                continue
            self.index.upsert_file(path, rel, visibility, owner)
        files_root = self.settings.files_dir
        if files_root.exists():
            for path in files_root.rglob("*"):
                if path.is_file() and path.name != ".gitkeep":
                    rel = "files/" + str(path.relative_to(files_root)).replace("\\", "/")
                    owner = None
                    visibility = "family"
                    parts = path.relative_to(files_root).parts
                    if parts and parts[0] == "people" and len(parts) > 1:
                        visibility = "personal"
                        owner = parts[1]
                    self.index.upsert_text(rel, visibility, owner, path.name, path.name)

    def _meta(self, rel_path: str) -> tuple[str, str | None]:
        return self.classify(rel_path)
