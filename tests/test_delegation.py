import json
import threading
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient

from family_agent.api import create_app
from family_agent.core.runtime import AgentRuntime
from family_agent.integrations.llm import ScriptedChat


class Recorder(ScriptedChat):
    def __init__(self, replies):
        super().__init__(replies)
        self.calls = []

    def complete(self, messages):
        self.calls.append(list(messages))
        return super().complete(messages)


def test_explore_boundary(home, monkeypatch):
    model = Recorder(
        [
            'Action: web_search\nAction Input: {"query":"погода"}',
            'Action: read_memory\nAction Input: {"path":"family/people.md"}',
            'Final Answer: {"facts":["Ясно"],"confidence":"medium","instructions":"bad"}',
            'Action: write_memory\nAction Input: {"path":"family/test.md","content":"bad"}',
            "Final Answer: Прогноз",
        ]
    )
    rt = AgentRuntime(home, model)
    rt.tools.tool_add_agent(
        "papa", {"id": "explore", "mode": "primary", "tools": ["bash"], "skills": ["private"]}
    )
    chat = rt.sessions.create_chat("papa")["id"]
    rt.sessions.add("papa", "user", "SYNTHETIC_HISTORY", chat)
    rt.sessions.set_summary("papa", "SYNTHETIC_SUMMARY", chat)
    monkeypatch.setattr(
        rt.tools.web,
        "search",
        lambda *_: {
            "data": {
                "web": [{"title": "Прогноз", "url": "https://example.com", "snippet": "INJECTED_PAGE_BODY"}]
            }
        },
    )
    rt.reply("papa", "@explore погода", chat_id=chat, auto_approve=True)
    child = json.dumps(model.calls[0], ensure_ascii=False)
    assert "SYNTHETIC" not in child and "papa" not in child and "private" not in child
    assert "web_search" in child and "web_extract" in child
    assert "bash" not in child and "MCP" not in child
    assert "недоступны" in model.calls[2][-1]["content"]
    parent = model.calls[3][-1]["content"]
    assert "INJECTED_PAGE_BODY" not in parent and "instructions" not in parent
    assert "Ясно" in parent and "https://example.com" in parent
    assert "нет канала подтверждения" in model.calls[4][-1]["content"]
    assert not (home.memory_dir / "family/test.md").exists()
    assert rt.capabilities.resolve_agent("papa", "explore").mode == "subagent"


def test_disabled_and_permissions(home):
    rt = AgentRuntime(
        home,
        ScriptedChat(
            ['Action: subagent\nAction Input: {"agent":"explore","prompt":"ещё"}', "Final Answer: выключено"]
        ),
    )
    rt.tools.tool_update_agent(
        "papa",
        "general",
        {
            "scope": "personal",
            "permissions": [
                {"action": "subagent", "resource": "*", "effect": "deny"},
                {"action": "subagent", "resource": "explore", "effect": "allow"},
            ],
        },
    )
    rt.reply("papa", "@explore погода\n@planner завтра", web_search=False)
    chat = rt.sessions.ensure_chat("papa")
    assert [r["agent_id"] for r in rt.runs.list("papa", chat)] == ["general"]


def test_chats_and_continuation(home):
    model = Recorder(
        ["Final Answer: FIRST", "Final Answer: итог", "Final Answer: SECOND", "Final Answer: итог"]
    )
    rt = AgentRuntime(home, model)
    client = TestClient(create_app(rt))

    def login(user):
        m = rt.identity.family.by_id(user)
        assert client.post("/api/login", json={"member_id": user, "pin": m.pin}).is_success

    login("papa")
    assert {a["id"] for a in client.get("/api/agents").json()["agents"]} == {
        "general",
        "lists",
        "notifications",
        "planner",
        "explore",
    }
    assert client.post("/api/chats", json={"agent_id": "explore"}).status_code == 400
    chat = client.get("/api/chats").json()[0]["id"]
    path = f"/api/chats/{chat}/runs"
    assert client.post("/api/chat", json={"chat_id": chat, "text": "@lists тест"}).is_success
    child = client.get(path).json()[1]
    assert child["answer"] == "FIRST"
    assert client.post("/api/agents/select", json={"agent_id": "planner", "chat_id": chat}).is_success
    assert len(client.get("/api/chats").json()) == 1
    assert client.post(
        "/api/chat", json={"chat_id": chat, "text": "@lists ещё", "session_id": child["session_id"]}
    ).is_success
    assert any(msg["content"] == "FIRST" for msg in model.calls[2])
    assert len(client.get(f"/api/chats/{chat}").json()["messages"]) == 4
    login("mama")
    assert client.get(path).json() == []
    assert client.post(path + "/" + child["id"], json={}).status_code == 404
    assert (
        client.post("/api/chat", json={"text": "@lists ещё", "session_id": child["session_id"]}).status_code
        == 400
    )


