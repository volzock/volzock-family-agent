"""One writer per workspace. A retry reuses an already published attachment."""

import hashlib
import json
import os
import tempfile
from pathlib import Path
from uuid import uuid4

from psycopg.types.json import Jsonb

from .lists import Conflict
from .storage import pool


def upload(runtime, user, operation, chat, name, data, path, personal):
    if len(data) > runtime.settings.max_upload_bytes:
        raise ValueError("Файл слишком большой")
    if len(operation) > 150:
        raise ValueError("Слишком длинный ключ запроса")
    fs = runtime.fs
    filename = Path(name).name
    if not filename or filename == "..":
        raise ValueError("Неверное имя файла")
    digest = hashlib.sha256(json.dumps([chat, filename, path, personal]).encode() + data).hexdigest()
    dest = fs.virtual_to_real(user, path or ("/me/inbox/" if personal else "/family/inbox/"))
    if not path or path.endswith("/") or dest.is_dir():
        dest /= filename
    fs.assert_allowed(user, dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    with pool().connection() as db:
        db.execute("SELECT pg_advisory_xact_lock(31841)")
        saved = db.execute(
            "SELECT * FROM uploads WHERE member_id=%s AND operation=%s FOR UPDATE", (user, operation)
        ).fetchone()
        if saved:
            if saved["digest"] != digest:
                raise Conflict("Ключ уже использован для другого файла")
            if saved["status"] == "done":
                return saved["result"]
            if saved["status"] == "working":
                raise Conflict("Файл уже обрабатывается")
            virtual = saved["path"]
            dest = fs.virtual_to_real(user, virtual)
            if not dest.is_file() or dest.read_bytes() != data:
                raise Conflict("Вложение изменилось")
            db.execute(
                "UPDATE uploads SET status='working' WHERE member_id=%s AND operation=%s",
                (user, operation),
            )
        else:
            if dest.exists():
                dest = dest.with_name(uuid4().hex[:10] + "-" + dest.name)
            virtual = fs.real_to_virtual(user, dest)
            db.execute(
                "INSERT INTO uploads(member_id,operation,path,digest,status) VALUES(%s,%s,%s,%s,'working')",
                (user, operation, virtual, digest),
            )
            with tempfile.NamedTemporaryFile(dir=dest.parent, prefix=".upload-") as tmp:
                tmp.write(data)
                tmp.flush()
                os.fsync(tmp.fileno())
                os.link(tmp.name, dest)

    try:
        private = virtual.startswith("/me/")
        runtime.index.upsert_text(
            "files/" + dest.relative_to(fs.root).as_posix(),
            "personal" if private else "family",
            user if private else None,
            filename,
            filename,
        )
        reply = runtime.reply(user, f"Я загрузил файл {virtual}", chat_id=chat)
        result = {
            "path": virtual,
            "text": reply.text,
            "files": reply.files,
            "chat_id": runtime.sessions.ensure_chat(user, chat),
        }
    except Exception:
        with pool().connection() as db:
            db.execute(
                "UPDATE uploads SET status='retry' WHERE member_id=%s AND operation=%s",
                (user, operation),
            )
        raise
    with pool().connection() as db:
        db.execute(
            "UPDATE uploads SET status='done',result=%s WHERE member_id=%s AND operation=%s",
            (Jsonb(result), user, operation),
        )
    return result
