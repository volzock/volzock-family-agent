"""Store agent turns separately from the visible chat transcript."""

import os

from alembic import op

revision = "0003"
down_revision = "0002"


def upgrade():
    if os.environ["SERVICE"] == "agent":
        op.execute("""CREATE TABLE agent_runs (
            id TEXT PRIMARY KEY, member_id TEXT NOT NULL, chat_id TEXT NOT NULL,
            parent_id TEXT NOT NULL, session_id TEXT NOT NULL, agent_id TEXT NOT NULL,
            prompt TEXT NOT NULL, answer TEXT NOT NULL DEFAULT '', status TEXT NOT NULL,
            started DOUBLE PRECISION NOT NULL, finished DOUBLE PRECISION,
            actions TEXT NOT NULL DEFAULT '[]', model TEXT NOT NULL,
            turn_id TEXT NOT NULL, message_id BIGINT, tokens INTEGER NOT NULL DEFAULT 0
        )""")
        op.execute("CREATE INDEX agent_runs_chat ON agent_runs(member_id, chat_id, started)")