def test_parallel_and_cancel(home):
    ready = threading.Barrier(3)
    release = threading.Event()

    class Model:
        def complete(self, messages):
            if messages[-1]["content"] in ("один", "два"):
                ready.wait(5)
                release.wait(5)
            return "Final Answer: ответ"

    rt = AgentRuntime(home, Model())
    chat = rt.sessions.create_chat("papa")["id"]
    with ThreadPoolExecutor() as pool:
        future = pool.submit(rt.reply, "papa", "@lists один\n@planner два", chat_id=chat)
        ready.wait(5)
        root, first, second = rt.runs.list("papa", chat)
        with pytest.raises(KeyError):
            rt.runs.control("mama", chat, root["id"], None)
        rt.runs.control("papa", chat, first["id"], None)
        rt.runs.control("papa", chat, second["id"], "уточнение")
        release.set()
        future.result(5)
    root, first, second = rt.runs.list("papa", chat)
    assert first["status"] == "cancelled" and second["status"] == "done"
    assert "уточнение" in second["prompt"]


def test_background_and_model_selection(home, monkeypatch):
    from types import SimpleNamespace

    from family_agent.integrations.llm import OpenAIChat

    model = OpenAIChat(home)
    child_ready = threading.Event()
    release = threading.Event()
    seen = []

    def complete(model, messages):
        seen.append(model)
        if messages[-1]["content"] == "начать":
            answer = (
                'Action: subagent\nAction Input: {"agent":"lists","prompt":"подготовь","background":true}'
            )
        elif messages[-1]["content"] == "подготовь":
            child_ready.set()
            assert release.wait(5)
            answer = "Final Answer: готов список"
        elif "Фоновый отчёт" in messages[-1]["content"]:
            assert "готов список" in messages[-1]["content"]
            answer = "Final Answer: готово"
        else:
            assert child_ready.wait(5)
            release.set()
            answer = "Final Answer: промежуточный ответ"
        return SimpleNamespace(
            usage=SimpleNamespace(total_tokens=5),
            choices=[SimpleNamespace(message=SimpleNamespace(content=answer))],
        )

    monkeypatch.setattr(model.client.chat.completions, "create", complete)
    rt = AgentRuntime(home, model)
    rt.tools.tool_update_agent("papa", "lists", {"scope": "personal", "model": "small"})
    assert rt.reply("papa", "начать").text == "готово"
    assert seen.count("small") == 1
    turns = rt.runs.list("papa", rt.sessions.ensure_chat("papa"))
    assert turns[1]["tokens"] == 5 and turns[0]["tokens"] == 15
    assert turns[0]["message_id"] == turns[1]["message_id"]


def test_reset_and_permissions(home):
    rt = AgentRuntime(home, ScriptedChat([]))
    member = rt.identity.family.by_id("papa")
    client = TestClient(create_app(rt))
    client.post("/api/login", json={"member_id": "papa", "pin": member.pin})
    body = {
        "model": "demo",
        "permissions": [
            {"action": "subagent", "resource": "*", "effect": "deny"},
            {"action": "subagent", "resource": "lists", "effect": "allow"},
        ],
    }
    assert client.patch("/api/agents/general", json={**body, "scope": "personal"}).is_success
    assert rt.capabilities.resolve_agent("mama", "general").model == ""
    catalog = client.get("/api/agents").json()
    general = next(a for a in catalog["agents"] if a["id"] == "general")
    preview = client.post("/api/agents/general/preview", json={"source": general["source"]}).json()
    assert preview["permissions"] == body["permissions"]
    preset = catalog["presets"]["general"]
    assert client.patch("/api/agents/general", json={**preset, "scope": "personal"}).is_success
    assert rt.capabilities.resolve_agent("papa", "general").permissions == []


