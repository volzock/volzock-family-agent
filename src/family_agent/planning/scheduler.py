from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

from apscheduler.schedulers.background import BackgroundScheduler

from family_agent.core.runtime import AgentRuntime


class FamilyScheduler:
    def __init__(self, runtime: AgentRuntime, send_text):
        self.runtime = runtime
        self.send_text = send_text
        self.scheduler = BackgroundScheduler(timezone=runtime.settings.timezone)
        self._digest_marks: set[str] = set()

    def start(self) -> None:
        self.scheduler.add_job(self.tick, "interval", seconds=20, id="tick")
        self.scheduler.start()

    def tick(self) -> None:
        now = datetime.now(ZoneInfo(self.runtime.settings.timezone))
        hhmm = now.strftime("%H:%M")
        today = now.date().isoformat()
        for member in self.runtime.identity.family.members:
            if not member.morning_digest_enabled or not member.morning_digest_time:
                continue
            if member.morning_digest_time != hhmm:
                continue
            mark = f"{member.id}:{today}:{hhmm}"
            if mark in self._digest_marks:
                continue
            self._digest_marks.add(mark)
            text = self.runtime.digest.build(member)
            if member.telegram_user_id:
                self.send_text(member, text)
            else:
                member.pending_digest = text
                self.runtime.identity.save()
        for reminder in self.runtime.due_reminders():
            member = self.runtime.identity.family.by_id(reminder["member_id"])
            self.send_text(member, f"Напоминание: {reminder['text']}")
