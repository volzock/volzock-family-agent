"""Offline bootstrap. Only this one-shot process needs the admin connection."""

import os
import re
import sqlite3
from dataclasses import asdict
from uuid import uuid4

import psycopg
import yaml
from alembic import command
from alembic.config import Config
from psycopg import sql
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from family_agent.config import load_settings
from family_agent.identity import load_family
from family_agent.markdown_ops import (
    parse_checklist,
    parse_epics,
    parse_events,
    parse_tasks,
)

from .accounts import register
from .lists import Lists
from .profiles import pin_hash

SERVICES = ("identity", "agent", "planner", "lists", "notifications")


def migrate(admin, service, password):
    role = sql.Identifier(service)
    with psycopg.connect(admin) as db:
        db.execute("REVOKE CREATE ON SCHEMA public FROM PUBLIC")
        if not db.execute(
            "SELECT 1 FROM pg_roles WHERE rolname=%s", (service,)
        ).fetchone():
            db.execute(
                sql.SQL("CREATE ROLE {} LOGIN PASSWORD {}").format(
                    role, sql.Literal(password)
                )
            )
        db.execute(sql.SQL("CREATE SCHEMA IF NOT EXISTS {}").format(role))
        db.execute(sql.SQL("GRANT USAGE ON SCHEMA {} TO {}").format(role, role))
        db.execute(sql.SQL("ALTER ROLE {} SET search_path TO {}").format(role, role))
    os.environ.update(SERVICE=service, DATABASE_URL=admin)
    cfg = Config()
    cfg.set_main_option("script_location", "infrastructure/migrations")
    command.upgrade(cfg, "head")
    with psycopg.connect(admin) as db:
        db.execute(
            sql.SQL(
                "GRANT SELECT,INSERT,UPDATE,DELETE ON ALL TABLES IN SCHEMA {} TO {}"
            ).format(role, role)
        )
        db.execute(
            sql.SQL("REVOKE ALL ON {}.alembic_version FROM {}").format(role, role)
        )
        db.execute(
            sql.SQL("GRANT USAGE ON ALL SEQUENCES IN SCHEMA {} TO {}").format(
                role, role
            )
        )


def seed(db, family):
    for member in family.members:
        if not re.fullmatch(r"[a-zA-Z0-9_-]+", member.id) or not member.pin:
            raise ValueError("Нужны безопасный идентификатор участника и PIN")
        if db.execute(
            "SELECT 1 FROM registrations WHERE id=%s", (member.id,)
        ).fetchone():
            continue
        data = asdict(member)
        data.pop("avatar")
        data["salt"] = uuid4().hex
        data["pin"] = pin_hash(member.pin, data["salt"])
        register(db, data)

    # Run once for both fresh installs and databases created before the admin panel.
    if db.execute(
        "INSERT INTO inbox(id) VALUES('admin-bootstrap') ON CONFLICT DO NOTHING"
    ).rowcount:
        first = next((m for m in family.members if m.role == "parent"), None)
        if first:
            db.execute("UPDATE members SET is_admin=true WHERE id=%s", (first.id,))


def copy_state(db, path, service):
    if not path.exists():
        return
    tables = (
        ("reminders", "notices")
        if service == "notifications"
        else (
            "chat_folders",
            "chats",
            "member_agents",
            "agent_runs",
            "messages",
            "summaries",
            "chat_summaries",
            "hitl",
            "pending_files",
        )
    )
    source = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)
    try:
        for table in tables:
            if not source.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)
            ).fetchone():
                continue
            cur = source.execute("SELECT * FROM " + table)
            columns = [d[0] for d in cur.description]
            if table == "messages" and "chat_id" not in columns:
                raise ValueError(
                    "Сначала обновите копию старой базы до версии с чатами"
                )
            query = sql.SQL("INSERT INTO {} ({}) VALUES ({})").format(
                sql.Identifier(table),
                sql.SQL(",").join(map(sql.Identifier, columns)),
                sql.SQL(",").join(sql.Placeholder() for _ in columns),
            )
            with db.cursor() as dest:
                dest.executemany(query, cur)
            if table in ("messages", "notices"):
                db.execute(
                    f"SELECT setval(pg_get_serial_sequence('{table}','id'),coalesce(max(id),0)+1,false) FROM {table}"
                )
    finally:
        source.close()
    if service == "agent":
        db.execute("UPDATE hitl SET status='expired' WHERE status='pending'")


