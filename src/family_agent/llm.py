from __future__ import annotations

from typing import Protocol

from openai import OpenAI

from family_agent.config import Settings


class ChatModel(Protocol):
    def complete(self, messages: list[dict[str, str]]) -> str: ...


class OpenAIChat:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.client = OpenAI(api_key=settings.openai_api_key or "missing", base_url=settings.openai_base_url)

    def complete(self, messages: list[dict[str, str]]) -> str:
        response = self.client.chat.completions.create(
            model=self.settings.openai_model,
            messages=messages,
            temperature=0.2,
        )
        return response.choices[0].message.content or ""


class ScriptedChat:
    def __init__(self, replies: list[str]):
        self.replies = list(replies)

    def complete(self, messages: list[dict[str, str]]) -> str:
        if not self.replies:
            return "Thought: готово\nFinal Answer: ок"
        return self.replies.pop(0)
