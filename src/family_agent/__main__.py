from __future__ import annotations

import asyncio
import threading

import uvicorn

from family_agent.api import create_app
from family_agent.config.settings import load_settings
from family_agent.core.runtime import AgentRuntime
from family_agent.integrations.telegram_bot import run_telegram
from family_agent.planning.scheduler import FamilyScheduler


def main() -> None:
    settings = load_settings()
    runtime = AgentRuntime(settings)
    app = create_app(runtime)

    loop_holder: dict[str, asyncio.AbstractEventLoop] = {}

    def send_text(member, text: str) -> None:
        if not member.telegram_user_id or not settings.telegram_token:
            member.pending_digest = text
            runtime.identity.save()
            return

        async def _send() -> None:
            from aiogram import Bot

            bot = Bot(settings.telegram_token)
            try:
                await bot.send_message(member.telegram_user_id, text)
            finally:
                await bot.session.close()

        loop = loop_holder.get("loop")
        if loop and loop.is_running():
            asyncio.run_coroutine_threadsafe(_send(), loop)
        else:
            asyncio.run(_send())

    scheduler = FamilyScheduler(runtime, send_text)
    scheduler.start()

    def telegram_thread() -> None:
        if not settings.telegram_token:
            return
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        loop_holder["loop"] = loop
        loop.run_until_complete(run_telegram(runtime))

    threading.Thread(target=telegram_thread, daemon=True).start()
    uvicorn.run(app, host=settings.host, port=settings.port)


if __name__ == "__main__":
    main()
