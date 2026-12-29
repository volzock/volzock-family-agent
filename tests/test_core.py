from __future__ import annotations

from datetime import date

import pytest

from family_agent.agents.capabilities import CapabilityResolver
from family_agent.agents.shares import ShareStore
from family_agent.calendar.acl import CalendarAcl
from family_agent.calendar.store import CalendarStore
from family_agent.chat.identity import IdentityStore
from family_agent.chat.session import SessionStore
from family_agent.core.context import ContextBuilder
from family_agent.core.hitl import HitlStore
from family_agent.core.react import ReactLoop
from family_agent.core.runtime import AgentRuntime
from family_agent.core.tools import ToolBelt
from family_agent.files.bash import JailedBash
from family_agent.files.filesystem import FamilyFilesystem
from family_agent.integrations.llm import ScriptedChat
from family_agent.integrations.mcp_client import McpHub
from family_agent.planning.digest import DigestBuilder
from family_agent.planning.shopping import ShoppingList
from family_agent.storage.index import MemoryIndex
from family_agent.storage.markdown_ops import (
    parse_checklist,
    parse_epics,
    parse_events,
    parse_tasks,
)
from family_agent.storage.memory import MemoryStore
from family_agent.tasks.store import TaskStore


def stack(settings):
    identity = IdentityStore(settings)
    index = MemoryIndex(settings.index_path)
    acl = CalendarAcl(settings.calendar_acl)
    memory = MemoryStore(settings, index, acl)
    memory.rebuild()
    return identity, index, acl, memory


def test_memory_acl_and_index(home):
    identity, index, acl, memory = stack(home)
    memory.write("papa", "family/facts.md", "# Факты\n\nУ Маши аллергия на орехи.\n")
    memory.write("papa", "people/papa/notes.md", "секрет папы\n")
    with pytest.raises(PermissionError):
        memory.read("mama", "people/papa/notes.md")
    hits = memory.search("mama", "секрет папы", 5)
    assert hits == []
    hits = memory.search("papa", "аллергия", 5)
    assert any("facts.md" in hit["path"] for hit in hits)


def test_parsers_and_shopping(home):
    _, _, _, memory = stack(home)
    shopping = ShoppingList(memory)
    shopping.add("papa", "молоко")
    shopping.check("papa", "молоко")
    items = parse_checklist(memory.read("mama", "family/shopping.md"))
    assert items[0]["done"] is True


def test_calendar_acl_view_only(home):
    _, _, acl, memory = stack(home)
    store = CalendarStore(memory, acl)
    store.add_event("mama", "врач", "2026-12-20", "10:00", scope="personal")
    with pytest.raises(PermissionError):
        store.list_events("papa", date="2026-12-20", owner_id="mama")
    assert memory.search("papa", "врач", 5) == []
    acl.request("mama", "papa")
    acl.grant("mama", viewer_id="papa")
    events = store.list_events("papa", date="2026-12-20", owner_id="mama")
    assert events[0]["title"] == "врач"
    with pytest.raises(PermissionError):
        store.add_event("papa", "чужое", "2026-12-20", scope="personal", owner_id="mama")
    acl.revoke("mama", viewer_id="papa")
    with pytest.raises(PermissionError):
        store.list_events("papa", date="2026-12-20", owner_id="mama")
    parsed = parse_events(memory.read("mama", "people/mama/calendar.md"))
    assert parsed[0].title == "врач"
    family_event = store.add_event("papa", "ужин", "2026-12-21", "19:00")
    month_events = store.list_events("papa", month="2026-12")
    assert any(item["id"] == family_event["id"] for item in month_events)
    assert store.list_events("papa", month="2026-11") == []


