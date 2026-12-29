from datetime import datetime, timedelta

import pytest

from family_agent.core.hitl import HitlStore
from family_agent.core.runtime import AgentRuntime
from family_agent.integrations.llm import ScriptedChat


def test_decision_is_final_and_expires_without_polling(home):
    hitl = HitlStore(home)
    id = hitl.create("papa", "papa", "mcp", {})["id"]
    with pytest.raises(PermissionError):
        hitl.resolve(id, "mama", True)
    assert hitl.resolve(id, "papa", False)["status"] == "denied"
    assert hitl.resolve(id, "papa", True)["status"] == "denied"
    with pytest.raises(PermissionError):
        hitl.resolve(id, "mama", False)
    id = hitl.create("papa", "papa", "mcp", {})["id"]
    hitl.conn.execute(
        "UPDATE hitl SET expires_at=? WHERE id=?",
        ((datetime.now() - timedelta(seconds=1)).isoformat(), id),
    )
    assert hitl.resolve(id, "papa", True)["status"] == "expired"


@pytest.mark.parametrize("decision", ["denied", "approved", "expired"])
def test_system_approval(home, decision, monkeypatch):
    action = "mcp.system.lists.create_list"
    runtime = AgentRuntime(
        home,
        ScriptedChat(
            ["Action: " + action + '\nAction Input: {"title":"Пример"}', "Final Answer: Готово"]
        ),
    )
    calls = []

    async def execute(name, args):
        calls.append((name, args))
        return "ok"

    def resolve(user, approver, kind, payload):
        assert user == approver == "papa" and kind == "mcp"
        assert payload == {"tool": action, "args": {"title": "Пример"}}
        return decision

    monkeypatch.setattr(runtime.mcp, "call", execute)
    runtime.loop.run("papa", [], [{"name": action}], hitl_waiter=resolve)
    assert len(calls) == int(decision == "approved")
