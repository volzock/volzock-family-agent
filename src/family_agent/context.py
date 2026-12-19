from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

from family_agent.capabilities import CapabilityResolver
from family_agent.config import Settings
from family_agent.identity import Member
from family_agent.memory import MemoryStore
from family_agent.mcp_client import McpHub


SYSTEM_PROMPT = """Ты домашний семейный агент. Отвечай по-русски.
Работай классическим ReAct:
Thought: краткая мысль
Action: имя_инструмента
Action Input: JSON
После Observation продолжай, пока не будет:
Thought: ...
Final Answer: текст для человека

Правила:
- Не читай чужие личные заметки, чужие личные задачи и чужие папки.
- Чужой календарь только после разрешения владельца, без права менять.
- bash видит только /family и /me текущего человека.
- MCP и изменяющий bash ждут подтверждения.
- Навыки сначала смотри в каталоге, полный текст грузи через skill.
- Для свежих фактов из интернета сначала web_search, страницу читай через web_extract.
- Узкую работу можно отдать субагенту через subagent: agent и prompt.
"""


class ContextBuilder:
    def __init__(
        self,
        settings: Settings,
        memory: MemoryStore,
        capabilities: CapabilityResolver,
        mcp: McpHub,
    ):
        self.settings = settings
        self.memory = memory
        self.capabilities = capabilities
        self.mcp = mcp

    def build(
        self,
        member: Member,
        user_text: str,
        history: list[dict[str, str]],
        summary: str,
        mcp_tools: list[dict],
        scratch: list[dict[str, str]],
        tool_names: list[str] | None = None,
        agent=None,
        subagents: list[dict] | None = None,
        web_enabled: bool = True,
    ) -> list[dict[str, str]]:
        now = datetime.now(ZoneInfo(self.settings.timezone))
        people = self.memory.read(member.id, "family/people.md")
        household = self.memory.read(member.id, "family/household.md")
        skills = (
            self.capabilities.skills_for_agent(member.id, agent)
            if agent
            else self.capabilities.skills_for(member.id)
        )
        skill_lines = [
            f"- {skill.id}: {skill.name} — {skill.description}"
            for key, skill in skills.items()
            if ":" not in key
        ]
        mcp_lines = [
            f"- {tool['name']}: {tool.get('description', '')}"
            for tool in mcp_tools
            if not tool.get("unavailable")
        ]
        hits = self.memory.search(member.id, user_text, self.settings.memory_hits)
        hit_lines = [f"- {h['path']}: {h['snippet']}" for h in hits]
        messages = [
            {"role": "system", "content": SYSTEM_PROMPT},
            {
                "role": "system",
                "content": (
                    f"Агент: {agent.id if agent else 'family'}. "
                    f"{(agent.system if agent and agent.system else '')}"
                ).strip(),
            },
            {
                "role": "system",
                "content": (
                    f"Сейчас пишет: {member.name} ({member.id}), роль {member.role}.\n"
                    f"Разрешённые пути: /family и /me.\n"
                    f"Сейчас {now.isoformat(timespec='minutes')} ({self.settings.timezone}).\n"
                    + (
                        "Поиск в интернете включён."
                        if web_enabled
                        else "Поиск в интернете выключен. web_search и web_extract недоступны."
                    )
                ),
            },
            {"role": "system", "content": f"Семья:\n{people}\n\nДом:\n{household}"},
            {"role": "system", "content": "Навыки:\n" + ("\n".join(skill_lines) or "нет")},
            {"role": "system", "content": "MCP:\n" + ("\n".join(mcp_lines) or "нет")},
            {
                "role": "system",
                "content": "Субагенты:\n"
                + (
                    "\n".join(
                        f"- {item['id']}: {item.get('description', '')}"
                        for item in (subagents or [])
                    )
                    or "нет"
                ),
            },
            {
                "role": "system",
                "content": "Инструменты:\n" + ("\n".join(f"- {name}" for name in (tool_names or [])) or "нет"),
            },
            {"role": "system", "content": "Память по запросу:\n" + ("\n".join(hit_lines) or "нет совпадений")},
        ]
        if summary:
            messages.append({"role": "system", "content": f"Сводка прошлого диалога:\n{summary}"})
        messages.extend(history[-self.settings.recent_turns :])
        messages.append({"role": "user", "content": user_text})
        messages.extend(scratch)
        return messages
