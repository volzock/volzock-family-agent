from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Callable
from uuid import uuid4
from zoneinfo import ZoneInfo

from family_agent.bash import JailedBash
from family_agent.calendar_acl import CalendarAcl
from family_agent.calendar_store import CalendarStore
from family_agent.capabilities import CapabilityResolver
from family_agent.config import Settings, load_settings
from family_agent.context import ContextBuilder
from family_agent.digest import DigestBuilder
from family_agent.filesystem import FamilyFilesystem
from family_agent.hitl import HitlStore
from family_agent.identity import IdentityStore
from family_agent.index import MemoryIndex
from family_agent.llm import ChatModel, OpenAIChat
from family_agent.mcp_client import McpHub, run_async
from family_agent.memory import MemoryStore
from family_agent.react import ReactLoop
from family_agent.session import SessionStore
from family_agent.shares import ShareStore
from family_agent.shopping import ShoppingList
from family_agent.tasks import TaskStore
from family_agent.tools import ToolBelt


TIME_RE = __import__("re").compile(r"^([01]?\d|2[0-3]):([0-5]\d)$")


@dataclass
class AgentReply:
    text: str
    files: list[dict[str, str]] = field(default_factory=list)
    notices: list[dict[str, Any]] = field(default_factory=list)
    hitl: list[dict[str, Any]] = field(default_factory=list)


