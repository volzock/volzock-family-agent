from __future__ import annotations

from family_agent.agents.capabilities import CapabilityResolver
from family_agent.agents.definitions import (
    AgentSpec,
    load_markdown_agents,
    parse_frontmatter,
    save_agent,
)
from family_agent.agents.shares import ShareStore
from family_agent.calendar.acl import CalendarAcl
from family_agent.calendar.store import CalendarStore
from family_agent.chat.identity import IdentityStore
from family_agent.core.react import ReactLoop
from family_agent.core.runtime import AgentRuntime
from family_agent.core.tools import ToolBelt
from family_agent.files.bash import JailedBash
from family_agent.files.filesystem import FamilyFilesystem
from family_agent.integrations.llm import ScriptedChat
from family_agent.integrations.mcp_client import McpHub
from family_agent.planning.shopping import ShoppingList
from family_agent.storage.index import MemoryIndex
from family_agent.storage.memory import MemoryStore
from family_agent.tasks.store import TaskStore


def make_tools(home):
    identity = IdentityStore(home)
    index = MemoryIndex(home.index_path)
    acl = CalendarAcl(home.calendar_acl)
    memory = MemoryStore(home, index, acl)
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
    return tools, capabilities


def test_markdown_agent_roundtrip(home):
    spec = AgentSpec(
        id="cook",
        description="Помогает с рецептами",
        mode="subagent",
        system="Ищи рецепты и ничего не записывай.",
        tools=["web_search", "web_extract"],
        skills=["shopping"],
    )
    path = save_agent(home.users_dir / "papa" / "agents", spec)
    loaded = load_markdown_agents(path.parent, "papa")
    assert loaded["cook"].mode == "subagent"
    assert "web_search" in loaded["cook"].tools
    meta, body = parse_frontmatter(path.read_text(encoding="utf-8"))
    assert meta["description"] == "Помогает с рецептами"
    assert "рецепты" in body


def test_personal_agent_hidden_from_other_member(home):
    tools, capabilities = make_tools(home)
    shares = tools.shares
    tools.tool_add_agent(
        "papa",
        {
            "id": "papa-notes",
            "description": "Личный помощник папы",
            "mode": "primary",
            "system": "Помогай только папе.",
            "scope": "personal",
        },
    )
    assert "papa-notes" in capabilities.agents_for("papa")
    assert "papa-notes" not in capabilities.agents_for("mama")
    shares.publish("papa", "agent", "papa-notes", "family")
    capabilities.shares.reload()
    assert "papa:papa-notes" in capabilities.agents_for("mama")


def test_explore_agent_cannot_write_memory(home):
    tools, capabilities = make_tools(home)
    tools.current_agent = capabilities.resolve_agent("papa", "explore")
    tools.allow_subagent = False
    names = tools.names([])
    assert "web_search" in names
    assert "write_memory" not in names
    assert "subagent" not in names
    try:
        tools.call("papa", "write_memory", {"path": "family/facts.md", "content": "x"}, [])
        raised = False
    except Exception:
        raised = True
    assert raised


def test_primary_agent_can_launch_subagent(home):
    runtime = AgentRuntime(
        home,
        model=ScriptedChat(
            [
                'Thought: поручу поиск\nAction: subagent\nAction Input: {"agent": "explore", "prompt": "найди факт"}',
                "Final Answer: без проверки",
                "Thought: исследование готово\nFinal Answer: субагент закончил поиск",
                "Thought: отвечаю родителю\nFinal Answer: нашёл в памяти пусто",
            ]
        ),
    )
    chat = runtime.sessions.create_chat("papa", agent_id="family")
    reply = runtime.reply("papa", "узнай факт", auto_approve=True, chat_id=chat["id"])
    assert "нашёл в памяти пусто" in reply.text
    history = runtime.sessions.history("papa", 20, chat["id"])
    assert history[-1]["content"] == "нашёл в памяти пусто"


def test_web_search_toggle_hides_web_tools(home):
    tools, capabilities = make_tools(home)
    tools.current_agent = capabilities.resolve_agent("papa", "family")
    tools.web_enabled = False
    names = tools.names([])
    assert "web_search" not in names
    assert "list_tasks" in names
    tools.web_enabled = True
    assert "web_search" not in tools.names([])
    tools.current_agent = capabilities.resolve_agent("papa", "explore")
    assert "web_search" in tools.names([])


def test_update_agent_rewrites_markdown(home):
    tools, _capabilities = make_tools(home)
    tools.tool_add_agent(
        "papa",
        {"id": "cook", "description": "Рецепты", "mode": "primary", "system": "Готовь.", "scope": "personal"},
    )
    tools.tool_update_agent(
        "papa",
        "cook",
        {"description": "Рецепты и меню", "mode": "subagent", "system": "Только рецепты.", "skills": ["shopping"]},
    )
    text = (home.users_dir / "papa" / "agents" / "cook.md").read_text(encoding="utf-8")
    assert "Рецепты и меню" in text
    assert "mode: subagent" in text
    assert "shopping" in text


def test_agent_command_lists_and_selects(home):
    runtime = AgentRuntime(home, model=ScriptedChat(["Thought: ок\nFinal Answer: ок"]))
    listing = runtime.reply("papa", "/agents", auto_approve=True)
    assert "general" in listing.text
    switched = runtime.reply("papa", "/agent planner", auto_approve=True)
    assert "planner" in switched.text
    assert runtime.sessions.selected_agent("papa") == "planner"
