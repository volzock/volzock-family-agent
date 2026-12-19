"""Profile administration and revocable browser sessions."""

import os

from alembic import op

revision = "0002"
down_revision = "0001"


def upgrade():
    if os.environ["SERVICE"] == "identity":
        op.execute("""ALTER TABLE members
            ADD COLUMN is_admin boolean NOT NULL DEFAULT false,
            ADD COLUMN session_version bigint NOT NULL DEFAULT 0,
            ADD COLUMN revision bigint NOT NULL DEFAULT 1""")
