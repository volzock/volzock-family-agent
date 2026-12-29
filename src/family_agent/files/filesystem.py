from __future__ import annotations

import os
from pathlib import Path

from family_agent.config.settings import Settings
from family_agent.storage.index import MemoryIndex


class FamilyFilesystem:
    def __init__(self, settings: Settings, index: MemoryIndex):
        self.settings = settings
        self.index = index
        self.root = settings.files_dir
        (self.root / "family" / "inbox").mkdir(parents=True, exist_ok=True)
        (self.root / "family" / "docs").mkdir(parents=True, exist_ok=True)

    def ensure_member(self, member_id: str) -> None:
        (self.root / "people" / member_id / "inbox").mkdir(parents=True, exist_ok=True)

    def allowed_roots(self, member_id: str) -> list[Path]:
        self.ensure_member(member_id)
        return [
            (self.root / "family").resolve(),
            (self.root / "people" / member_id).resolve(),
        ]

    def virtual_to_real(self, member_id: str, virtual: str) -> Path:
        raw = virtual.strip()
        if raw.startswith("/me"):
            raw = f"/people/{member_id}" + raw[3:]
        if raw.startswith("/"):
            rel = raw.lstrip("/")
        else:
            rel = raw
        if rel.startswith("me/") or rel == "me":
            rel = f"people/{member_id}" + rel[2:]
        real = (self.root / rel).resolve()
        self.assert_allowed(member_id, real)
        return real

    def real_to_virtual(self, member_id: str, real: Path) -> str:
        rel = real.resolve().relative_to(self.root.resolve())
        text = "/" + str(rel).replace("\\", "/")
        prefix = f"/people/{member_id}"
        if text == prefix or text.startswith(prefix + "/"):
            return "/me" + text[len(prefix) :]
        return text

    def assert_allowed(self, member_id: str, real: Path) -> None:
        resolved = real.resolve()
        for root in self.allowed_roots(member_id):
            try:
                resolved.relative_to(root)
                if resolved.is_symlink():
                    target = resolved.resolve()
                    target.relative_to(root)
                return
            except ValueError:
                continue
        raise PermissionError("Путь вне family folder и user folder")

    def save_upload(
        self,
        member_id: str,
        filename: str,
        data: bytes,
        dest_virtual: str | None = None,
        personal: bool = False,
    ) -> str:
        if len(data) > self.settings.max_upload_bytes:
            raise ValueError("Файл слишком большой")
        safe_name = Path(filename).name
        if dest_virtual:
            dest = self.virtual_to_real(member_id, dest_virtual)
            if dest.is_dir() or dest_virtual.endswith("/"):
                dest = dest / safe_name
        else:
            folder = f"/people/{member_id}/inbox" if personal else "/family/inbox"
            dest = self.virtual_to_real(member_id, folder) / safe_name
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)
        virtual = self.real_to_virtual(member_id, dest)
        visibility = "personal" if "/people/" in str(dest) else "family"
        owner = member_id if visibility == "personal" else None
        self.index.upsert_text(
            "files" + virtual.replace("/me", f"/people/{member_id}"),
            visibility,
            owner,
            safe_name,
            safe_name,
        )
        return virtual

    def read_bytes(self, member_id: str, virtual: str) -> tuple[Path, bytes]:
        path = self.virtual_to_real(member_id, virtual)
        if not path.is_file():
            raise FileNotFoundError(virtual)
        return path, path.read_bytes()
