from __future__ import annotations

from pathlib import Path
from typing import Any

from family_agent.agents import AgentSpec, builtins, load_markdown_agents, merge_agent, spec_from_mapping
from family_agent.config import Settings
from family_agent.opencode_config import load_env_file, load_opencode, skill_roots
from family_agent.shares import ShareStore
from family_agent.skills import Skill, discover_skills


class CapabilityResolver:
    def __init__(self, settings: Settings, shares: ShareStore):
        self.settings = settings
        self.shares = shares

    def family_config(self) -> dict[str, Any]:
        env = load_env_file(self.settings.family_dir / ".env")
        return load_opencode(self.settings.family_dir / "opencode.json", env)

    def user_config(self, member_id: str) -> dict[str, Any]:
        env = load_env_file(self.settings.users_dir / member_id / ".env")
        return load_opencode(self.settings.users_dir / member_id / "opencode.json", env)

    def skills_for(self, member_id: str) -> dict[str, Skill]:
        roots: list[tuple[str, Path]] = []
        family_cfg = self.family_config()
        for root in skill_roots(family_cfg, self.settings.family_dir):
            roots.append(("family", root))
        owners = self.shares.visible_owners(member_id)
        for owner in owners:
            if owner == "family":
                continue
            cfg = self.user_config(owner)
            for root in skill_roots(cfg, self.settings.users_dir / owner):
                skill_map = discover_skills([(owner, root)])
                for skill in skill_map.values():
                    if owner == member_id or self.shares.shared_with(member_id, owner, "skill", skill.id):
                        roots.append((owner, root))
                        break
        return discover_skills(roots)

    def mcp_servers_for(self, member_id: str) -> dict[str, dict[str, Any]]:
        servers: dict[str, dict[str, Any]] = {}
        family_cfg = self.family_config()
        family_env = load_env_file(self.settings.family_dir / ".env")
        for name, spec in ((family_cfg.get("mcp") or {}).get("servers") or {}).items():
            item = dict(spec)
            item["owner"] = "family"
            item["server"] = name
            item["environment"] = {**(item.get("environment") or {}), **family_env}
            servers[f"family:{name}"] = item
        owners = self.shares.visible_owners(member_id)
        for owner in owners:
            if owner == "family":
                continue
            cfg = self.user_config(owner)
            env = load_env_file(self.settings.users_dir / owner / ".env")
            for name, spec in ((cfg.get("mcp") or {}).get("servers") or {}).items():
                if owner != member_id and not self.shares.shared_with(member_id, owner, "mcp", name):
                    continue
                item = dict(spec)
                item["owner"] = owner
                item["server"] = name
                item["environment"] = {**(item.get("environment") or {}), **env}
                servers[f"{owner}:{name}"] = item
        return servers

    def _agents_from(self, owner: str, base: Path, config: dict[str, Any]) -> dict[str, AgentSpec]:
        found = load_markdown_agents(base / "agents", owner)
        for agent_id, raw in (config.get("agents") or {}).items():
            overlay = spec_from_mapping(str(agent_id), raw or {}, owner)
            if agent_id in found:
                found[agent_id] = merge_agent(found[agent_id], overlay)
            else:
                found[str(agent_id)] = overlay
        return found

    def agents_for(self, member_id: str) -> dict[str, AgentSpec]:
        agents = builtins()
        family_cfg = self.family_config()
        for agent_id, spec in self._agents_from("family", self.settings.family_dir, family_cfg).items():
            agents[agent_id] = spec
        owners = self.shares.visible_owners(member_id)
        for owner in owners:
            if owner == "family":
                continue
            cfg = self.user_config(owner)
            for agent_id, spec in self._agents_from(owner, self.settings.users_dir / owner, cfg).items():
                if owner == member_id or self.shares.shared_with(member_id, owner, "agent", agent_id):
                    key = agent_id if owner == member_id else f"{owner}:{agent_id}"
                    agents[key] = spec
        return {key: spec for key, spec in agents.items() if not spec.disabled}

    def default_agent_id(self, member_id: str) -> str:
        user_default = str(self.user_config(member_id).get("default_agent") or "")
        family_default = str(self.family_config().get("default_agent") or "family")
        agents = self.agents_for(member_id)
        for candidate in (user_default, family_default, "family"):
            spec = agents.get(candidate)
            if spec and spec.mode in {"primary", "all"} and not spec.hidden:
                return candidate
        for agent_id, spec in agents.items():
            if spec.mode in {"primary", "all"} and not spec.hidden:
                return agent_id
        return "family"

    def resolve_agent(self, member_id: str, agent_id: str | None) -> AgentSpec:
        agents = self.agents_for(member_id)
        wanted = agent_id or self.default_agent_id(member_id)
        spec = agents.get(wanted)
        if spec:
            return spec
        return agents.get(self.default_agent_id(member_id)) or builtins()["family"]

    def skills_for_agent(self, member_id: str, agent: AgentSpec) -> dict[str, Skill]:
        skills = self.skills_for(member_id)
        if not agent.skills:
            return skills
        allowed = set(agent.skills)
        return {
            key: skill
            for key, skill in skills.items()
            if skill.id in allowed or key in allowed
        }

    def mcp_servers_for_agent(self, member_id: str, agent: AgentSpec) -> dict[str, dict[str, Any]]:
        servers = self.mcp_servers_for(member_id)
        if not agent.mcp:
            return servers
        allowed = set(agent.mcp)
        return {
            key: spec
            for key, spec in servers.items()
            if key in allowed or spec.get("server") in allowed
        }
