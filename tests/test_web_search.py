from __future__ import annotations

from family_agent.search.web import (
    PROVIDERS,
    WebToolkit,
    is_safe_url,
    normalize_result_url,
    search_fail,
    search_ok,
    truncate_page,
)

SEARCH_ENV = (
    "TAVILY_API_KEY",
    "FIRECRAWL_API_KEY",
    "FIRECRAWL_API_URL",
    "BRAVE_SEARCH_API_KEY",
    "SEARXNG_URL",
)


def clear_search_env(monkeypatch):
    for name in SEARCH_ENV:
        monkeypatch.delenv(name, raising=False)


def test_search_rejects_empty_query(home, monkeypatch):
    clear_search_env(monkeypatch)
    toolkit = WebToolkit(home)
    result = toolkit.search("  ")
    assert result["success"] is False


def test_autodetect_falls_back_to_ddgs(home, monkeypatch):
    clear_search_env(monkeypatch)
    toolkit = WebToolkit(home)
    assert toolkit.search_backend() == "ddgs"
    assert toolkit.extract_backend() == "local"


def test_search_backend_pin_beats_autodetect(home, monkeypatch):
    clear_search_env(monkeypatch)
    monkeypatch.setenv("TAVILY_API_KEY", "tvly-test")
    home.web_search_backend = "ddgs"
    toolkit = WebToolkit(home)
    assert toolkit.search_backend() == "ddgs"
    assert toolkit.extract_backend() == "tavily"


def test_search_cache_and_rescue(home, monkeypatch):
    clear_search_env(monkeypatch)
    calls = {"tavily": 0, "ddgs": 0}

    def tavily_search(query, limit=5):
        calls["tavily"] += 1
        return search_fail("квота кончилась")

    def ddgs_search(query, limit=5):
        calls["ddgs"] += 1
        return search_ok(
            [{"title": "Молоко", "url": "https://example.com/milk", "description": "цена", "position": 1}]
        )

    monkeypatch.setattr(PROVIDERS["tavily"], "search", tavily_search)
    monkeypatch.setattr(PROVIDERS["tavily"], "is_available", lambda: True)
    monkeypatch.setattr(PROVIDERS["ddgs"], "search", ddgs_search)
    monkeypatch.setattr(PROVIDERS["ddgs"], "is_available", lambda: True)
    home.web_search_backend = "tavily"
    toolkit = WebToolkit(home)
    first = toolkit.search("молоко", 5)
    second = toolkit.search("Молоко", 3)
    assert first["success"] is True
    assert first["rescued_from"] == "tavily"
    assert second["rescued_from"] == "tavily"
    assert calls == {"tavily": 2, "ddgs": 2}


def test_successful_search_is_cached(home, monkeypatch):
    clear_search_env(monkeypatch)
    calls = {"n": 0}

    def ddgs_search(query, limit=5):
        calls["n"] += 1
        return search_ok(
            [
                {"title": "A", "url": "https://example.com/a", "description": "", "position": 1},
                {"title": "B", "url": "https://example.com/b", "description": "", "position": 2},
            ]
        )

    monkeypatch.setattr(PROVIDERS["ddgs"], "search", ddgs_search)
    monkeypatch.setattr(PROVIDERS["ddgs"], "is_available", lambda: True)
    toolkit = WebToolkit(home)
    first = toolkit.search("хлеб", 5)
    second = toolkit.search("хлеб", 1)
    assert calls["n"] == 1
    assert len(first["data"]["web"]) == 2
    assert len(second["data"]["web"]) == 1


def test_extract_blocks_private_urls(home, monkeypatch):
    clear_search_env(monkeypatch)
    toolkit = WebToolkit(home)
    result = toolkit.extract(["http://127.0.0.1/secret", "http://localhost/admin", "file:///etc/passwd"])
    assert result["success"] is True
    assert all("внутреннюю" in item["error"] or "запрещённую" in item["error"] for item in result["results"])
    assert is_safe_url("http://192.168.0.10/") is False
    assert is_safe_url("http://169.254.169.254/") is False


