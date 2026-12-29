"""Effective permissions for a new turn, without invoking any tool."""

from copy import copy

from family_agent.integrations.mcp_client import McpHub, run_async
from family_agent.services.client import SYSTEM_TOOLS


def targets(agents, agent, chain, depth, web_enabled):
    if len(chain) > depth or agent.id == "explore":
        return {}
    return {
        key: spec for key, spec in agents.items()
        if not spec.hidden and spec.mode in {"all", "subagent"}
        and key not in chain and agent.effect("subagent", key) != "deny"
        and (spec.id != "explore" or web_enabled)
    }


def describe(runtime, member, key, web_enabled):
    agents = runtime.capabilities.agents_for(member)
    agent = agents[key]
    if agent.hidden:
        raise KeyError(key)
    delegates = targets(agents, agent, [key], runtime.settings.max_depth, web_enabled)
    tools = copy(runtime.tools)
    tools.current_agent = agent
    tools.web_enabled = web_enabled
    tools.allow_subagent = bool(delegates)
    servers = runtime.capabilities.mcp_servers_for_agent(member, agent)
    catalog = run_async(McpHub().refresh(servers)) if servers else []
    errors = {item["name"] for item in catalog if item.get("unavailable")}
    available = set(tools.names(catalog))
    states = {}
    for name in sorted(available):
        if name.startswith("mcp.") or agent.effect(name) == "ask" or name == "add_mcp_server":
            states[name] = "ask"
        elif name in {"bash", "add_agent"}:
            states[name] = "conditional"
        else:
            states[name] = "available"
    for group, actions in SYSTEM_TOOLS.items():
        server = "system:" + group
        for action in actions.split():
            name = f"mcp.system.{group}.{action}" if runtime.distributed else action
            if name not in states:
                states[name] = "error" if server in errors else "disabled"
    for server in errors:
        if not server.startswith("system:"):
            states[server] = "error"
    for name in ("read_memory", "write_memory", "bash", "send_file", "subagent"):
        states.setdefault(name, "disabled")
    return {"tools": states, "delegates": {k: agent.effect("subagent", k) for k in delegates}}
