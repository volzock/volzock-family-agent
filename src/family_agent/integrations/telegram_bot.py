from __future__ import annotations

import asyncio
from typing import Any

from aiogram import Bot, Dispatcher, F
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
)

from family_agent.core.runtime import AgentRuntime


async def send_answer(message, text):
    while len(text) > 4000:
        end = text.rfind("\n", 0, 4000)
        if end <= 0:
            end = 4000
        await message.answer(text[:end])
        text = text[end:].lstrip("\n")
    if text:
        await message.answer(text)


def _kb(item_id: str, prefix: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="Разрешить", callback_data=f"{prefix}:yes:{item_id}"),
                InlineKeyboardButton(text="Отклонить", callback_data=f"{prefix}:no:{item_id}"),
            ]
        ]
    )


async def run_telegram(runtime: AgentRuntime) -> None:
    token = runtime.settings.telegram_token
    if not token:
        return
    bot = Bot(token)
    dp = Dispatcher()

    async def send_member(member, text: str, markup=None) -> None:
        if member.telegram_user_id:
            await bot.send_message(member.telegram_user_id, text, reply_markup=markup)

    loop = asyncio.get_running_loop()

    def notify_on_loop(member_id: str, kind: str, payload: dict[str, Any]) -> None:
        member = runtime.identity.family.by_id(member_id)
        if not member.telegram_user_id:
            return
        text = payload.get("text") or kind
        markup = None
        if kind == "hitl":
            markup = _kb(payload["id"], "hitl")
        if kind == "calendar_request":
            markup = _kb(payload.get("requester") or payload["id"], "cal")
        asyncio.run_coroutine_threadsafe(send_member(member, text, markup), loop)

    runtime.on_notify(notify_on_loop)

    @dp.message(F.document | F.photo)
    async def on_file(message: Message) -> None:
        member = runtime.identity.family.by_telegram(message.from_user.id)
        if not member:
            await message.answer("Вас нет в семейном списке.")
            return
        if message.document:
            file = await bot.get_file(message.document.file_id)
            name = message.document.file_name or "document.bin"
        else:
            photo = message.photo[-1]
            file = await bot.get_file(photo.file_id)
            name = "photo.jpg"
        buf = await bot.download_file(file.file_path)
        data = buf.read()
        virtual = runtime.fs.save_upload(member.id, name, data)
        reply = await asyncio.to_thread(runtime.reply, member.id, f"Я загрузил файл {virtual}")
        await send_answer(message, reply.text)

    @dp.message()
    async def on_text(message: Message) -> None:
        if not message.from_user or not message.text:
            return
        member = runtime.identity.family.by_telegram(message.from_user.id)
        if not member:
            await message.answer("Вас нет в семейном списке.")
            return
        reply = await asyncio.to_thread(runtime.reply, member.id, message.text)
        await send_answer(message, reply.text)
        for item in reply.files:
            pending = runtime.sessions.get_pending_file(item["id"])
            if pending:
                from aiogram.types import FSInputFile

                await message.answer_document(FSInputFile(pending["path"], filename=pending["filename"]))

    @dp.callback_query(F.data.startswith("hitl:"))
    async def on_hitl(query: CallbackQuery) -> None:
        member = runtime.identity.family.by_telegram(query.from_user.id)
        if not member or not query.data:
            return
        _, decision, item_id = query.data.split(":", 2)
        runtime.resolve_hitl(item_id, member.id, decision == "yes")
        await query.answer("Принято")
        if query.message:
            await query.message.edit_reply_markup(reply_markup=None)

    @dp.callback_query(F.data.startswith("cal:"))
    async def on_cal(query: CallbackQuery) -> None:
        member = runtime.identity.family.by_telegram(query.from_user.id)
        if not member or not query.data:
            return
        _, decision, requester = query.data.split(":", 2)
        if decision == "yes":
            runtime.calendar_acl.grant(member.id, viewer_id=requester)
        else:
            runtime.calendar_acl.deny(member.id, requester)
        await query.answer("Принято")
        if query.message:
            await query.message.edit_reply_markup(reply_markup=None)

    await dp.start_polling(bot)
