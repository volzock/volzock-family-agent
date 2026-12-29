from fastapi.testclient import TestClient

from family_agent.api import create_app
from family_agent.chat.identity import load_family
from family_agent.core.runtime import AgentRuntime
from family_agent.integrations.llm import ScriptedChat


def test_private_extensions(home):
    runtime = AgentRuntime(home, model=ScriptedChat([]))
    app = create_app(runtime)
    client = TestClient(app)
    path = "/api/extensions"
    assert client.get(path).status_code == 401
    first, second = load_family(home.family_yaml).members

    def login(user):
        assert client.post(
            "/api/login", json={"member_id": user.id, "pin": user.pin}
        ).is_success

    login(first)
    skill = {"id": "travel", "description": "Поездки", "body": "Составь план."}
    assert (
        client.post(path + "/skills", json=dict(skill, id="../family")).status_code
        == 422
    )
    assert client.post(path + "/skills", json=skill).status_code == 201
    assert client.post(path + "/skills", json=skill).status_code == 409
    assert runtime.tools.tool_skill(first.id, {"id": "travel"}).startswith(
        skill["body"]
    )
    server = {"id": "notes", "url": "https://1.1.1.1/mcp", "token": "synthetic"}
    for url in [
        "http://1.1.1.1",
        "https://127.0.0.1",
        "https://[::1]",
        "https://1.1.1.1/?x=y",
    ]:
        assert client.post(path + "/mcp", json=dict(server, url=url)).status_code == 422
    assert (
        client.post(path + "/mcp", json=dict(server, command=["test"])).status_code
        == 422
    )
    assert client.post(path + "/mcp", json=server).status_code == 201
    response = client.get(path)
    assert server["token"] not in response.text
    assert response.json()["skills"] == [skill]
    catalog = client.get("/api/agents").json()
    assert first.id + ":notes" in catalog["mcp"] and "travel" in catalog["skills"]
    assert runtime.tools.needs_hitl("mcp." + first.id + ".notes.save", {}) == "mcp"
    login(second)
    assert client.get(path).json() == {"skills": [], "mcp": []}
    assert runtime.capabilities.skills_for(second.id)["travel"].body != skill["body"]
    assert first.id + ":travel" not in runtime.capabilities.skills_for(second.id)
    assert first.id + ":notes" not in runtime.capabilities.mcp_servers_for(second.id)
    for name in ["/skills/travel", "/mcp/notes"]:
        assert client.delete(path + name).status_code == 404
    login(first)
    for name in ["/skills/travel", "/mcp/notes"]:
        assert client.delete(path + name).is_success
    assert client.get(path).json() == {"skills": [], "mcp": []}


def test_remote_discovery(home, monkeypatch):
    import json

    import httpx2

    from family_agent.agents import extensions
    from family_agent.integrations.mcp_client import McpHub, run_async

    calls = []

    async def respond(request):
        assert request.url.host == "1.1.1.1"
        assert request.headers["host"] == "example.org"
        assert request.extensions["sni_hostname"] == "example.org"
        message = json.loads(request.content)
        method = message["method"]
        calls.append(method)
        if method == "notifications/initialized":
            return httpx2.Response(202)
        if method == "initialize":
            result = {
                "protocolVersion": message["params"]["protocolVersion"],
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "example", "version": "1"},
            }
        elif method == "tools/list":
            result = {"tools": [{"name": "save", "inputSchema": {"type": "object"}}]}
        else:
            raise AssertionError(method)
        return httpx2.Response(
            200, json={"jsonrpc": "2.0", "id": message["id"], "result": result}
        )

    original = httpx2.AsyncClient
    monkeypatch.setattr(
        httpx2,
        "AsyncClient",
        lambda **kwargs: original(transport=httpx2.MockTransport(respond), **kwargs),
    )
    monkeypatch.setattr(
        extensions, "endpoint", lambda value: (httpx2.URL(value), "1.1.1.1")
    )
    hub = McpHub()
    spec = {
        "type": "remote",
        "managed": True,
        "url": "https://example.org/mcp",
        "server": "demo",
        "owner": "papa",
    }
    tools = run_async(hub.refresh({"papa:demo": spec}))
    assert calls == ["initialize", "notifications/initialized", "tools/list"]
    assert tools[0]["name"] == "mcp.papa.demo.save"
