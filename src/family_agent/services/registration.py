"""Profile onboarding saga. Never remove pre-existing workspaces."""

import re

from fastapi import Request

from .delivery import enqueue
from .server import principal
from .storage import pool


def install(app, runtime):
    @app.post("/internal/prepare")
    def prepare(request: Request):
        sender, user, key = principal(request, "agent")
        if sender != "identity" or not re.fullmatch(r"[a-zA-Z0-9_-]+", user):
            raise PermissionError("Только сервис профилей")
        with pool().connection() as db:
            if not db.execute(
                "INSERT INTO inbox(id) VALUES(%s) ON CONFLICT DO NOTHING", ("prepare:" + key,)
            ).rowcount:
                return {"ok": True}
            folder = runtime.settings.files_dir / "people" / user
            inbox = folder / "inbox"
            created = False
            try:
                if not folder.exists():
                    folder.mkdir(parents=True)
                    created = True
                inbox.mkdir(exist_ok=True)
                success = True
            except OSError:
                if created:
                    folder.rmdir()
                success = False
            enqueue(db, "identity", "registration_result", user, {"success": success})
        return {"ok": True}