def test_tasks_acl_and_digest(home):
    identity, _, acl, memory = stack(home)
    tasks = TaskStore(memory)
    family_task = tasks.add_task("papa", "купить фильтр", assignee="papa", due=date.today().isoformat())
    tasks.add_task("mama", "личный секрет", scope="personal", due=date.today().isoformat())
    with pytest.raises(PermissionError):
        memory.read("papa", "people/mama/tasks.md")
    visible = tasks.list_tasks("papa")
    assert any(item["id"] == family_task["id"] for item in visible)
    assert all(item["title"] != "личный секрет" for item in visible)
    tasks.update_task("papa", family_task["id"], status="doing", start="18:00", end="19:30")
    saved = memory.read("papa", "family/tasks.md")
    assert "doing" in saved
    assert "start: 18:00" in saved
    assert "end: 19:30" in saved
    with pytest.raises(ValueError):
        tasks.update_task("papa", family_task["id"], start="20:00", end="19:00")
    digest = DigestBuilder(home, CalendarStore(memory, acl), tasks).build(identity.family.by_id("papa"))
    assert "купить фильтр" in digest
    assert "личный секрет" not in digest
    parse_tasks(memory.read("papa", "family/tasks.md"))
    epic = tasks.add_epic("papa", "ремонт кухни", description="шкафы и плитка")
    tasks.update_task("papa", family_task["id"], epic=epic["id"])
    linked = tasks.list_tasks("papa", epic=epic["id"])
    assert linked[0]["title"] == "купить фильтр"
    personal_epic = tasks.add_epic("mama", "личный эпик", scope="personal")
    with pytest.raises(PermissionError):
        memory.read("papa", "people/mama/epics.md")
    assert all(item["id"] != personal_epic["id"] for item in tasks.list_epics("papa"))
    parsed_epics = parse_epics(memory.read("papa", "family/epics.md"))
    assert parsed_epics[0].title == "ремонт кухни"
    assert parsed_epics[0].description == "шкафы и плитка"


def test_bash_roots(home):
    _, index, _, _ = stack(home)
    fs = FamilyFilesystem(home, index)
    bash = JailedBash(home, fs)
    fs.save_upload("papa", "note.txt", b"hello", dest_virtual="/me/note.txt")
    fs.save_upload("mama", "secret.txt", b"nope", dest_virtual="/people/mama/secret.txt")
    listing = bash.run("papa", "ls /me")
    assert "note.txt" in listing
    with pytest.raises(PermissionError):
        bash.validate("papa", "ls /people/mama")
    with pytest.raises(PermissionError):
        bash.validate("papa", "cat /etc/passwd")
    bash.validate("papa", "mv /family/inbox/a.txt /me/a.txt")
    with pytest.raises(PermissionError):
        bash.validate("papa", "mv /me/note.txt /people/mama/note.txt")
    assert bash.is_mutating("rm /family/docs/old.pdf")
    assert not bash.is_mutating("cat /me/note.txt")


def test_hitl_and_react(home):
    identity, index, acl, memory = stack(home)
    memory.write("papa", "family/facts.md", "У Маши аллергия на орехи.\n")
    hitl = HitlStore(home)
    item = hitl.create("papa", "papa", "bash", {"tool": "bash", "args": {"command": "rm /me/a"}})
    assert hitl.resolve(item["id"], "papa", False)["status"] == "denied"
    shares = ShareStore(home.shares_yaml)
    capabilities = CapabilityResolver(home, shares)
    fs = FamilyFilesystem(home, index)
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
        capabilities,
        shares,
        McpHub(),
    )
    assert tools.needs_hitl("bash", {"command": "rm /me/a"}) == "bash"
    assert tools.needs_hitl("mcp.papa.calendar.list", {}) == "mcp"
    model = ScriptedChat(
        [
            'Thought: ищу\nAction: search_memory\nAction Input: {"query": "аллергия"}',
            "Thought: нашёл\nFinal Answer: у Маши аллергия на орехи",
        ]
    )
    result = ReactLoop(model, tools).run(
        "papa",
        [{"role": "user", "content": "что с аллергией?"}],
        [],
        auto_approve=True,
    )
    assert "аллергия" in result.answer


