from family_agent.agents.availability import describe
from family_agent.core.runtime import AgentRuntime
from family_agent.integrations.llm import ScriptedChat


def test_general_calendar(home):
    rt = AgentRuntime(home, ScriptedChat([
        '**Action:** `subagent`\n**Action Input:**\n```json\n'
        '{"agent":"planner","prompt":"Добавь кино"}\n```\n'
        '**Observation:** выдумано\n**Final Answer:** выдумано',
        '{"action":"add_event","action_input":{"title":"Кино","date":"2027-01-17",'
        '"time":"19:30","scope":"personal"}}',
        'Final Answer: Записано',
        'Final Answer: Готово',
    ]))
    chat = rt.sessions.create_chat("papa", agent_id="general")
    reply = rt.reply("papa", "Добавь кино", auto_approve=True, chat_id=chat["id"], web_search=False)
    assert reply.text == "Готово"
    runs = rt.runs.list("papa", chat["id"])
    assert {r["agent_id"]: r["actions"] for r in runs} == {
        "general": ["subagent"], "planner": ["add_event"]
    }
    assert (home.data_dir / "memory/people/papa/calendar.md").read_text().count("Кино") == 1


def test_delegates(home):
    rt = AgentRuntime(home, ScriptedChat([]))
    info = describe(rt, "papa", "general", False)
    assert "planner" in info["delegates"]
    assert "general" not in info["delegates"]
    assert describe(rt, "papa", "planner", False)["tools"]["add_event"] == "available"


def test_quoted_action_is_only_text(home):
    rt = AgentRuntime(home, ScriptedChat([
        'Final Answer: Пример\nAction: add_event\nAction Input: '
        '{"title":"Кино","date":"2027-01-17","time":"19:30","scope":"personal"}'
    ]))
    chat = rt.sessions.create_chat("papa", agent_id="planner")
    reply = rt.reply("papa", "Приведи пример", auto_approve=True, chat_id=chat["id"], web_search=False)
    assert reply.text.startswith("Пример")
    assert "Кино" not in (home.data_dir / "memory/people/papa/calendar.md").read_text()
