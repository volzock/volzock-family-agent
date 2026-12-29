import httpx
import pytest
from fastapi.testclient import TestClient

from family_agent.api import create_app
from family_agent.core.runtime import AgentRuntime
from family_agent.integrations import providers

ROOT = "/api/providers"
BODY = {
    "name": "Demo",
    "url": "https://1.1.1.1/v1",
    "key": "synthetic-only",
    "models": ["vendor/chat"],
}


@pytest.fixture
def setup(home):
    runtime = AgentRuntime(home)
    client = TestClient(create_app(runtime))
    assert client.get(ROOT).status_code == 401

    def login(user):
        m = runtime.identity.family.by_id(user)
        assert client.post(
            "/api/login", json={"member_id": user, "pin": m.pin}
        ).is_success

    login("papa")
    return client, runtime, login


def test_private_connections_and_defaults(setup):
    client, rt, login = setup
    old = client.post("/api/chats", json={}).json()
    chat = "/api/chats/" + old["id"]
    saved = client.post(ROOT, json=BODY)
    assert BODY["key"] not in saved.text
    uid = saved.json()["providers"][0]["id"]
    ref = f"@{uid}/vendor/chat"
    assert BODY["key"] not in client.get(ROOT).text
    assert client.post(ROOT, json={**BODY, "id": uid, "key": ""}).is_success
    assert providers.load(rt.settings, "papa").providers[uid].key == BODY["key"]
    assert (
        client.post(
            ROOT, json={**BODY, "id": uid, "url": "https://8.8.8.8/v1", "key": ""}
        ).status_code
        == 400
    )
    assert client.patch(ROOT, json={"default": ref}).is_success
    assert client.post("/api/chats", json={}).json()["model"] == ref
    assert client.get(chat).json()["model"] == ""
    assert (
        client.patch(chat, json={"model": ref, "web_search": False}).json()["model"]
        == ref
    )
    login("mama")
    assert client.get(ROOT).json() == {"default": "", "providers": []}
    assert client.patch(chat, json={"model": ""}).status_code == 404
    assert client.delete(ROOT + "/" + uid).status_code == 404
    assert client.patch(ROOT, json={"default": ref}).status_code == 400
    login("papa")
    assert client.delete(ROOT + "/" + uid).json()["default"] == ""
    assert (
        client.post(
            "/api/chat", json={"chat_id": old["id"], "text": "test"}
        ).status_code
        == 400
    )
    assert client.patch(chat, json={"model": ""}).json()["model"] == ""


def test_provider_requests_and_inheritance(setup, monkeypatch):
    client, rt, _ = setup
    calls = []

    def request(self, method, url, **kwargs):
        assert url.startswith("https://1.1.1.1/v1/")
        assert kwargs["extensions"]["sni_hostname"] == "1.1.1.1"
        assert kwargs["headers"]["Authorization"] == "Bearer " + BODY["key"]
        calls.append((method, url, kwargs["json"]))
        data = (
            {"data": [{"id": "vendor/chat"}]}
            if method == "GET"
            else {
                "choices": [{"message": {"content": "Final Answer: Готово"}}],
                "usage": {"total_tokens": 12},
            }
        )
        return httpx.Response(200, request=httpx.Request(method, url), json=data)

    monkeypatch.setattr(httpx.Client, "request", request)
    assert client.post(ROOT + "/models", json=BODY).json() == ["vendor/chat"]
    uid = client.post(ROOT, json=BODY).json()["providers"][0]["id"]
    ref = f"@{uid}/vendor/chat"
    chat = client.post("/api/chats", json={}).json()["id"]
    assert client.patch("/api/chats/" + chat, json={"model": ref}).is_success
    reply = client.post("/api/chat", json={"chat_id": chat, "text": "Проверка"})
    assert reply.json()["text"] == "Готово"
    assert calls[-1][1].endswith("/chat/completions")
    assert calls[-1][2]["model"] == "vendor/chat"
    assert rt.model.provider is None
    parent = rt._isolated()
    parent._use_model("papa", ref)
    child = parent._isolated()
    child._use_model("papa", "")
    assert child.model.provider.name == "Demo"
    assert child.model is not parent.model
    child._use_model("papa", "openai/other")
    assert child.model.provider is None and child.model.model == "other"
    assert parent.model.provider.name == "Demo"