def test_extract_truncates_and_stores(home, monkeypatch):
    clear_search_env(monkeypatch)
    long_text = "начало " + ("середина " * 400) + " конец"

    def local_extract(urls):
        return [{"url": urls[0], "title": "Длинная", "content": long_text}]

    monkeypatch.setattr(PROVIDERS["local"], "extract", local_extract)
    toolkit = WebToolkit(home)
    result = toolkit.extract(["https://1.1.1.1/long"], char_limit=2000)
    page = result["results"][0]
    assert page["truncated"] is True
    assert "начало" in page["content"]
    assert "конец" in page["content"]
    stored = list((home.data_dir / "web_cache").glob("*.md"))
    assert stored
    assert stored[0].read_text(encoding="utf-8") == long_text


def test_normalize_ddg_redirect():
    wrapped = "https://duckduckgo.com/l/?uddg=https%3A%2F%2Fexample.com%2Fmilk"
    assert normalize_result_url(wrapped) == "https://example.com/milk"


def test_truncate_keeps_head_and_tail():
    text, truncated = truncate_page("a" * 100 + "MID" + "z" * 100, 40)
    assert truncated is True
    assert text.startswith("a")
    assert text.endswith("z")


def test_toolbelt_exposes_web_tools(home):
    from family_agent.agents.capabilities import CapabilityResolver
    from family_agent.agents.shares import ShareStore
    from family_agent.calendar.acl import CalendarAcl
    from family_agent.calendar.store import CalendarStore
    from family_agent.chat.identity import IdentityStore
    from family_agent.core.tools import ToolBelt
    from family_agent.files.bash import JailedBash
    from family_agent.files.filesystem import FamilyFilesystem
    from family_agent.integrations.mcp_client import McpHub
    from family_agent.planning.shopping import ShoppingList
    from family_agent.storage.index import MemoryIndex
    from family_agent.storage.memory import MemoryStore
    from family_agent.tasks.store import TaskStore

    identity = IdentityStore(home)
    index = MemoryIndex(home.index_path)
    acl = CalendarAcl(home.calendar_acl)
    memory = MemoryStore(home, index, acl)
    fs = FamilyFilesystem(home, index)
    shares = ShareStore(home.shares_yaml)
    tools = ToolBelt(
        home,
        identity,
        memory,
        ShoppingList(memory),
        CalendarStore(memory, acl),
        acl,
        TaskStore(memory),
        fs,
        JailedBash(home, fs),
        CapabilityResolver(home, shares),
        shares,
        McpHub(),
    )
    assert "web_search" not in tools.names([])
    tools.current_agent = tools.capabilities.resolve_agent("papa", "explore")
    names = tools.names([])
    assert "web_search" in names
    assert "web_extract" in names
    assert tools.needs_hitl("web_search", {"query": "погода"}) is None


def test_ddgs_retries_relative_results_and_removes_redirects(home, monkeypatch):
    import json
    from types import SimpleNamespace

    backends = []
    replies = iter([
        ["/go/v1/opaque", "https://www.bing.com/aclick?ad=1"],
        [
            "/l/?uddg=https%3A%2F%2Fexample.com%2Fbook%252F1",
            "https://example.com/book%2F1",
            "https://duckduckgo.com/go/v1/opaque",
            "https://[broken",
            "https://example.org/doc",
            "https://example.org/extra",
        ],
    ])

    def worker(command, **kwargs):
        backends.append(json.loads(kwargs["input"])["backend"])
        data = {"ok": True, "results": [{"url": link} for link in next(replies)]}
        return SimpleNamespace(stdout=json.dumps(data))

    monkeypatch.setattr("family_agent.search.web.subprocess.run", worker)
    home.web_search_backend = "ddgs"
    result = WebToolkit(home).search("test", 2)
    assert len(set(backends)) == 2
    assert result["data"]["web"] == [
        {"url": "https://example.com/book%2F1", "position": 1},
        {"url": "https://example.org/doc", "position": 2},
    ]
    assert not normalize_result_url("/go/v1/opaque")
    assert not normalize_result_url("https://duckduckgo.com/l/?uddg=javascript%3Atest")


def test_wider_search_after_short_query(home, monkeypatch):
    home.web_search_backend = "ddgs"

    def search(query, limit):
        return search_ok([{"url": f"https://example.org/{i}"} for i in range(limit)])

    monkeypatch.setattr(PROVIDERS["ddgs"], "search", search)
    toolkit = WebToolkit(home)
    assert len(toolkit.search("тема", 1)["data"]["web"]) == 1
    assert len(toolkit.search("тема", 5)["data"]["web"]) == 5
