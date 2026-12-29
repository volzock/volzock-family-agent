"""Telegram adapter. Only private chats with a registered sender can use the API."""

import asyncio
import os
from contextlib import asynccontextmanager, suppress

import httpx
from aiogram import Bot, Dispatcher, F
from aiogram.types import BufferedInputFile
from fastapi import FastAPI, Request
from itsdangerous import URLSafeSerializer

from family_agent.api import COOKIE
from family_agent.integrations.telegram_bot import _kb, send_answer

from .client import rpc, url
from .server import principal


def application():
    token = os.getenv("TELEGRAM_BOT_TOKEN")
    bot = Bot(token) if token else None
    dp = Dispatcher()
    signer = URLSafeSerializer(os.environ["SESSION_SECRET"], salt="family-agent")

    @asynccontextmanager
    async def lifespan(app):
        if not bot:
            yield
            return
        task = asyncio.create_task(dp.start_polling(bot, handle_signals=False))
        try:
            yield
        finally:
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task

    app = FastAPI(lifespan=lifespan)

    @app.post("/internal/notify")
    async def notify(request: Request, body: dict):
        sender, user, _ = principal(request, "telegram")
        if sender != "notifications":
            raise PermissionError()
        if bot:
            members = await asyncio.to_thread(rpc, "identity", "members")
            member = next((m for m in members if m["id"] == user), None)
            if member and member["telegram_user_id"]:
                kind, payload = body["kind"], body["payload"]
                markup = None
                if kind == "hitl":
                    markup = _kb(payload["id"], "hitl")
                if kind == "calendar_request":
                    markup = _kb(payload["requester"], "cal")
                await bot.send_message(
                    member["telegram_user_id"],
                    payload.get("text", kind),
                    reply_markup=markup,
                )
        return {"ok": True}

    async def session(person):
        members = await asyncio.to_thread(rpc, "identity", "members")
        for member in members:
            if person.id == member["telegram_user_id"]:
                auth = await asyncio.to_thread(
                    rpc,
                    "identity",
                    "telegram_session",
                    member["id"],
                    telegram_id=person.id,
                )
                cookie = signer.dumps(
                    {"member_id": member["id"], "version": auth["version"]}
                )
                return httpx.AsyncClient(
                    base_url=url("gateway"),
                    cookies={COOKIE: cookie},
                    timeout=360,
                    trust_env=False,
                )

    @dp.message(F.chat.type == "private")
    async def message(msg):
        client = await session(msg.from_user)
        if not client:
            return await msg.answer("Вас нет в семейном списке.")
        async with client:
            if msg.document or msg.photo:
                f = msg.document or msg.photo[-1]
                data = await bot.download(f)
                response = await client.post(
                    "/api/upload",
                    files={
                        "file": (getattr(f, "file_name", None) or "photo.jpg", data)
                    },
                )
            elif msg.text:
                response = await client.post("/api/chat", json={"text": msg.text})
            else:
                return
            if response.is_error:
                return await msg.answer("Сервис временно недоступен")
            reply = response.json()
            await send_answer(msg, reply["text"])
            for item in reply["files"]:
                file = await client.get(item["url"])
                if file.is_success:
                    await msg.answer_document(
                        BufferedInputFile(file.content, filename=item["name"])
                    )

    @dp.callback_query()
    async def approve(query):
        client = await session(query.from_user)
        if not client:
            return
        async with client:
            kind, choice, id = query.data.split(":", 2)
            route = {"cal": "calendar-requests", "hitl": "hitl"}[kind]
            response = await client.post(
                f"/api/{route}/{id}", json={"approved": choice == "yes"}
            )
            await query.answer(
                "Принято" if response.is_success else "Действие недоступно"
            )
            if response.is_success and query.message:
                await query.message.edit_reply_markup(reply_markup=None)

    return app
