from __future__ import annotations

import asyncio
from typing import Any

import httpx2
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.client.streamable_http import streamable_http_client


class McpHub:
    def __init__(self) -> None:
        self.catalog: dict[str, dict[str, Any]] = {}

    async def refresh(self, servers: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
        tools: list[dict[str, Any]] = []
        self.catalog = servers
        for key, spec in servers.items():
            if spec.get("disabled"):
                continue
            try:
                listed = await self._list_tools(spec)
            except Exception as exc:  # noqa: BLE001
                tools.append(
                    {
                        "name": key,
                        "description": f"MCP недоступен: {exc}",
                        "owner": spec.get("owner"),
                        "server": spec.get("server"),
                        "unavailable": True,
                    }
                )
                continue
            for tool in listed:
                tools.append(
                    {
                        "name": f"mcp.{spec['owner']}.{spec['server']}.{tool['name']}",
                        "description": tool.get("description") or tool["name"],
                        "owner": spec["owner"],
                        "server": spec["server"],
                        "tool": tool["name"],
                        "schema": tool.get("schema") or {},
                    }
                )
        return tools

    async def call(self, tool_name: str, arguments: dict[str, Any]) -> str:
        parts = tool_name.split(".", 3)
        if len(parts) != 4 or parts[0] != "mcp":
            raise KeyError(tool_name)
        _, owner, server, inner = parts
        key = f"{owner}:{server}"
        spec = self.catalog.get(key)
        if not spec:
            raise KeyError(f"MCP {key} не найден")
        if owner == "system":
            from family_agent.services.client import GROUPS, headers

            spec = {**spec, "headers": headers(GROUPS[server], spec["principal"])}
        return await self._call_tool(spec, inner, arguments)

    async def _list_tools(self, spec: dict[str, Any]) -> list[dict[str, Any]]:
        async with self._session(spec) as session:
            result = await session.list_tools()
            listed = []
            for tool in result.tools:
                listed.append(
                    {
                        "name": tool.name,
                        "description": tool.description or "",
                        "schema": tool.input_schema,
                    }
                )
            return listed

    async def _call_tool(self, spec: dict[str, Any], name: str, arguments: dict[str, Any]) -> str:
        async with self._session(spec) as session:
            result = await session.call_tool(name, arguments)
            chunks = []
            for item in result.content:
                text = getattr(item, "text", None)
                chunks.append(text if text is not None else str(item))
            text = "\n".join(chunks) or "(пустой ответ MCP)"
            if getattr(result, "is_error", False):
                raise ValueError(text)
            if spec.get("owner") == "system":
                import json
                try:
                    value = json.loads(text)
                except ValueError:
                    value = None
                if isinstance(value, dict) and "error" in value:
                    raise ValueError(value["error"])
            return text

    def _session(self, spec: dict[str, Any]):
        return _McpSession(spec)


class _McpSession:
    def __init__(self, spec: dict[str, Any]):
        self.spec = spec
        self._cm = None
        self._http = None
        self._session_cm = None
        self.session: ClientSession | None = None

    async def __aenter__(self) -> ClientSession:
        spec = self.spec
        if spec.get("type") == "remote":
            headers = spec.get("headers") or {}
            hooks = {}
            if spec.get("managed"):
                from family_agent.agents.extensions import endpoint

                # Connect to the checked IP, preserving the original Host and TLS name.
                origin, address = await asyncio.to_thread(endpoint, spec["url"])

                async def pin_destination(request):
                    if request.url != origin:
                        raise ValueError("Перенаправление MCP запрещено")
                    request.extensions["sni_hostname"] = origin.host
                    request.url = origin.copy_with(host=address)

                hooks = {"request": [pin_destination]}
            self._http = httpx2.AsyncClient(headers=headers, timeout=8, trust_env=False, event_hooks=hooks)
            self._cm = streamable_http_client(spec["url"], http_client=self._http)
            read, write = await self._cm.__aenter__()
        else:
            command = spec.get("command") or []
            params = StdioServerParameters(
                command=command[0],
                args=command[1:],
                env=spec.get("environment") or None,
                cwd=spec.get("cwd"),
            )
            self._cm = stdio_client(params)
            read, write = await self._cm.__aenter__()
        self._session_cm = ClientSession(read, write)
        self.session = await self._session_cm.__aenter__()
        await self.session.initialize()
        return self.session

    async def __aexit__(self, exc_type, exc, tb) -> None:
        if self._session_cm:
            await self._session_cm.__aexit__(exc_type, exc, tb)
        if self._cm:
            await self._cm.__aexit__(exc_type, exc, tb)
        if self._http:
            await self._http.aclose()


def run_async(coro):
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        loop = None
    if loop and loop.is_running():
        return asyncio.run_coroutine_threadsafe(coro, loop).result()
    return asyncio.run(coro)