def test_skills_context_and_shares(home):
    identity, index, acl, memory = stack(home)
    shares = ShareStore(home.shares_yaml)
    capabilities = CapabilityResolver(home, shares)
    papa_skills = capabilities.skills_for("papa")
    mama_skills = capabilities.skills_for("mama")
    assert "secret-skill" in papa_skills
    assert "secret-skill" not in mama_skills
    shares.publish("papa", "skill", "secret-skill", "family")
    assert "secret-skill" in capabilities.skills_for("mama")
    shares.unpublish("papa", "skill", "secret-skill")
    assert "secret-skill" not in capabilities.skills_for("mama")
    shares.merge(["papa", "mama"])
    assert "secret-skill" in capabilities.skills_for("mama")
    shares.unmerge("mama")
    assert "secret-skill" not in capabilities.skills_for("mama")
    context = ContextBuilder(home, memory, capabilities, McpHub())
    messages = context.build(
        identity.family.by_id("papa"),
        "покупки",
        [],
        "",
        [],
        [],
    )
    blob = "\n".join(m["content"] for m in messages)
    assert "Вести список покупок" in blob
    assert "Тело навыка покупок" not in blob
    assert capabilities.user_config("papa")
    mama_env = (home.users_dir / "mama" / ".env").read_text(encoding="utf-8")
    papa_cfg = (home.users_dir / "papa" / "opencode.json").read_text(encoding="utf-8")
    assert "only-mama" not in papa_cfg
    assert "SECRET_MAMA" in mama_env


def test_compaction_keeps_recent(home):
    sessions = SessionStore(home)
    chat = sessions.create_chat("papa")
    for i in range(8):
        sessions.add("papa", "user", f"старое {i}", chat["id"])
        sessions.add("papa", "assistant", f"ответ {i}", chat["id"])
    model = ScriptedChat(["сводка: аллергия сохранена"])
    sessions.compact_if_needed("papa", model, chat["id"])
    history = sessions.history("papa", 20, chat["id"])
    assert len(history) == 16
    assert "сводка" in sessions.summary("papa", chat["id"])
    recent = sessions.history("papa", home.compaction_keep_turns, chat["id"])
    assert len(recent) == home.compaction_keep_turns


def test_chat_history_is_private_and_listed(home):
    sessions = SessionStore(home)
    first = sessions.create_chat("papa")
    sessions.add("papa", "user", "купить хлеб", first["id"])
    sessions.add("papa", "assistant", "записал", first["id"])
    second = sessions.create_chat("papa")
    sessions.add("papa", "user", "другая тема", second["id"])
    mama = sessions.create_chat("mama")
    sessions.add("mama", "user", "секрет мамы", mama["id"])
    titles = [item["title"] for item in sessions.list_chats("papa")]
    assert "купить хлеб" in titles
    assert "другая тема" in titles
    assert all(item["title"] != "секрет мамы" for item in sessions.list_chats("papa"))
    with pytest.raises(KeyError):
        sessions.get_chat("papa", mama["id"])
    papa_first = sessions.history("papa", 20, first["id"])
    assert [item["content"] for item in papa_first] == ["купить хлеб", "записал"]


def test_runtime_digest_prompt_and_morning(home):
    (home.family_yaml).write_text(
        """
members:
  - id: papa
    name: Папа
    role: parent
    pin: "1111"
    morning_digest_time: null
    morning_digest_enabled: true
""".strip(),
        encoding="utf-8",
    )
    runtime = AgentRuntime(home, model=ScriptedChat(["Thought: готово\nFinal Answer: ок"]))
    first = runtime.reply("papa", "привет")
    assert "Во сколько присылать план на день?" in first.text
    second = runtime.reply("papa", "7:30")
    assert "7:30" in second.text
    runtime.identity.reload()
    assert runtime.identity.family.by_id("papa").morning_digest_time == "7:30"
