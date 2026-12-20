"""Remember the explicit model override independently for every chat."""

import os

from alembic import op

revision = "0004"
down_revision = "0003"


def upgrade():
    if os.environ["SERVICE"] == "agent":
        op.execute("ALTER TABLE chats ADD COLUMN model TEXT NOT NULL DEFAULT ''")
