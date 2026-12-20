"""Private folders and attachment references for chat history."""

import os

from alembic import op

revision = "0005"
down_revision = "0004"


def upgrade():
    if os.environ["SERVICE"] == "agent":
        op.execute("""CREATE TABLE chat_folders (
            id TEXT PRIMARY KEY, member_id TEXT NOT NULL, name TEXT NOT NULL,
            name_key TEXT NOT NULL, UNIQUE(member_id, name_key)
        )""")
        op.execute("ALTER TABLE chats ADD COLUMN folder_id TEXT NOT NULL DEFAULT ''")
        op.execute("ALTER TABLE pending_files ADD COLUMN chat_id TEXT")
