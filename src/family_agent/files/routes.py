from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse


def install(app: FastAPI, runtime, current_member):
    @app.post("/api/upload")
    def upload(
        request: Request,
        file: UploadFile,
        path: str | None = Form(None),
        personal: bool = Form(False),
        chat_id: str | None = Form(None),
    ):
        member_id = current_member(request)
        if chat_id:
            runtime.sessions.get_chat(member_id, chat_id)
        data = file.file.read(runtime.settings.max_upload_bytes + 1)
        if runtime.distributed:
            from uuid import uuid4

            from family_agent.services.uploads import upload as store_upload

            return store_upload(
                runtime,
                member_id,
                request.headers.get("idempotency-key") or uuid4().hex,
                chat_id,
                file.filename or "file.bin",
                data,
                path,
                personal,
            )
        virtual = runtime.fs.save_upload(
            member_id, file.filename or "file.bin", data, dest_virtual=path, personal=personal
        )
        try:
            reply = runtime.reply(member_id, f"Я загрузил файл {virtual}", chat_id=chat_id)
        except KeyError as exc:
            raise HTTPException(404, str(exc)) from exc
        return {
            "path": virtual,
            "text": reply.text,
            "files": reply.files,
            "chat_id": runtime.sessions.ensure_chat(member_id, chat_id),
        }

    @app.get("/api/files/{file_id}")
    def download(file_id: str, request: Request):
        member_id = current_member(request)
        item = runtime.sessions.get_pending_file(file_id)
        if not item or item["member_id"] != member_id:
            raise HTTPException(404, "Файл не найден")
        path = Path(item["path"])
        runtime.fs.assert_allowed(member_id, path)
        return FileResponse(path, filename=item["filename"])
