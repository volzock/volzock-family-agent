import os
import threading
from pathlib import Path

import uvicorn

from .telemetry import instrument


def build(service):
    if service == "gateway":
        from .gateway import application

        app = application()
    elif service == "telegram":
        from .telegram import application

        app = application()
    elif service == "agent":
        from family_agent.api import create_app
        from family_agent.config.settings import load_settings
        from family_agent.core.runtime import AgentRuntime

        from .delivery import worker
        from .gateway import errors
        from .registration import install
        from .storage import pool

        with pool().connection() as db:
            db.execute("UPDATE uploads SET status='retry' WHERE status='working'")
            row = db.execute("SELECT result FROM inbox WHERE id='workspace-root'").fetchone()
        workspace = None
        if row:
            from uuid import UUID

            base = os.getenv("AGENT_WORKSPACES") or load_settings().data_dir / "workspaces"
            workspace = Path(base) / UUID(row["result"]).hex
            workspace.mkdir(parents=True, exist_ok=True)
        runtime = AgentRuntime(load_settings(workspace=workspace))
        app = create_app(runtime)
        errors(app)
        install(app, runtime)
        threading.Thread(target=worker, args=(service, threading.Event()), daemon=True).start()
    else:
        from .server import application

        app = application(service)
    instrument(app, service)
    return app


if __name__ == "__main__":
    uvicorn.run(
        build(os.environ["SERVICE"]),
        host=os.getenv("SERVICE_HOST", "0.0.0.0"),
        port=int(os.getenv("SERVICE_PORT", "8000")),
        access_log=False,
    )