def test_invalid_connections(setup):
    client, _, _ = setup
    for url in [
        "http://1.1.1.1",
        "https://127.0.0.1",
        "https://10.1.1.1",
        "https://1.1.1.1/?q=1",
    ]:
        result = client.post(ROOT, json={**BODY, "url": url})
        assert result.status_code == 400
        assert BODY["key"] not in result.text


def test_model_command(setup):
    client, rt, _ = setup
    uid = client.post(ROOT, json=BODY).json()["providers"][0]["id"]
    chat = rt.sessions.create_chat("papa")["id"]
    listing = rt.reply("papa", "/model", chat_id=chat).text
    assert "/model Demo/vendor/chat" in listing
    assert BODY["key"] not in listing and BODY["url"] not in listing
    rt.reply("papa", "/model Demo/vendor/chat", chat_id=chat)
    assert rt.sessions.get_chat("papa", chat)["model"] == f"@{uid}/vendor/chat"
    rt.reply("papa", "/model auto", chat_id=chat)
    assert rt.sessions.get_chat("papa", chat)["model"] == ""


def test_stream_hides_tools_and_saves_once(setup, monkeypatch):
    import json
    from contextlib import asynccontextmanager

    client, rt, _ = setup
    uid = client.post(ROOT, json=BODY).json()["providers"][0]["id"]
    chat = client.post("/api/chats", json={}).json()["id"]
    ref = f"@{uid}/vendor/chat"
    assert client.patch("/api/chats/" + chat, json={"model": ref}).is_success
    rounds = iter([
        "Thought: hidden\nAction: list_tasks\nAction Input: {}",
        "<think>hidden</think>\nThought: hidden\nFinal Answer: Готово!",
        "Final Answer: обрыв",
    ])

    @asynccontextmanager
    async def stream(self, method, url, **kwargs):
        assert kwargs["json"]["stream"] is True
        assert kwargs["extensions"]["sni_hostname"] == "1.1.1.1"
        text = next(rounds)
        lines = [": ping", 'data: {"choices":[{"delta":{"reasoning_content":"hidden"}}]}']
        for char in text:
            lines.append("data: " + json.dumps({"choices": [{"delta": {"content": char}}]}))
        if not text.endswith("обрыв"):
            lines.append("data: [DONE]")
        yield httpx.Response(200, request=httpx.Request(method, url), text="\n\n".join(lines))

    monkeypatch.setattr(httpx.AsyncClient, "stream", stream)
    body = {"chat_id": chat, "text": "Тест"}
    response = client.post("/api/chat/stream", json=body)
    events = [json.loads(line) for line in response.iter_lines() if line]
    assert events[0]["type"] == "run"
    assert [event["text"] for event in events[1:-1]] == list("Готово!")
    assert events[-1]["type"] == "done" and events[-1]["text"] == "Готово!"
    interrupted = client.post("/api/chat/stream", json=body)
    assert json.loads(interrupted.text.splitlines()[-1])["type"] == "error"
    assert [m["content"] for m in rt.sessions.history("papa", 10, chat)] == ["Тест", "Готово!"]


def test_stop_before_first_token(setup, monkeypatch):
    import asyncio
    import json
    from concurrent.futures import ThreadPoolExecutor
    from contextlib import asynccontextmanager
    from threading import Event

    client, rt, _ = setup
    uid = client.post(ROOT, json=BODY).json()["providers"][0]["id"]
    chat = client.post("/api/chats", json={}).json()["id"]
    ref = f"@{uid}/vendor/chat"
    assert client.patch("/api/chats/" + chat, json={"model": ref}).is_success
    started, closed = Event(), Event()

    @asynccontextmanager
    async def delayed(self, method, url, **kwargs):
        started.set()
        try:
            await asyncio.sleep(8)
            yield httpx.Response(200, request=httpx.Request(method, url))
        finally:
            closed.set()

    monkeypatch.setattr(httpx.AsyncClient, "stream", delayed)
    with ThreadPoolExecutor() as pool:
        future = pool.submit(client.post, "/api/chat/stream", json={"chat_id": chat, "text": "Тест"})
        assert started.wait(3)
        run = rt.runs.list("papa", chat)[0]
        path = f"/api/chats/{chat}/runs/{run['id']}"
        assert client.post(path, json={}).is_success
        assert closed.wait(2)
        events = [json.loads(line) for line in future.result(2).iter_lines() if line]
    assert [event["type"] for event in events] == ["run", "done"]
    assert events[0]["id"] == run["id"]
    assert rt.runs.list("papa", chat)[0]["status"] == "cancelled"
    assert client.post(path, json={}).status_code == 404
