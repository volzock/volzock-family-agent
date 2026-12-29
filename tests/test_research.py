import json

from family_agent.core.runtime import AgentRuntime
from family_agent.integrations.llm import ScriptedChat
from family_agent.search.web import search_ok


def test_research(home, monkeypatch):
    calls = []

    class Model(ScriptedChat):
        def complete(self, messages):
            calls.append(json.dumps(messages, ensure_ascii=False))
            return super().complete(messages)

    model = Model(
        [
            '{"queries":["тема","Тема","пример","ещё","лишнее"]}',
            '{"ids":[2,1,3,44]}',
            (
                '{"findings":[{"text":"Итог 1.25","ids":[2,1,88,2]},'
                '{"text":"Лишнее","ids":[3]},{"text":"https://fake.org","ids":[1]}],"gaps":"Мало данных"}'
            ),
        ]
    )
    rt = AgentRuntime(home, model)
    chat = rt.sessions.create_chat("papa")["id"]
    rt.sessions.add("papa", "user", "PRIVATE_HISTORY", chat)
    queries, pages = [], []

    def search(query, limit):
        queries.append(query)
        return search_ok(
            [
                {"url": f"https://{host}.example.org/a", "title": host}
                for host in ("one", "two", "bad")
            ]
        )

    def extract(urls, limit, store):
        assert not store
        pages.extend(urls)
        return {
            "results": [{"url": urls[0], "content": "" if "bad" in urls[0] else "BODY"}]
        }

    monkeypatch.setattr(rt.tools.web, "search", search)
    monkeypatch.setattr(rt.tools.web, "extract", extract)
    answer = rt.reply("papa", "@research вопрос\n@planner тест", chat_id=chat).text
    assert queries == ["тема", "пример", "ещё"]
    assert len(pages) == 3 and "two" in pages[0]
    assert "PRIVATE_HISTORY" not in str(calls) and "BODY" in calls[-1]
    assert "Итог 1.25 [2] [1]" in answer and "Мало данных" in answer
    assert all(x not in answer for x in ["fake", "Лишнее", "bad", "BODY"])
    assert answer.index("two.example") < answer.index("one.example")
    assert rt.sessions.history("papa", 2, chat)[-1]["content"] == answer
    assert [r["agent_id"] for r in rt.runs.list("papa", chat)] == ["general", "explore"]


def test_research_guard(home, monkeypatch):
    rt = AgentRuntime(home, ScriptedChat(["unused"]))
    assert "включите" in rt.reply("papa", "@research тест", web_search=False).text
    assert "публичную" in rt.reply("papa", "@research /me/test", web_search=True).text
    assert rt.model.replies == ["unused"]


def test_research_stop(home, monkeypatch):
    rt = AgentRuntime(home, ScriptedChat(['{"queries":["один","два"]}']))
    chat = rt.sessions.create_chat("papa")["id"]
    started, queries = [], []

    def search(q, limit):
        queries.append(q)
        rt.runs.control("papa", chat, started[0], None)
        return search_ok([{"url": "https://example.org"}])

    monkeypatch.setattr(rt.tools.web, "search", search)
    answer = rt.reply("papa", "@research тест", chat_id=chat, on_start=started.append)
    assert "остановлено" in answer.text and queries == ["один"]
    assert all(r["status"] == "cancelled" for r in rt.runs.list("papa", chat))


def test_research_unreadable(home, monkeypatch):
    rt = AgentRuntime(home, ScriptedChat(["invalid"]))
    monkeypatch.setattr(
        rt.tools.web, "search", lambda *_: search_ok([{"url": "https://example.org"}])
    )
    monkeypatch.setattr(rt.tools.web, "extract", lambda *a, **k: {"results": []})
    assert "Не удалось прочитать" in rt.reply("papa", "@research тест").text


def test_clean_links():
    hits = search_ok(
        [
            {"url": url}
            for url in [
                "https://example.org/a#1",
                "https://example.org/a#2",
                "javascript:void()",
                "https://example.org/>",
            ]
        ]
    )
    assert hits["data"]["web"] == [{"url": "https://example.org/a", "position": 1}]


def test_turn_search_off_during_research(home, monkeypatch):
    rt = AgentRuntime(home, ScriptedChat(['{"queries":["один","два"]}']))
    chat = rt.sessions.create_chat("papa")["id"]
    queries = []

    def search(query, limit):
        queries.append(query)
        rt.sessions.set_web_search("papa", chat, False)
        return search_ok([{"url": "https://example.org"}])

    monkeypatch.setattr(rt.tools.web, "search", search)
    assert "Поиск выключен" in rt.reply("papa", "@research тест", chat_id=chat).text
    assert queries == ["один"]


def test_long_telegram_answer():
    import asyncio
    from unittest.mock import AsyncMock

    from family_agent.integrations.telegram_bot import send_answer

    message = AsyncMock()
    text = "А" * 3000 + "\n" + "Б" * 4900
    asyncio.run(send_answer(message, text))
    parts = [call.args[0] for call in message.answer.await_args_list]
    assert [len(part) for part in parts] == [3000, 4000, 900]
    assert "".join(parts) == text.replace("\n", "")