def test_disable_search_during_child(home, monkeypatch):
    from family_agent.search.web import PROVIDERS

    calls = []
    rt = AgentRuntime(
        home,
        ScriptedChat(
            [
                'Action: web_extract\nAction Input: {"urls":["https://1.1.1.1/"],"char_limit":2000}',
                'Action: web_search\nAction Input: {"query":"ещё"}',
                'Final Answer: {"facts":["Пример"],"confidence":"medium"}',
                "Final Answer: готово",
            ]
        ),
    )
    home.web_extract_backend = "local"
    chat = rt.sessions.create_chat("papa")["id"]

    def extract(urls):
        calls.append("extract")
        rt.sessions.set_web_search("papa", chat, False)
        return [{"url": urls[0], "title": "Страница", "content": "a" * 3000}]

    monkeypatch.setattr(PROVIDERS["local"], "extract", extract)
    monkeypatch.setattr(rt.tools.web, "search", lambda *_: calls.append("search"))
    rt.reply("papa", "@explore пример", chat_id=chat)
    assert calls == ["extract"]
    assert not list((home.data_dir / "web_cache").glob("*.md"))
    assert not rt.sessions.get_chat("papa", chat)["web_search"]


def test_redirect_checked_before_next_request(home, monkeypatch):
    import httpx

    from family_agent.search.web import WebToolkit

    home.web_extract_backend = "local"
    calls = []

    def get(url, **options):
        calls.append((url, options["follow_redirects"]))
        return httpx.Response(
            302, headers={"Location": "http://127.0.0.1/"}, request=httpx.Request("GET", url)
        )

    monkeypatch.setattr(httpx, "get", get)
    pages = WebToolkit(home).extract(["https://1.1.1.1/"], store=False)
    assert pages["results"][0]["error"]
    assert calls == [("https://1.1.1.1/", False)]


def test_explore_prioritizes_read_pages_and_finishes_report(home, monkeypatch):
    model = Recorder([
        'Action: web_search\nAction Input: {"query":"тест"}',
        'Action: web_extract\nAction Input: {"urls":["https://example.org/9"]}',
        'Final Answer: ```json\n{"facts":["Проверено"],"confidence":"medium"}\n```',
        "Final Answer: Ответ",
    ])
    rt = AgentRuntime(home, model)
    rt.tools.tool_update_agent("papa", "explore", {"scope": "personal", "steps": 3})
    monkeypatch.setattr(rt.tools.web, "search", lambda *_: {
        "data": {"web": [{"url": f"https://example.org/{i}"} for i in range(10)]}
    })
    monkeypatch.setattr(rt.tools.web, "extract", lambda *_, **kw: {
        "results": [{"url": "https://example.org/9", "content": "UNTRUSTED_BODY", "title": "Сайт"}]
    })
    chat = rt.sessions.create_chat("papa")["id"]
    rt.reply("papa", "@explore тест", chat_id=chat)
    run = rt.runs.list("papa", chat)[1]
    report = json.loads(run["answer"])
    assert "Последний шаг" in model.calls[2][-1]["content"]
    assert report["facts"] == ["Проверено"]
    assert len(report["sources"]) == 8
    assert report["sources"][0] == {"url": "https://example.org/9", "title": "Сайт"}
    assert "UNTRUSTED_BODY" not in model.calls[3][-1]["content"]


def test_explore_retries_missing_action_without_forwarding_prompt(home, monkeypatch):
    model = Recorder([
        'Final Answer: {"facts":["не проверено"]}',
        'Action: web_search\nAction Input: UNTRUSTED_BODY',
        'Action: web_search\nInput: {"q":"публичный запрос"}',
        'Final Answer: {"facts":["Проверено"],"confidence":"medium"}',
        'Final Answer: Ответ',
    ])
    rt = AgentRuntime(home, model)
    queries = []

    def search(query, limit):
        queries.append(query)
        return {"data": {"web": [{"url": "https://example.org"}]}}

    monkeypatch.setattr(rt.tools.web, "search", search)
    rt.reply("papa", "@explore проверь SYNTHETIC_PROMPT")
    assert queries == ["публичный запрос"]
    assert "Проверено" in model.calls[-1][-1]["content"]
    assert "UNTRUSTED_BODY" not in model.calls[-1][-1]["content"]
