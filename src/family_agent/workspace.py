"""Authenticated file manager for the two virtual file roots."""

import hashlib
import os
import stat
from contextlib import contextmanager
from pathlib import Path
from tempfile import NamedTemporaryFile
from threading import RLock
from typing import Literal
from urllib.parse import quote

from fastapi import HTTPException, Request, Response, UploadFile
from pydantic import BaseModel

lock = RLock()


class Change(BaseModel):
    action: Literal["mkdir", "create", "save", "move", "delete"]
    path: str
    revision: str = ""
    destination: str = ""
    text: str = ""
    publish: bool = False


@contextmanager
def operation():
    with lock:
        try:
            yield
        except FileNotFoundError:
            raise HTTPException(404, "Файл или папка больше не существует")
        except FileExistsError:
            raise HTTPException(409, "Это имя уже занято")
        except OSError:
            raise HTTPException(400, "Не удалось выполнить операцию с файлом")


def valid(name):
    return (
        name
        and name not in (".", "..")
        and name == name.strip()
        and "\\" not in name
        and name.isprintable()
    )


def resolve(fs, user, path, *, allow_root=False):
    parts = path.split("/")
    if (
        len(parts) < (2 if allow_root else 3)
        or parts[0]
        or parts[1] not in ("me", "family")
        or not all(map(valid, parts[2:]))
    ):
        raise HTTPException(400, "Недопустимый путь")
    real = fs.root
    for part in (["people", user] if parts[1] == "me" else ["family"]) + parts[2:]:
        real /= part
        if real.is_symlink() or (
            real.exists() and not (real.is_dir() or real.is_file())
        ):
            raise HTTPException(403, "Этот путь недоступен")
    return real


def revision(file):
    return stat_revision(file.stat())


def stat_revision(s):
    return f"{s.st_ino}-{s.st_mtime_ns}-{s.st_size}"


def check(file, expected):
    if revision(file) != expected:
        raise HTTPException(
            409, "Файл изменился. Обновите список и откройте его заново."
        )


def walk(root, strict=False):
    stack = [root]
    while stack:
        item = stack.pop()
        try:
            info = item.lstat()
        except FileNotFoundError:
            if strict:
                raise
            continue
        directory = stat.S_ISDIR(info.st_mode)
        if not valid(item.name) or not (directory or stat.S_ISREG(info.st_mode)):
            if strict:
                raise HTTPException(403, "В папке есть недоступные файлы")
            continue
        yield item, info
        if directory:
            stack.extend(item.iterdir())


def write(file, data, replace=False):
    with NamedTemporaryFile(dir=file.parent, delete=False) as tmp:
        try:
            tmp.write(data)
            tmp.flush()
            if replace:
                os.replace(tmp.name, file)
            else:
                os.link(tmp.name, file)
        finally:
            Path(tmp.name).unlink(missing_ok=True)


def index(fs, user, file):
    rel = file.relative_to(fs.root).as_posix()
    private = rel.startswith("people/")
    fs.index.upsert_text(
        "files/" + rel,
        "personal" if private else "family",
        user if private else None,
        file.name,
        file.name,
    )


def install(app, runtime, current_member):
    prefix = "/api/workspace"

    @app.get(prefix)
    def tree(request: Request, response: Response, since: str | None = None):
        user = current_member(request)
        response.headers["Cache-Control"] = "no-store"
        with operation():
            fs = runtime.fs
            result = []
            for prefix in ("/me", "/family"):
                root = resolve(fs, user, prefix, allow_root=True)
                for file, info in walk(root):
                    path = (
                        prefix
                        if file == root
                        else prefix + "/" + file.relative_to(root).as_posix()
                    )
                    result.append(
                        {
                            "path": path,
                            "dir": stat.S_ISDIR(info.st_mode),
                            "revision": stat_revision(info),
                            "size": info.st_size,
                        }
                    )
        # Keep the plain list for existing clients. Polling only needs the
        # metadata of the current member's two roots, never file contents.
        if since is None:
            return result
        digest = hashlib.sha256()
        for item in sorted(result, key=lambda row: row["path"]):
            digest.update(
                f"{item['path']}\0{item['dir']}\0{item['revision']}\0".encode()
            )
        version = digest.hexdigest()
        if since == version:
            return {"revision": version}
        return {"revision": version, "items": result}

    @app.get(prefix + "/content")
    def content(request: Request, path: str, revision: str):
        user = current_member(request)
        with operation():
            file = resolve(runtime.fs, user, path)
            check(file, revision)
            return Response(
                file.read_bytes(),
                media_type="application/octet-stream",
                headers={
                    "Cache-Control": "no-store",
                    "Content-Disposition": "attachment; filename*=UTF-8''"
                    + quote(file.name),
                    "X-Content-Type-Options": "nosniff",
                },
            )

    @app.post(prefix + "/upload")
    def upload(request: Request, folder: str, file: UploadFile):
        user = current_member(request)
        if not valid(file.filename) or "/" in file.filename:
            raise HTTPException(400, "Недопустимое имя файла")
        data = file.file.read(runtime.settings.max_upload_bytes + 1)
        if len(data) > runtime.settings.max_upload_bytes:
            raise HTTPException(413, "Файл слишком большой")
        with operation():
            dest = resolve(runtime.fs, user, folder + "/" + file.filename)
            write(dest, data)
            index(runtime.fs, user, dest)
            return {"revision": revision(dest)}

    @app.post(prefix)
    def change(request: Request, body: Change):
        user = current_member(request)
        with operation():
            fs = runtime.fs
            file = resolve(fs, user, body.path)
            if body.action not in ("mkdir", "create"):
                check(file, body.revision)
            if body.action == "mkdir":
                file.mkdir()
            elif body.action in ("save", "create"):
                data = body.text.encode()
                if len(data) > runtime.settings.max_upload_bytes:
                    raise HTTPException(413, "Файл слишком большой")
                write(file, data, body.action == "save")
                index(fs, user, file)
            elif body.action == "delete":
                if file.is_dir():
                    if any(file.iterdir()):
                        raise HTTPException(409, "Можно удалить только пустую папку")
                    file.rmdir()
                else:
                    file.unlink()
                    fs.index.remove_file(
                        "files/" + file.relative_to(fs.root).as_posix()
                    )
                return {}
            else:
                dest = resolve(fs, user, body.destination)
                if (
                    body.path.startswith("/me/")
                    and body.destination.startswith("/family/")
                    and not body.publish
                ):
                    raise HTTPException(403, "Подтвердите доступ для всей семьи")
                if dest.exists() or file in dest.parents:
                    raise HTTPException(409, "Проверьте имя и папку назначения")
                files = [
                    p
                    for p, info in walk(file, strict=True)
                    if stat.S_ISREG(info.st_mode)
                ]
                file.rename(dest)
                for old in files:
                    fs.index.remove_file("files/" + old.relative_to(fs.root).as_posix())
                    index(fs, user, dest / old.relative_to(file))
                file = dest
            return {"revision": revision(file)}
