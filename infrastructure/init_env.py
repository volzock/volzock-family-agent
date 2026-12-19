"""Generate once, with owner-only permissions. Never print credentials."""

import os
import secrets

names = (
    "POSTGRES_PASSWORD",
    "IDENTITY_PASSWORD",
    "AGENT_PASSWORD",
    "LISTS_PASSWORD",
    "NOTIFICATIONS_PASSWORD",
    "PLANNER_PASSWORD",
    "INTERNAL_SECRET",
    "S3_PASSWORD",
    "GRAFANA_PASSWORD",
    "SESSION_SECRET",
)
with os.fdopen(os.open(".env.services", os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "w") as out:
    for name in names:
        out.write(name + "=" + secrets.token_hex(32) + "\n")
