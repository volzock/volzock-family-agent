from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import uuid4

import yaml


class CalendarAcl:
    def __init__(self, path: Path):
        self.path = path
        self.reload()

    def reload(self) -> None:
        if not self.path.exists():
            self.path.write_text("grants: []\nrequests: []\n", encoding="utf-8")
        raw = yaml.safe_load(self.path.read_text(encoding="utf-8")) or {}
        self.grants: list[dict[str, Any]] = list(raw.get("grants") or [])
        self.requests: list[dict[str, Any]] = list(raw.get("requests") or [])

    def save(self) -> None:
        self.path.write_text(
            yaml.safe_dump(
                {"grants": self.grants, "requests": self.requests},
                allow_unicode=True,
                sort_keys=False,
            ),
            encoding="utf-8",
        )

    def can_view(self, owner_id: str, viewer_id: str) -> bool:
        if owner_id == viewer_id:
            return True
        now = datetime.now()
        alive = []
        allowed = False
        for grant in self.grants:
            expires = grant.get("expires_at")
            if expires and datetime.fromisoformat(expires) < now:
                continue
            alive.append(grant)
            if grant.get("owner") != owner_id:
                continue
            viewers = grant.get("viewers") or []
            if grant.get("family") or viewer_id in viewers:
                allowed = True
        if len(alive) != len(self.grants):
            self.grants = alive
            self.save()
        return allowed

    def request(self, owner_id: str, requester_id: str) -> dict[str, Any]:
        for item in self.requests:
            if (
                item.get("owner") == owner_id
                and item.get("requester") == requester_id
                and item.get("status") == "pending"
            ):
                return item
        item = {
            "id": uuid4().hex[:10],
            "owner": owner_id,
            "requester": requester_id,
            "status": "pending",
        }
        self.requests.append(item)
        self.save()
        return item

    def grant(
        self,
        owner_id: str,
        viewer_id: str | None = None,
        family: bool = False,
        days: int | None = None,
    ) -> dict[str, Any]:
        expires = None
        if days:
            expires = (datetime.now() + timedelta(days=days)).isoformat(timespec="seconds")
        grant = {
            "owner": owner_id,
            "viewers": [] if family else [viewer_id],
            "family": family,
            "expires_at": expires,
            "right": "view",
        }
        self.grants.append(grant)
        for item in self.requests:
            if item.get("owner") == owner_id and item.get("status") == "pending":
                if family or item.get("requester") == viewer_id:
                    item["status"] = "granted"
        self.save()
        return grant

    def deny(self, owner_id: str, requester_id: str) -> None:
        for item in self.requests:
            if (
                item.get("owner") == owner_id
                and item.get("requester") == requester_id
                and item.get("status") == "pending"
            ):
                item["status"] = "denied"
        self.save()

    def revoke(self, owner_id: str, viewer_id: str | None = None, family: bool = False) -> None:
        kept = []
        for grant in self.grants:
            if grant.get("owner") != owner_id:
                kept.append(grant)
                continue
            if family and grant.get("family"):
                continue
            viewers = [v for v in (grant.get("viewers") or []) if v != viewer_id]
            if viewers:
                grant["viewers"] = viewers
                kept.append(grant)
        self.grants = kept
        self.save()

    def pending_for(self, owner_id: str) -> list[dict[str, Any]]:
        return [r for r in self.requests if r.get("owner") == owner_id and r.get("status") == "pending"]

    def outgoing_for(self, requester_id: str) -> list[dict[str, Any]]:
        return [
            r
            for r in self.requests
            if r.get("requester") == requester_id and r.get("status") == "pending"
        ]

    def grants_of(self, owner_id: str) -> list[dict[str, Any]]:
        self.can_view(owner_id, owner_id)
        return [g for g in self.grants if g.get("owner") == owner_id]
