from __future__ import annotations

import time
from typing import Protocol

from openai import OpenAI
from opentelemetry import metrics, trace

from family_agent.config import Settings


class ChatModel(Protocol):
    def complete(self, messages: list[dict[str, str]]) -> str: ...


class OpenAIChat:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.model = settings.openai_model
        self.tokens = 0
        self.client = OpenAI(api_key=settings.openai_api_key or "missing", base_url=settings.openai_base_url)

    def complete(self, messages: list[dict[str, str]]) -> str:
        meter = metrics.get_meter("family")
        start = time.monotonic()
        with trace.get_tracer("family").start_as_current_span(
            "llm.complete", record_exception=False, set_status_on_exception=False
        ) as span:
            try:
                response = self.client.chat.completions.create(
                    model=self.model,
                    messages=[{"role": m["role"], "content": m["content"]} for m in messages],
                )
            except Exception:
                span.set_status(trace.StatusCode.ERROR)
                meter.create_counter("family_llm_errors").add(1)
                raise
            finally:
                meter.create_histogram("family_llm_duration", unit="s").record(time.monotonic() - start)
            if response.usage:
                self.tokens += response.usage.total_tokens
                meter.create_counter("family_llm_tokens").add(response.usage.total_tokens)
        return response.choices[0].message.content or ""


class ScriptedChat:
    def __init__(self, replies: list[str]):
        self.replies = list(replies)

    def complete(self, messages: list[dict[str, str]]) -> str:
        if not self.replies:
            return "Thought: готово\nFinal Answer: ок"
        return self.replies.pop(0)