def import_planner(db, settings, family):
    for owner in [None] + [m.id for m in family.members]:
        base = settings.memory_dir / ("people/" + owner if owner else "family")
        for kind, name, parse in (
            ("epic", "epics", parse_epics),
            ("task", "tasks", parse_tasks),
            ("event", "calendar", parse_events),
        ):
            path = base / (name + ".md")
            if not path.exists():
                continue
            source = path.read_text()
            rows = parse(source)
            if source.count("\n## ") != len(rows) and not source.startswith("## "):
                raise ValueError("Не удалось разобрать все записи " + name)
            for record in rows:
                record.scope = "personal" if owner else "family"
                db.execute(
                    "INSERT INTO records(kind,id,owner,body) VALUES(%s,%s,%s,%s)",
                    (kind, record.id, owner, Jsonb(asdict(record))),
                )
    if db.execute("""SELECT 1 FROM records t WHERE t.kind='task' AND coalesce(t.body->>'epic','')<>''
        AND NOT EXISTS(SELECT 1 FROM records e WHERE e.kind='epic' AND e.owner IS NOT DISTINCT FROM t.owner
        AND e.id=t.body->>'epic')""").fetchone():
        raise ValueError("Проверьте связи задач и эпиков")
    if settings.calendar_acl.exists():
        acl = yaml.safe_load(settings.calendar_acl.read_text()) or {}
        db.execute(
            "UPDATE access_rules SET grants=%s,requests=%s",
            (Jsonb(acl.get("grants") or []), Jsonb(acl.get("requests") or [])),
        )


def import_shopping(db, settings, owner):
    source = "family/shopping.md"
    if db.execute("SELECT 1 FROM imports WHERE source=%s", (source,)).fetchone():
        return
    lists = Lists(db, owner, os.getenv("FAMILY_ID", "home"))
    row = lists.create_list("Покупки", "family")
    path = settings.memory_dir / source
    if path.exists():
        items = parse_checklist(path.read_text())
        for pos, item in enumerate(items):
            db.execute(
                "INSERT INTO items(id,list_id,text,done,position) VALUES(%s,%s,%s,%s,%s)",
                (uuid4().hex, row["id"], item["text"], item["done"], pos),
            )
    db.execute("INSERT INTO imports VALUES(%s,%s)", (source, row["id"]))


def bootstrap(settings, admin, legacy=False):
    family = load_family(settings.family_yaml)
    if not family.members:
        raise ValueError("Добавьте участников в family.yaml")
    owner = os.getenv("SHOPPING_OWNER") or family.members[0].id
    family.by_id(owner)
    for service in SERVICES:
        migrate(admin, service, os.environ[service.upper() + "_PASSWORD"])
    with psycopg.connect(admin, row_factory=dict_row) as db:
        db.execute("SELECT pg_advisory_xact_lock(839215)")
        db.execute("SET LOCAL search_path TO identity")
        seed(db, family)
        if db.execute("SELECT 1 FROM inbox WHERE id='bootstrap'").fetchone():
            return
        if not legacy and (
            settings.state_path.exists()
            or (
                settings.calendar_acl.exists()
                and any(
                    (yaml.safe_load(settings.calendar_acl.read_text()) or {}).values()
                )
            )
            or any(
                re.search(r"(?m)^(## |[-*] \[)", p.read_text())
                for p in settings.memory_dir.rglob("*.md")
                if p.name in ("shopping.md", "tasks.md", "calendar.md", "epics.md")
            )
        ):
            raise RuntimeError(
                "Обнаружены старые данные. Сделайте копию и запустите импорт с IMPORT_LEGACY=1"
            )
        for service in SERVICES:
            db.execute(
                sql.SQL("SET LOCAL search_path TO {}").format(sql.Identifier(service))
            )
            if service == "lists":
                import_shopping(db, settings, owner)
            if legacy and service == "planner":
                import_planner(db, settings, family)
            if legacy and service in ("agent", "notifications"):
                copy_state(db, settings.state_path, service)
        db.execute("INSERT INTO identity.inbox(id) VALUES('bootstrap')")


if __name__ == "__main__":
    bootstrap(
        load_settings(), os.environ["ADMIN_URL"], os.getenv("IMPORT_LEGACY") == "1"
    )