def test_maps_search(home, monkeypatch):
    from urllib.parse import parse_qs, urlparse

    from family_agent.search.places import map_links

    rt = AgentRuntime(home, ScriptedChat(["unused"]))
    queries = []

    def search(q, limit):
        queries.append(q)
        return search_ok(
            [
                {"url": url, "title": "Музей — Яндекс мусор"}
                for url in [
                    "https://yandex.ru/maps/org/museum/123/reviews/",
                    "https://yandex.ru/maps/org/other/123/?ll=1",
                    "https://www.google.com/maps/place/Museum/",
                    "https://www.google.com/maps/search/",
                    "https://support.google.com/maps/place/a",
                    "https://yandex.ru.example.org/maps/org/bad/1/",
                ]
            ]
        )

    monkeypatch.setattr(rt.tools.web, "search", search)
    topic = "Музей & парк #2"
    assert "включите" in rt.reply("papa", "@maps " + topic, web_search=False).text
    assert not queries
    result = rt.reply("papa", "@maps " + topic, web_search=True).text
    assert queries == [
        topic + " site:yandex.ru/maps/org",
        topic + " site:google.com/maps/place",
    ]
    assert result.count("/123/") == 1 and "/maps/place/Museum/" in result
    assert all(x not in result for x in ["мусор", "support.", "example.org", "reviews"])
    for (_, url), key in zip(map_links(topic), ["text", "query"]):
        assert parse_qs(urlparse(url).query)[key] == [topic]
        assert url in result
    assert rt.model.replies == ["unused"]


def test_afisha_search_and_research(home, monkeypatch):
    rt = AgentRuntime(
        home,
        ScriptedChat(
            [
                '{"queries":["музей"]}',
                '{"ids":[2,1]}',
                '{"findings":[{"text":"Выставка","ids":[1]}]}',
            ]
        ),
    )

    def search(q, limit):
        return search_ok(
            [
                {"url": url, "title": "Музей"}
                for url in [
                    "https://www.afisha.ru/msk/museum/1/",
                    "https://afisha.yandex.ru/moscow/art/museum?lat=1",
                    "https://daily.afisha.ru/news/1/",
                    "https://fake.afisha.yandex.ru/event/",
                ]
            ]
        )

    def extract(urls, limit, store):
        return {"results": [{"url": urls[0], "content": "Выставка"}]}

    monkeypatch.setattr(rt.tools.web, "search", search)
    monkeypatch.setattr(rt.tools.web, "extract", extract)
    for prefix in ["", "@research "]:
        text = rt.reply("papa", prefix + "@afisha музей").text
        assert "https://www.afisha.ru" in text and "https://afisha.yandex.ru" in text
        assert not any(x in text for x in ["daily.", "fake.", "lat="])
        assert ("Выставка [1]" in text) == bool(prefix)


def test_research_model_unavailable(home, monkeypatch):
    from family_agent.integrations.llm import ModelUnavailable

    class Offline:
        def complete(self, messages):
            raise ModelUnavailable("offline")

    rt = AgentRuntime(home, Offline())
    monkeypatch.setattr(
        rt.tools.web, "search", lambda *_: search_ok([{"url": "https://example.org/a"}])
    )
    monkeypatch.setattr(
        rt.tools.web,
        "extract",
        lambda *a, **k: {
            "results": [{"url": "https://example.org/a", "content": "BODY"}]
        },
    )
    answer = rt.reply("papa", "@research тест").text
    assert "Сервер модели недоступен" in answer and "https://example.org/a" in answer
    assert "BODY" not in answer


def test_search_progress_before_network_and_in_history(home, monkeypatch):
    rt = AgentRuntime(
        home,
        ScriptedChat(
            [
                '{"queries":["экскурсии","/me/private"]}',
                '{"findings":[{"text":"Музей","ids":[1]}]}',
            ]
        ),
    )
    chat = rt.sessions.create_chat("papa")["id"]
    snapshots = []

    def search(query, limit):
        snapshots.append(rt.runs.list("papa", chat)[-1])
        return search_ok([{"url": "https://example.org/path?hidden=1"}])

    def extract(urls, limit, store):
        snapshots.append(rt.runs.list("papa", chat)[-1])
        return {"results": [{"url": urls[0], "content": "Музей"}]}

    monkeypatch.setattr(rt.tools.web, "search", search)
    monkeypatch.setattr(rt.tools.web, "extract", extract)
    rt.reply("papa", "@research тест", chat_id=chat)
    search_step, read_step = snapshots
    assert search_step["status"] == "running"
    assert search_step["actions"] == ["research_plan", "web_search"]
    assert search_step["action_details"] == ["", "экскурсии"]
    assert read_step["action_details"][-1] == "example.org"
    saved = rt.runs.list("papa", chat)[-1]
    assert saved["action_details"] == ["", "экскурсии", "example.org", ""]
    assert not rt.runs.list("mama", chat)


def test_explore_records_only_allowed_queries(home, monkeypatch):
    rt = AgentRuntime(
        home,
        ScriptedChat(
            [
                'Action: web_search\nAction Input: {"query":"/me/private"}',
                'Action: web_search\nAction Input: {"q":"музей","site":"afisha.ru"}',
                'Final Answer: {"facts":[]}',
                "Final Answer: Ок",
            ]
        ),
    )
    chat = rt.sessions.create_chat("papa")["id"]
    monkeypatch.setattr(
        rt.tools.web,
        "search",
        lambda *_: search_ok([{"url": "https://www.afisha.ru/msk/"}]),
    )
    rt.reply("papa", "@explore музей", chat_id=chat)
    assert rt.runs.list("papa", chat)[-1]["action_details"] == ["музей site:afisha.ru"]
