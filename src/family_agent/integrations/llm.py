from __future__ import annotations

import asyncio
import ipaddress
import json
import time
from typing import Protocol

import httpx
from openai import APIConnectionError, AsyncOpenAI, OpenAI
from opentelemetry import metrics, trace

from family_agent.config.settings import Settings


class ChatModel(Protocol):
    def complete(self, messages: list[dict[str, str]]) -> str: ...


async def read_completion(response, on_delta):
    """Read OpenAI SSE, ignoring reasoning and tool metadata."""
    if "application/json" in response.headers.get("content-type", ""):
        await response.aread()
        data = response.json()
        return data["choices"][0]["message"]["content"], (data.get("usage") or {}).get(
            "total_tokens", 0
        )

    parts = []
    tokens = 0
    finished = False
    async for line in response.aiter_lines():
        if not line.startswith("data:"):
            continue
        data = line[5:].strip()
        if data == "[DONE]":
            finished = True
            break
        chunk = json.loads(data)
        if "error" in chunk:
            raise ValueError("Ошибка генерации")
        tokens = (chunk.get("usage") or {}).get("total_tokens") or tokens
        for choice in chunk.get("choices", []):
            if choice.get("index", 0) != 0:
                continue
            content = (choice.get("delta") or {}).get("content")
            if content:
                parts.append(content)
                if on_delta:
                    on_delta(content)
            if choice.get("finish_reason"):
                finished = True
    if not finished or not parts:
        raise ValueError("Поток модели прерван или пуст")
    return "".join(parts), tokens


def local_connection(base_url, *, asynchronous=False):
    """Retry TCP establishment only. Never replay a LAN inference after sending the POST."""
    try:
        address = ipaddress.ip_address(httpx.URL(base_url).host)
    except ValueError:
        return {}
    if not address.is_private or address.is_loopback:
        return {}
    timeout = httpx.Timeout(180, connect=15, write=30, pool=15)
    if asynchronous:
        client = httpx.AsyncClient(transport=httpx.AsyncHTTPTransport(retries=2), timeout=timeout)
    else:
        client = httpx.Client(transport=httpx.HTTPTransport(retries=2), timeout=timeout)
    return {"http_client": client, "timeout": timeout, "max_retries": 0}


class ModelUnavailable(RuntimeError):
    pass


class OpenAIChat:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.model = settings.openai_model
        self.tokens = 0
        self.provider = None
        self.stopped = None
        self.client = OpenAI(
            api_key=settings.openai_api_key or "missing",
            base_url=settings.openai_base_url,
            **local_connection(settings.openai_base_url),
        )

    def complete(self, messages: list[dict[str, str]]) -> str:
        return self._generate(messages, None)

    def stream(self, messages, on_delta):
        return self._generate(messages, on_delta)

    async def _stream_completion(self, payload, on_delta):
        payload["stream"] = on_delta is not None
        if self.provider:
            from family_agent.integrations.providers import stream_provider

            return await stream_provider(
                self.provider, payload, lambda response: read_completion(response, on_delta)
            )
        async with AsyncOpenAI(
            api_key=self.client.api_key,
            base_url=self.client.base_url,
            **local_connection(str(self.client.base_url), asynchronous=True),
        ) as client:
            completions = client.chat.completions.with_streaming_response
            async with completions.create(**payload) as response:
                return await read_completion(response.http_response, on_delta)

    async def _cancellable(self, payload, on_delta):
        # Cancel the HTTP read even when the provider has yet to send a token.
        task = asyncio.create_task(self._stream_completion(payload, on_delta))
        while not task.done():
            if self.stopped and self.stopped():
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
                return "", 0
            await asyncio.wait([task], timeout=0.08)
        return task.result()

    def _generate(self, messages, on_delta):
        meter = metrics.get_meter("family")
        start = time.monotonic()
        with trace.get_tracer("family").start_as_current_span(
            "llm.complete", record_exception=False, set_status_on_exception=False
        ) as span:
            try:
                payload = {
                    "model": self.model,
                    "messages": [{"role": m["role"], "content": m["content"]} for m in messages],
                }
                if on_delta or self.stopped:
                    content, tokens = asyncio.run(self._cancellable(payload, on_delta))
                elif self.provider:
                    from family_agent.integrations.providers import request_provider

                    data = request_provider(self.provider, "chat/completions", payload)
                    try:
                        content = data["choices"][0]["message"]["content"]
                        tokens = int((data.get("usage") or {}).get("total_tokens") or 0)
                        if not isinstance(content, str):
                            raise TypeError
                    except (KeyError, IndexError, TypeError, AttributeError, ValueError):
                        raise ValueError("Провайдер вернул неверный формат ответа") from None
                else:
                    response = self.client.chat.completions.create(**payload)
                    content = response.choices[0].message.content or ""
                    tokens = response.usage.total_tokens if response.usage else 0
            except Exception as exc:
                span.set_status(trace.StatusCode.ERROR)
                meter.create_counter("family_llm_errors").add(1)
                cause = exc.__cause__ if isinstance(exc, APIConnectionError) else exc
                if isinstance(cause, (httpx.ConnectTimeout, httpx.ConnectError)):
                    raise ModelUnavailable(
                        "Не удалось подключиться к модели. Проверьте сеть, адрес и работу сервера модели."
                    ) from exc
                if isinstance(cause, httpx.ReadTimeout):
                    raise ModelUnavailable(
                        "Сервер модели принял соединение, но не прислал данные вовремя."
                    ) from exc
                raise
            finally:
                meter.create_histogram("family_llm_duration", unit="s").record(time.monotonic() - start)
            if tokens:
                self.tokens += tokens
                meter.create_counter("family_llm_tokens").add(tokens)
        return content


class ScriptedChat:
    def __init__(self, replies: list[str]):
        self.replies = list(replies)

    def complete(self, messages: list[dict[str, str]]) -> str:
        if not self.replies:
            return "Thought: готово\nFinal Answer: ок"
        return self.replies.pop(0)
