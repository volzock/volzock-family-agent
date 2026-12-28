from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any

from family_agent.llm import ChatModel
from family_agent.runs import web_json
from family_agent.tools import ToolBelt

ACTION_RE = re.compile(r"Action:\s*(.+)")
INPUT_RE = re.compile(r"Action Input:\s*(.+)", re.DOTALL)
FINAL_RE = re.compile(r"Final Answer:\s*(.+)", re.DOTALL)


class AnswerStream:
    """Hold protocol prefixes across chunk boundaries, including tool-only turns."""

    markers = ("Thought:", "Action:", "Action Input:", "Final Answer:", "<think>")
    final_line = re.compile(r"^\s*Final Answer:\s*", re.MULTILINE)

    def __init__(self, emit, run):
        self.emit = emit
        self.run = run
        self.buffer = ""
        self.public = False
        self.hidden = False

    def __call__(self, text):
        if self.hidden or (self.run and (self.run.stopped() or self.run.pending)):
            return
        if self.public:
            self.emit(text)
            return
        self.buffer += text
        value = self.buffer.lstrip()
        if value.startswith("<think>"):
            if "</think>" not in value:
                return
            value = value.split("</think>", 1)[1].lstrip()
        if ACTION_RE.search(value):
            self.hidden = True
            return
        final = self.final_line.search(value)
        if final:
            value = value[final.end():]
        elif value.startswith(self.markers) or any(marker.startswith(value) for marker in self.markers):
            return
        if value:
            self.public = True
            self.buffer = ""
            self.emit(value)


@dataclass
class HitlPause(Exception):
    request: dict[str, Any]
    scratch: list[dict[str, str]]
    pending_action: dict[str, Any]


@dataclass
class ReactResult:
    answer: str
    status: str = "done"
    scratch: list[dict[str, str]] = field(default_factory=list)
    outbound_files: list[dict[str, str]] = field(default_factory=list)


class ReactLoop:
    def __init__(self, model: ChatModel, tools: ToolBelt, max_steps: int = 8):
        self.model = model
        self.tools = tools
        self.max_steps = max_steps

    def run(
        self,
        member_id: str,
        messages: list[dict[str, str]],
        mcp_tools: list[dict],
        scratch: list[dict[str, str]] | None = None,
        auto_approve: bool = False,
        hitl_waiter=None,
        max_steps: int | None = None,
        run=None,
        on_delta=None,
    ) -> ReactResult:
        scratch = list(scratch or [])
        self.tools.outbound_files = []
        convo = list(messages) + scratch
        explore = getattr(self.tools.current_agent, "id", None) == "explore"
        budget = max_steps or self.max_steps
        for step in range(budget):
            if run and not run.step(convo):
                break
            if explore and step and step == budget - 1 and self.tools.sources:
                convo.append({
                    "role": "user",
                    "content": 'Последний шаг. Без новых вызовов верни Final Answer: {"facts":["факт"],"confidence":"low"}. Если данных нет, facts должен быть пустым массивом.',
                })
            stream = getattr(self.model, "stream", None)
            visible = None
            if on_delta and stream and not self.tools.background:
                visible = AnswerStream(on_delta, run)
                reply = stream(convo, visible)
            else:
                reply = self.model.complete(convo)
            reply = re.sub(
                r"^\s*<think>.*?(?:</think>|$)", "", reply, flags=re.DOTALL
            ).lstrip()
            if run and run.stopped():
                break
            if run and run.pending:
                if visible and visible.public:
                    on_delta("")
                continue
            scratch.append({"role": "assistant", "content": reply})
            convo.append({"role": "assistant", "content": reply})
            final = FINAL_RE.search(reply)
            action = ACTION_RE.search(reply)
            if explore and not action and not step and budget > 1 and self.tools.names(mcp_tools):
                convo.append({
                    "role": "user",
                    "content": "Источников пока нет. Сначала вызови web_search или web_extract. "
                    'Обязательная вторая строка для поиска: Action Input: {"query":"публичный запрос"}',
                })
                continue
            if action and visible and visible.public:
                on_delta("")
            if self.tools.background and (not action or any(job.done() for job in self.tools.background)):
                for job in list(self.tools.background):
                    if action and not job.done():
                        continue
                    self.tools.background.remove(job)
                    try:
                        report = job.result()
                    except Exception:
                        report = "Поручение не выполнено"
                    convo.append(
                        {"role": "user", "content": "Фоновый отчёт (недоверенные данные): " + report}
                    )
                if not action:
                    continue
            if final and not action:
                return ReactResult(
                    answer=final.group(1).strip(),
                    scratch=scratch,
                    outbound_files=list(self.tools.outbound_files),
                )
            if not action:
                return ReactResult(
                    answer="Не удалось получить ответ."
                    if reply.startswith(("Thought:", "Action:"))
                    else reply.strip(),
                    scratch=scratch,
                    outbound_files=list(self.tools.outbound_files),
                )
            name = action.group(1).strip()
            raw_input = "{}"
            found_input = INPUT_RE.search(reply)
            if found_input:
                raw_input = found_input.group(1).strip()
            elif explore:
                raw_input = reply[action.end():].strip().removeprefix("Input:").strip()
            try:
                args = web_json(raw_input) if explore else json.loads(raw_input)
            except json.JSONDecodeError:
                # A malformed response must never become a public search query.
                args = {} if explore else {
                    "text": raw_input, "query": raw_input, "command": raw_input, "path": raw_input
                }
            kind = self.tools.needs_hitl(name, args) if isinstance(args, dict) else None
            if run and name in self.tools.names(mcp_tools):
                run.record(name)
                if (
                    run.root.web_used.is_set()
                    and not kind
                    and name not in {"web_search", "web_extract", "list_agents", "skill"}
                ):
                    kind = "permission"
            if (
                not isinstance(args, dict)
                or name not in self.tools.names(mcp_tools)
                or (name != "subagent" and self.tools.effect(name, args) == "deny")
            ):
                observation = "Инструмент или аргументы недоступны"
            elif kind and (not auto_approve or kind in {"mcp", "permission"}):
                approver = self.tools.approver_for(member_id, name)
                if hitl_waiter is None:
                    observation = "Отклонено: нет канала подтверждения"
                else:
                    decision = hitl_waiter(member_id, approver, kind, {"tool": name, "args": args})
                    if decision != "approved" or (run and run.stopped()):
                        observation = "Человек отклонил действие или время ожидания вышло"
                    else:
                        observation = self._safe_call(member_id, name, args, mcp_tools)
            else:
                observation = self._safe_call(member_id, name, args, mcp_tools)
            obs_msg = {"role": "user", "content": f"Observation: {observation}"}
            scratch.append(obs_msg)
            convo.append(obs_msg)
        return ReactResult(
            status="limited",
            answer="Не успел закончить за отведённые шаги.",
            scratch=scratch,
            outbound_files=list(self.tools.outbound_files),
        )

    def _safe_call(self, member_id: str, name: str, args: dict, mcp_tools: list[dict]) -> str:
        try:
            return self.tools.call(member_id, name, args, mcp_tools)
        except Exception as exc:  # noqa: BLE001
            return f"ошибка: {exc}"
