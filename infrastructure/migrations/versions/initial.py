"""Initial storage, scoped to the role selected by the migration job."""

import os

from alembic import op

revision = "0001"
down_revision = None

DDL = {
    "agent": """
        CREATE TABLE IF NOT EXISTS chats (
            id TEXT PRIMARY KEY,
            member_id TEXT NOT NULL,
            title TEXT NOT NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
            agent_id TEXT NOT NULL DEFAULT 'family',
            web_search INTEGER NOT NULL DEFAULT 1
        );
        CREATE TABLE IF NOT EXISTS member_agents (
            member_id TEXT PRIMARY KEY,
            agent_id TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS messages (
            id BIGSERIAL PRIMARY KEY,
            member_id TEXT NOT NULL,
            chat_id TEXT,
            role TEXT NOT NULL,
            content TEXT NOT NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS summaries (
            member_id TEXT PRIMARY KEY,
            summary TEXT NOT NULL,
            updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS chat_summaries (
            chat_id TEXT PRIMARY KEY,
            summary TEXT NOT NULL,
            updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS hitl (
            id TEXT PRIMARY KEY,
            member_id TEXT NOT NULL,
            approver_id TEXT NOT NULL,
            kind TEXT NOT NULL,
            payload TEXT NOT NULL,
            status TEXT NOT NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
            expires_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS pending_files (
            id TEXT PRIMARY KEY,
            member_id TEXT NOT NULL,
            path TEXT NOT NULL,
            filename TEXT NOT NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
        );

CREATE TABLE memory_fts(path text primary key, owner text, visibility text, title text, body text,
    document tsvector GENERATED ALWAYS AS (to_tsvector('russian', title || ' ' || body)) STORED);
CREATE INDEX memory_search ON memory_fts USING gin(document);
CREATE TABLE uploads(member_id text, operation text, path text, digest text, status text, result jsonb,
    PRIMARY KEY(member_id,operation));
""",
    "notifications": """        CREATE TABLE IF NOT EXISTS reminders (
            id TEXT PRIMARY KEY,
            member_id TEXT,
            audience TEXT NOT NULL,
            fire_at TEXT NOT NULL,
            text TEXT NOT NULL,
            delivered INTEGER NOT NULL DEFAULT 0
        );
        CREATE TABLE IF NOT EXISTS notices (
            id BIGSERIAL PRIMARY KEY,
            member_id TEXT NOT NULL,
            kind TEXT NOT NULL,
            payload TEXT NOT NULL,
            consumed INTEGER NOT NULL DEFAULT 0,
            created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
        );

ALTER TABLE reminders ALTER COLUMN fire_at TYPE timestamptz USING fire_at::timestamptz;
CREATE TABLE schedules(id text primary key, sent_at timestamptz default now());
""",
    "identity": """
CREATE TABLE members(id text primary key, profile jsonb not null, avatar text, active boolean default false);
CREATE TABLE registrations(id text primary key, status text not null, updated_at timestamptz default now());
""",
    "planner": """
CREATE TABLE records(kind text not null,id text primary key,owner text,body jsonb not null,
    version integer not null default 1, position bigserial);
CREATE INDEX visible_records ON records(kind,owner);
CREATE TABLE access_rules(id integer primary key, grants jsonb, requests jsonb);
INSERT INTO access_rules VALUES(1,'[]','[]');
""",
    "lists": """
CREATE TABLE lists(id text primary key, family_id text not null,owner_id text not null,
    title text not null,scope text check(scope in ('personal','family')) not null,version int default 1,
    created_at timestamptz default now());
CREATE TABLE items(id text primary key,list_id text REFERENCES lists ON DELETE CASCADE,
    text text not null,done boolean not null default false,position int not null);
CREATE INDEX ordered_items ON items(list_id,position);
CREATE TABLE imports(source text primary key,list_id text);
""",
}


def upgrade():
    ddl = (
        DDL[os.environ["SERVICE"]]
        + """
    CREATE TABLE inbox(id text primary key, result jsonb, created_at timestamptz default now());
    CREATE TABLE outbox(id text primary key, target text, action text, member_id text, payload jsonb,
        attempts int default 0, available_at timestamptz default now(), traceparent text);
    """
    )
    for stmt in ddl.split(";"):
        if stmt.strip():
            op.execute(stmt)