class AgentRuntime:
    def __init__(self, settings: Settings | None = None, model: ChatModel | None = None):
        self.settings = settings or load_settings()
        self.identity = IdentityStore(self.settings)
        self.index = MemoryIndex(self.settings.index_path)
        self.calendar_acl = CalendarAcl(self.settings.calendar_acl)
        self.memory = MemoryStore(self.settings, self.index, self.calendar_acl)
        self.memory.rebuild()
        self.shopping = ShoppingList(self.memory)
        self.calendar = CalendarStore(self.memory, self.calendar_acl)
        self.tasks = TaskStore(self.memory)
        self.fs = FamilyFilesystem(self.settings, self.index)
        self.bash = JailedBash(self.settings, self.fs)
        self.shares = ShareStore(self.settings.shares_yaml)
        self.capabilities = CapabilityResolver(self.settings, self.shares)
        self.mcp = McpHub()
        self.hitl = HitlStore(self.settings)
        self.sessions = SessionStore(self.settings)
        self.model = model or OpenAIChat(self.settings)
        self.digest = DigestBuilder(self.settings, self.calendar, self.tasks)
        self.notify_hooks: list[Callable[[str, str, dict], None]] = []
        self.tools = ToolBelt(
            settings=self.settings,
            identity=self.identity,
            memory=self.memory,
            shopping=self.shopping,
            calendar=self.calendar,
            calendar_acl=self.calendar_acl,
            tasks=self.tasks,
            fs=self.fs,
            bash=self.bash,
            capabilities=self.capabilities,
            shares=self.shares,
            mcp=self.mcp,
            reminder_cb=self._set_reminder,
            notify_cb=self._notify,
        )
        self.context = ContextBuilder(self.settings, self.memory, self.capabilities, self.mcp)
        self.tools.subagent_cb = self._run_subagent
        self.loop = ReactLoop(self.model, self.tools)
        self.reminders: list[dict[str, Any]] = []
        for member in self.identity.family.members:
            self.fs.ensure_member(member.id)

    def on_notify(self, hook: Callable[[str, str, dict], None]) -> None:
        self.notify_hooks.append(hook)

    def _notify(self, member_id: str, kind: str, payload: dict) -> None:
        self.sessions.add_notice(member_id, kind, json.dumps(payload, ensure_ascii=False))
        for hook in self.notify_hooks:
            hook(member_id, kind, payload)

    def _set_reminder(self, member_id: str, text: str, fire_at: str | None) -> str:
        item = {
            "id": uuid4().hex[:10],
            "member_id": member_id,
            "text": text,
            "fire_at": fire_at or datetime.now(ZoneInfo(self.settings.timezone)).isoformat(),
            "delivered": False,
        }
        self.reminders.append(item)
        self.sessions.conn.execute(
            "INSERT INTO reminders(id, member_id, audience, fire_at, text) VALUES (?, ?, ?, ?, ?)",
            (item["id"], member_id, member_id, item["fire_at"], text),
        )
        self.sessions.conn.commit()
        return f"напоминание поставлено на {item['fire_at']}"

    def reply(
        self,
        member_id: str,
        text: str,
        auto_approve: bool = False,
        chat_id: str | None = None,
        agent_id: str | None = None,
        web_search: bool | None = None,
    ) -> AgentReply:
        member = self.identity.family.by_id(member_id)
        if agent_id:
            self.sessions.select_agent(member_id, agent_id)
        if not chat_id:
            selected = agent_id or self.sessions.selected_agent(member_id) or self.capabilities.default_agent_id(member_id)
            existing = self.sessions.list_chats(member_id, selected)
            chat_id = existing[0]["id"] if existing else self.sessions.create_chat(member_id, agent_id=selected)["id"]
        chat_id = self.sessions.ensure_chat(member_id, chat_id)
        chat = self.sessions.get_chat(member_id, chat_id)
        if web_search is not None:
            chat = self.sessions.set_web_search(member_id, chat_id, web_search)
        web_enabled = bool(chat.get("web_search", 1))
        agent = self.capabilities.resolve_agent(member_id, chat.get("agent_id") or agent_id)
        notices = self.sessions.pop_notices(member_id)
        pending_digest = None
        if member.pending_digest:
            pending_digest = member.pending_digest
            member.pending_digest = None
            self.identity.save()

        handled = self._handle_agent_command(member_id, text) or self._handle_builtin_reply(member_id, text)
        if handled:
            self.sessions.add(member_id, "user", text, chat_id)
            self.sessions.add(member_id, "assistant", handled, chat_id)
            extra = f"\n\n{pending_digest}" if pending_digest else ""
            return AgentReply(text=handled + extra, notices=notices, hitl=self.hitl.pending_for(member_id))

        if not member.morning_digest_time and member.morning_digest_enabled:
            asked = self.sessions.history(member_id, 4, chat_id)
            waiting = any("Во сколько присылать план на день?" in m["content"] for m in asked)
            if waiting and TIME_RE.match(text.strip()):
                member.morning_digest_time = text.strip()
                self.identity.save()
                answer = f"Хорошо, буду присылать план в {member.morning_digest_time}."
                self.sessions.add(member_id, "user", text, chat_id)
                self.sessions.add(member_id, "assistant", answer, chat_id)
                return AgentReply(text=answer, notices=notices)
            if not waiting:
                question = "Во сколько присылать план на день? Например, 7:30"
                self.sessions.add(member_id, "user", text, chat_id)
                self.sessions.add(member_id, "assistant", question, chat_id)
                return AgentReply(text=question, notices=notices)

        mcp_tools = []
        try:
            servers = self.capabilities.mcp_servers_for_agent(member_id, agent)
            mcp_tools = run_async(self.mcp.refresh(servers))
        except Exception:
            mcp_tools = []

        self.tools.current_agent = agent
        self.tools.allow_subagent = agent.mode in {"primary", "all"}
        self.tools.web_enabled = web_enabled
        subagents = [
            {"id": key, "description": spec.description}
            for key, spec in self.capabilities.agents_for(member_id).items()
            if spec.mode in {"subagent", "all"} and not spec.hidden
        ]
        self.sessions.compact_if_needed(member_id, self.model, chat_id)
        history = self.sessions.history(member_id, self.settings.recent_turns, chat_id)
        messages = self.context.build(
            member,
            text,
            history,
            self.sessions.summary(member_id, chat_id),
            mcp_tools,
            [],
            self.tools.names(mcp_tools),
            agent,
            subagents if self.tools.allow_subagent else [],
            web_enabled,
        )
        try:
            result = self.loop.run(
                member_id,
                messages,
                mcp_tools,
                auto_approve=auto_approve,
                hitl_waiter=None if auto_approve else self._wait_hitl,
                max_steps=agent.steps,
            )
        finally:
            self.tools.current_agent = None
            self.tools.allow_subagent = True
            self.tools.web_enabled = True
        self.sessions.add(member_id, "user", text, chat_id)
        self.sessions.add(member_id, "assistant", result.answer, chat_id)
        files = []
        for item in result.outbound_files:
            file_id = uuid4().hex[:10]
            self.sessions.add_pending_file(file_id, member_id, item["path"], item["name"])
            files.append({"id": file_id, "name": item["name"], "url": f"/api/files/{file_id}"})
        answer = result.answer
        if pending_digest:
            answer = pending_digest + "\n\n" + answer
        return AgentReply(
            text=answer,
            files=files,
            notices=notices,
            hitl=self.hitl.pending_for(member_id),
        )

    def _wait_hitl(self, member_id: str, approver_id: str, kind: str, payload: dict) -> str:
        item = self.hitl.create(member_id, approver_id, kind, payload)
        self._notify(
            approver_id,
            "hitl",
            {
                "id": item["id"],
                "kind": kind,
                "text": self._hitl_text(kind, payload),
                "payload": payload,
            },
        )
        deadline = time.time() + self.settings.hitl_timeout_sec
        while time.time() < deadline:
            current = self.hitl.get(item["id"])
            if current["status"] != "pending":
                return current["status"]
            time.sleep(0.4)
        self.hitl.expire_old()
        return "expired"

    def _hitl_text(self, kind: str, payload: dict) -> str:
        if kind == "bash":
            return f"Агент хочет изменить файлы командой: {payload.get('args', {}).get('command')}"
        if kind == "agent":
            return f"Агент хочет добавить семейного агента {payload.get('args', {}).get('id')}"
        return f"Агент хочет вызвать {payload.get('tool')} с аргументами {payload.get('args')}"

    def resolve_hitl(self, item_id: str, approver_id: str, approved: bool) -> dict:
        return self.hitl.resolve(item_id, approver_id, approved)

    def _handle_agent_command(self, member_id: str, text: str) -> str | None:
        stripped = text.strip()
        if stripped in {"/agents", "/agent"}:
            lines = []
            current = self.sessions.selected_agent(member_id)
            for agent_id, spec in self.capabilities.agents_for(member_id).items():
                if spec.hidden or spec.mode == "subagent":
                    continue
                mark = "*" if agent_id == current else "-"
                lines.append(f"{mark} {agent_id}: {spec.description}")
            return "Агенты:\n" + "\n".join(lines) + "\nЧтобы выбрать: /agent имя"
        if stripped.startswith("/agent "):
            agent_id = stripped.split(" ", 1)[1].strip()
            spec = self.capabilities.agents_for(member_id).get(agent_id)
            if not spec or spec.mode == "subagent":
                return f"Агент {agent_id} недоступен как основной"
            self.sessions.select_agent(member_id, agent_id)
            return f"Теперь отвечает {agent_id}: {spec.description}"
        return None

    def _handle_builtin_reply(self, member_id: str, text: str) -> str | None:
        lowered = text.strip().lower()
        pending = self.calendar_acl.pending_for(member_id)
        if pending and lowered in {"да", "разрешаю", "разрешить"}:
            req = pending[0]
            self.calendar_acl.grant(member_id, viewer_id=req["requester"])
            return "Доступ на просмотр открыт."
        if pending and lowered in {"нет", "не разрешаю", "отклонить"}:
            req = pending[0]
            self.calendar_acl.deny(member_id, req["requester"])
            return "Запрос отклонён."
        hitl_pending = self.hitl.pending_for(member_id)
        if hitl_pending and lowered in {"разрешить", "да"}:
            self.hitl.resolve(hitl_pending[0]["id"], member_id, True)
            return "Разрешила действие." if member_id == "mama" else "Разрешил действие."
        if hitl_pending and lowered in {"отклонить", "нет"}:
            self.hitl.resolve(hitl_pending[0]["id"], member_id, False)
            return "Действие отклонено."
        return None

    def _run_subagent(self, member_id: str, agent_id: str, prompt: str) -> str:
        spec = self.capabilities.resolve_agent(member_id, agent_id)
        if spec.mode not in {"subagent", "all"}:
            return f"Агент {agent_id} нельзя запускать как субагента"
        member = self.identity.family.by_id(member_id)
        mcp_tools = []
        try:
            servers = self.capabilities.mcp_servers_for_agent(member_id, spec)
            mcp_tools = run_async(self.mcp.refresh(servers))
        except Exception:
            mcp_tools = []
        previous_agent = self.tools.current_agent
        previous_allow = self.tools.allow_subagent
        previous_web = self.tools.web_enabled
        previous_files = list(self.tools.outbound_files)
        self.tools.current_agent = spec
        self.tools.allow_subagent = False
        try:
            messages = self.context.build(
                member,
                prompt,
                [],
                "",
                mcp_tools,
                [],
                self.tools.names(mcp_tools),
                spec,
                [],
                previous_web,
            )
            result = self.loop.run(
                member_id,
                messages,
                mcp_tools,
                auto_approve=False,
                hitl_waiter=self._wait_hitl,
                max_steps=spec.steps,
            )
            self.tools.outbound_files = previous_files + result.outbound_files
            return result.answer
        finally:
            self.tools.current_agent = previous_agent
            self.tools.allow_subagent = previous_allow
            self.tools.web_enabled = previous_web

    def due_reminders(self) -> list[dict[str, Any]]:
        now = datetime.now(ZoneInfo(self.settings.timezone)).isoformat()
        rows = self.sessions.conn.execute(
            "SELECT * FROM reminders WHERE delivered = 0 AND fire_at <= ?",
            (now,),
        ).fetchall()
        items = [dict(row) for row in rows]
        for item in items:
            self.sessions.conn.execute(
                "UPDATE reminders SET delivered = 1 WHERE id = ?", (item["id"],)
            )
        self.sessions.conn.commit()
        return items
