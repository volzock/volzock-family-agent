from __future__ import annotations

import json
import os
from typing import Any, Callable
from urllib.parse import urlparse

from family_agent.agents.capabilities import CapabilityResolver
from family_agent.agents.shares import ShareStore
from family_agent.calendar.acl import CalendarAcl
from family_agent.calendar.store import CalendarStore
from family_agent.chat.identity import IdentityStore
from family_agent.config.io import atomic_write
from family_agent.config.settings import Settings
from family_agent.core.runs import public_query
from family_agent.files.bash import JailedBash
from family_agent.files.filesystem import FamilyFilesystem
from family_agent.integrations.mcp_client import McpHub, run_async
from family_agent.planning.shopping import ShoppingList
from family_agent.search.places import SITES, card_url
from family_agent.search.web import WebToolkit, normalize_result_url
from family_agent.storage.memory import MemoryStore
from family_agent.tasks.store import TaskStore


class ToolError(Exception):
    pass


class ToolBelt:
    def __init__(
        self,
        settings: Settings,
        identity: IdentityStore,
        memory: MemoryStore,
        shopping: ShoppingList,
        calendar: CalendarStore,
        calendar_acl: CalendarAcl,
        tasks: TaskStore,
        fs: FamilyFilesystem,
        bash: JailedBash,
        capabilities: CapabilityResolver,
        shares: ShareStore,
        mcp: McpHub,
        reminder_cb: Callable[[str, str, str | None], str] | None = None,
        notify_cb: Callable[[str, str, dict], None] | None = None,
    ):
        self.settings = settings
        self.identity = identity
        self.memory = memory
        self.shopping = shopping
        self.calendar = calendar
        self.calendar_acl = calendar_acl
        self.tasks = tasks
        self.fs = fs
        self.bash = bash
        self.capabilities = capabilities
        self.shares = shares
        self.mcp = mcp
        self.reminder_cb = reminder_cb
        self.notify_cb = notify_cb
        self.outbound_files: list[dict[str, str]] = []
        self.web = WebToolkit(settings)
        self.background = []
        self.web_check = None
        self.web_progress = None
        self.sources = {}
        self.current_agent = None
        self.subagent_cb = None
        self.allow_subagent = True
        self.web_enabled = True

    def names(self, mcp_tools: list[dict]) -> list[str]:
        base = [
            "web_search",
            "web_extract",
            "search_memory",
            "read_memory",
            "write_memory",
            "append_memory",
            "list_shopping",
            "add_shopping_item",
            "check_shopping_item",
            "list_tasks",
            "add_task",
            "update_task",
            "complete_task",
            "list_epics",
            "add_epic",
            "update_epic",
            "list_events",
            "add_event",
            "update_event",
            "delete_event",
            "set_reminder",
            "set_morning_digest_time",
            "disable_morning_digest",
            "request_calendar_access",
            "grant_calendar_access",
            "deny_calendar_access",
            "revoke_calendar_access",
            "bash",
            "send_file",
            "skill",
            "add_skill",
            "add_mcp_server",
            "add_agent",
            "list_agents",
            "subagent",
            "share_capability",
            "unshare_capability",
            "merge_capabilities",
            "list_capabilities",
        ]
        if os.getenv("SERVICE") == "agent":
            from family_agent.services.client import SYSTEM_TOOLS

            moved = set(" ".join(SYSTEM_TOOLS.values()).split())
            base = [name for name in base if name not in moved]
        base.extend(t["name"] for t in mcp_tools if t["name"].startswith("mcp."))
        agent = self.current_agent
        if agent and agent.id == "explore":
            return [n for n in ("web_search", "web_extract")
                    if self.web_enabled and agent.effect(n) != "deny"]
        base = [n for n in base if n not in {"web_search", "web_extract"}]
        if agent and agent.tools:
            allowed = set(agent.tools)
            if agent.skills:
                allowed.add("skill")
            allowed.update(
                name
                for name in base
                if name.startswith("mcp.system.") and name.split(".")[-1] in agent.tools
            )
            if agent.mcp:
                allowed.update(
                    name
                    for name in base
                    if name.startswith("mcp.") and not name.startswith("mcp.system.")
                )
            if self.allow_subagent and agent.mode in {"primary", "all"}:
                allowed.add("subagent")
                allowed.add("list_agents")
            base = [name for name in base if name in allowed]
        if not self.allow_subagent:
            base = [name for name in base if name != "subagent"]
        return [n for n in base if not agent or n == "subagent" or agent.effect(n) != "deny"]

    def effect(self, name, args):
        if not self.current_agent:
            return "allow"
        if name == "subagent":
            resource = args.get("agent") or args.get("id") or "*"
        elif name == "bash":
            resource = args.get("command", "*")
        elif name.endswith("_memory") or name == "send_file":
            resource = args.get("path", "*")
        else:
            resource = args.get("id", "*")
        return self.current_agent.effect(name, str(resource))

    def needs_hitl(self, name: str, args: dict[str, Any]) -> str | None:
        if name == "add_agent" and str(args.get("scope") or "personal") == "family":
            return "agent"
        if name.startswith("mcp.") or name == "add_mcp_server":
            return "mcp"
        if name == "bash" and self.bash.is_mutating(str(args.get("command") or "")):
            return "bash"
        if name != "subagent" and self.effect(name, args) == "ask":
            return "permission"
        return None

    def approver_for(self, member_id: str, name: str) -> str:
        if name.startswith("mcp."):
            owner = name.split(".")[1]
            if owner not in {member_id, "family", "system"}:
                return owner
        return member_id

    def call(self, member_id: str, name: str, args: dict[str, Any], mcp_tools: list[dict]) -> str:
        result = self.call_raw(member_id, name, args, mcp_tools)
        text = result if isinstance(result, str) else json.dumps(result, ensure_ascii=False, indent=2)
        limit = self.settings.tool_output_max_bytes
        if len(text.encode("utf-8")) > limit:
            text = text.encode("utf-8")[:limit].decode("utf-8", errors="ignore") + "\n…обрезано"
        return text

    def call_raw(self, member_id: str, name: str, args: dict, mcp_tools: list[dict]):
        if name not in self.names(mcp_tools) or (name != "subagent" and self.effect(name, args) == "deny"):
            raise ToolError(f"Инструмент {name} недоступен этому агенту")
        if name in {"web_search","web_extract"} and self.web_check and not self.web_check():
            raise ToolError("Поиск выключен")
        handler = getattr(self, f"tool_{name}", None)
        if handler:
            result = handler(member_id, args)
        elif name.startswith("mcp."):
            result = run_async(self.mcp.call(name, args))
        else:
            raise ToolError(f"Неизвестный инструмент: {name}")
        if name in {"web_search", "web_extract"} and isinstance(result, dict):
            for item in result.get("data", {}).get("web", []) or result.get("results", []):
                url = normalize_result_url(str(item.get("url") or ""))
                if not url or item.get("error"):
                    continue
                title = str(item.get("title") or "")[:160] or self.sources.get(url, "")
                if name == "web_extract" and item.get("content"):
                    # The report has a source limit. Keep pages actually read ahead of search hits.
                    self.sources = {url: title, **{k: v for k, v in self.sources.items() if k != url}}
                elif name == "web_search":
                    self.sources.setdefault(url, title)
        return result

    def tool_web_search(self, member_id: str, args: dict) -> dict:
        query = args.get("query") or args.get("q")
        if not isinstance(query, str) or not query.strip():
            raise ToolError('Для web_search укажи вторую строку Action Input: {"query":"публичный запрос"}')
        if not public_query(query):
            raise ToolError("Для поиска нужен короткий публичный запрос")
        site = args.get("site")
        if site and not any(site in sites for sites in SITES.values()):
            raise ToolError("Неизвестный источник поиска")
        query = query.strip() + (f" site:{site}" if site else "")
        if self.web_progress:
            self.web_progress("web_search", query)
        if not site:
            return self.web.search(query, args.get("limit") or 5)
        response = self.web.search(query, 10)
        if not response.get("success"):
            return response
        cards = {}
        for item in response["data"]["web"]:
            url = card_url(item["url"], site)
            if url and public_query(url):
                key = url.rstrip("/").split("/")[-1] if site == "yandex.ru/maps/org" else url
                cards.setdefault(key, {**item, "url": url})
        return {"success": True, "data": {"web": list(cards.values())[:5]}}

    def tool_web_extract(self, member_id: str, args: dict) -> dict:
        urls = args.get("urls") or args.get("url") or []
        if isinstance(urls, str):
            urls = [urls]
        if not urls or not isinstance(urls, list) or not all(isinstance(url, str) and public_query(url) for url in urls):
            raise ToolError("Проверьте адреса страниц")
        if self.web_progress:
            hosts = [urlparse(normalize_result_url(url)).hostname for url in urls[:5]]
            self.web_progress("web_extract", ", ".join(dict.fromkeys(filter(None, hosts))))
        return self.web.extract(urls, args.get("char_limit"), store=False)

    def tool_search_memory(self, member_id: str, args: dict) -> list[dict]:
        return self.memory.search(member_id, str(args.get("query") or ""), self.settings.memory_hits)

    def tool_read_memory(self, member_id: str, args: dict) -> str:
        return self.memory.read(member_id, str(args["path"]))

    def tool_write_memory(self, member_id: str, args: dict) -> str:
        self.memory.write(member_id, str(args["path"]), str(args.get("content") or ""))
        return "записано"

    def tool_append_memory(self, member_id: str, args: dict) -> str:
        self.memory.append(member_id, str(args["path"]), str(args.get("content") or ""))
        return "добавлено"

    def tool_list_shopping(self, member_id: str, args: dict) -> list[dict]:
        return self.shopping.list_items(member_id)

    def tool_add_shopping_item(self, member_id: str, args: dict) -> list[dict]:
        return self.shopping.add(member_id, str(args["text"]))

    def tool_check_shopping_item(self, member_id: str, args: dict) -> list[dict]:
        return self.shopping.check(member_id, str(args["text"]))

    def tool_list_tasks(self, member_id: str, args: dict) -> list[dict]:
        return self.tasks.list_tasks(
            member_id,
            scope=args.get("scope"),
            mine=bool(args.get("mine")),
            status=args.get("status"),
            epic=args.get("epic"),
        )

    def tool_add_task(self, member_id: str, args: dict) -> dict:
        assignee = str(args.get("assignee") or "")
        if assignee:
            found = self.identity.family.by_name(assignee)
            assignee = found.id if found else assignee
        return self.tasks.add_task(
            member_id,
            title=str(args["title"]),
            scope=str(args.get("scope") or "family"),
            assignee=assignee,
            due=str(args.get("due") or ""),
            start=str(args.get("start") or ""),
            end=str(args.get("end") or ""),
            note=str(args.get("note") or ""),
            epic=str(args.get("epic") or ""),
            subtasks=args.get("subtasks"),
        )

    def tool_update_task(self, member_id: str, args: dict) -> dict:
        task_id = str(args["id"])
        fields = {k: args.get(k) for k in ("title", "status", "assignee", "due", "start", "end", "note", "epic", "subtasks")}
        return self.tasks.update_task(member_id, task_id, **fields)

    def tool_complete_task(self, member_id: str, args: dict) -> dict:
        return self.tasks.complete_task(member_id, str(args["id"]))

    def tool_list_epics(self, member_id: str, args: dict) -> list[dict]:
        return self.tasks.list_epics(member_id, scope=args.get("scope"))

    def tool_add_epic(self, member_id: str, args: dict) -> dict:
        return self.tasks.add_epic(
            member_id,
            title=str(args["title"]),
            scope=str(args.get("scope") or "family"),
            note=str(args.get("note") or ""),
            description=str(args.get("description") or ""),
        )

    def tool_update_epic(self, member_id: str, args: dict) -> dict:
        epic_id = str(args["id"])
        fields = {k: args.get(k) for k in ("title", "status", "note", "description")}
        return self.tasks.update_epic(member_id, epic_id, **fields)

    def tool_list_events(self, member_id: str, args: dict) -> list[dict]:
        owner = args.get("owner")
        if owner:
            found = self.identity.family.by_name(str(owner))
            owner = found.id if found else str(owner)
        return self.calendar.list_events(member_id, date=args.get("date"), owner_id=owner)

    def tool_add_event(self, member_id: str, args: dict) -> dict:
        return self.calendar.add_event(
            member_id,
            title=str(args["title"]),
            date=str(args["date"]),
            time=str(args.get("time") or ""),
            participants=args.get("participants") or [],
            reminder=str(args.get("reminder") or ""),
            scope=str(args.get("scope") or "family"),
            owner_id=args.get("owner"),
        )

    def tool_update_event(self, member_id: str, args: dict) -> dict:
        event_id = str(args["id"])
        fields = {k: args.get(k) for k in ("title", "date", "time", "participants", "reminder")}
        return self.calendar.update_event(member_id, event_id, **fields)

    def tool_delete_event(self, member_id: str, args: dict) -> str:
        self.calendar.delete_event(member_id, str(args["id"]))
        return "удалено"

    def tool_set_reminder(self, member_id: str, args: dict) -> str:
        if not self.reminder_cb:
            return "планировщик недоступен"
        return self.reminder_cb(member_id, str(args.get("text") or ""), args.get("fire_at"))

    def tool_set_morning_digest_time(self, member_id: str, args: dict) -> str:
        member = self.identity.family.by_id(member_id)
        member.morning_digest_time = str(args["time"])
        member.morning_digest_enabled = True
        self.identity.save_member(member)
        return f"сводка в {member.morning_digest_time}"

    def tool_disable_morning_digest(self, member_id: str, args: dict) -> str:
        member = self.identity.family.by_id(member_id)
        member.morning_digest_enabled = False
        self.identity.save_member(member)
        return "утренняя сводка выключена"

    def _resolve_member(self, value: str) -> str:
        found = self.identity.family.by_name(value)
        return found.id if found else value

    def tool_request_calendar_access(self, member_id: str, args: dict) -> dict:
        owner = self._resolve_member(str(args["owner"]))
        item = self.calendar_acl.request(owner, member_id)
        if self.notify_cb:
            requester = self.identity.family.by_id(member_id)
            self.notify_cb(
                owner,
                "calendar_request",
                {
                    "id": item["id"],
                    "text": f"{requester.name} просит посмотреть твой календарь. Разрешить только просмотр?",
                    "requester": member_id,
                },
            )
        return item

    def tool_grant_calendar_access(self, member_id: str, args: dict) -> dict:
        viewer = args.get("viewer")
        family = bool(args.get("family"))
        viewer_id = self._resolve_member(str(viewer)) if viewer else None
        return self.calendar_acl.grant(member_id, viewer_id=viewer_id, family=family, days=args.get("days"))

    def tool_deny_calendar_access(self, member_id: str, args: dict) -> str:
        requester = self._resolve_member(str(args["requester"]))
        self.calendar_acl.deny(member_id, requester)
        return "отказано"

    def tool_revoke_calendar_access(self, member_id: str, args: dict) -> str:
        viewer = args.get("viewer")
        family = bool(args.get("family"))
        viewer_id = self._resolve_member(str(viewer)) if viewer else None
        self.calendar_acl.revoke(member_id, viewer_id=viewer_id, family=family)
        return "доступ закрыт"

    def tool_bash(self, member_id: str, args: dict) -> str:
        return self.bash.run(member_id, str(args.get("command") or ""))

    def tool_send_file(self, member_id: str, args: dict) -> str:
        path, _ = self.fs.read_bytes(member_id, str(args["path"]))
        self.outbound_files.append({"member_id": member_id, "path": str(path), "name": path.name})
        return f"файл готов к отправке: {args['path']}"

    def tool_skill(self, member_id: str, args: dict) -> str:
        skills = (
            self.capabilities.skills_for_agent(member_id, self.current_agent)
            if self.current_agent
            else self.capabilities.skills_for(member_id)
        )
        skill_id = str(args.get("id") or "")
        skill = skills.get(skill_id)
        if not skill:
            raise ToolError(f"Навык {skill_id} недоступен")
        extra = "\n".join(skill.supporting)
        return f"{skill.body}\n\nbase: {skill.path.parent}\nfiles:\n{extra}"

    def tool_add_skill(self, member_id: str, args: dict) -> str:
        skill_id = str(args["id"])
        body = str(args.get("body") or "")
        dest = self.settings.users_dir / member_id / "skills" / skill_id / "SKILL.md"
        dest.parent.mkdir(parents=True, exist_ok=True)
        atomic_write(dest, body)
        return f"навык {skill_id} сохранён"

    def tool_add_mcp_server(self, member_id: str, args: dict) -> str:
        path = self.settings.users_dir / member_id / "opencode.json"
        raw = json.loads(path.read_text(encoding="utf-8"))
        servers = raw.setdefault("mcp", {}).setdefault("servers", {})
        name = str(args["name"])
        spec = {k: v for k, v in args.items() if k != "name"}
        servers[name] = spec
        atomic_write(path, json.dumps(raw, ensure_ascii=False, indent=2) + "\n")
        return f"MCP {name} записан в личный конфиг"

    def tool_share_capability(self, member_id: str, args: dict) -> str:
        audience = args.get("audience") or "family"
        if isinstance(audience, str) and audience != "family":
            audience = [self._resolve_member(audience)]
        elif isinstance(audience, list):
            audience = [self._resolve_member(str(x)) for x in audience]
        self.shares.publish(member_id, str(args["kind"]), str(args["name"]), audience)
        return "опубликовано"

    def tool_unshare_capability(self, member_id: str, args: dict) -> str:
        self.shares.unpublish(member_id, args.get("kind"), args.get("name"))
        if args.get("unmerge"):
            self.shares.unmerge(member_id)
        return "доступ закрыт"

    def tool_merge_capabilities(self, member_id: str, args: dict) -> str:
        others = args.get("members") or []
        members = [member_id] + [self._resolve_member(str(x)) for x in others]
        self.shares.merge(members)
        return "инструменты объединены"

    def tool_list_capabilities(self, member_id: str, args: dict) -> dict:
        skills = self.capabilities.skills_for(member_id)
        servers = self.capabilities.mcp_servers_for(member_id)
        agents = self.capabilities.agents_for(member_id)
        return {
            "skills": sorted({s.id for s in skills.values()}),
            "mcp": sorted(servers),
            "agents": sorted(agents),
        }

    def tool_list_agents(self, member_id: str, args: dict) -> list[dict]:
        items = []
        for agent_id, spec in self.capabilities.agents_for(member_id).items():
            if spec.hidden:
                continue
            item = spec.as_dict()
            item["id"] = agent_id
            items.append(item)
        return items

    def tool_add_agent(self, member_id: str, args: dict) -> str:
        from family_agent.agents.definitions import AgentSpec, save_agent

        agent_id = str(args["id"] or "")
        if agent_id == "family":
            raise ValueError("Используйте имя general")
        scope = str(args.get("scope") or "personal")
        spec = AgentSpec(
            id=agent_id,
            model=str(args.get("model") or ""),
            steps=int(args.get("steps") or 8),
            permissions=args.get("permissions") or [],
            description=str(args.get("description") or agent_id),
            mode=str(args.get("mode") or "primary"),
            system=str(args.get("system") or args.get("description") or ""),
            skills=[str(x) for x in (args.get("skills") or [])],
            mcp=[str(x) for x in (args.get("mcp") or [])],
            tools=[str(x) for x in (args.get("tools") or [])],
            color=str(args.get("color") or "#2f5d50"),
            owner="family" if scope == "family" else member_id,
        )
        folder = (
            self.settings.family_dir / "agents"
            if scope == "family"
            else self.settings.users_dir / member_id / "agents"
        )
        path = save_agent(folder, spec)
        return f"агент {agent_id} записан в {path}"

    def tool_update_agent(self, member_id: str, agent_id: str, args: dict) -> str:
        from family_agent.agents.definitions import save_agent

        current = self.capabilities.agents_for(member_id).get(agent_id)
        if not current:
            raise ToolError(f"Агент {agent_id} недоступен")
        if current.owner not in {member_id, "family"}:
            raise ToolError("Чужой агент нельзя менять")
        scope = str(args.get("scope") or ("family" if current.owner == "family" else "personal"))
        for key in ("model", "steps", "permissions"):
            if key in args:
                setattr(current, key, args[key])
        current.description = str(args.get("description") or current.description)
        current.mode = str(args.get("mode") or current.mode)
        current.system = str(args.get("system") if args.get("system") is not None else current.system)
        current.color = str(args.get("color") or current.color)
        if "skills" in args:
            current.skills = [str(item) for item in (args.get("skills") or [])]
        if "mcp" in args:
            current.mcp = [str(item) for item in (args.get("mcp") or [])]
        if "tools" in args:
            current.tools = [str(item) for item in (args.get("tools") or [])]
        current.owner = "family" if scope == "family" else member_id
        folder = (
            self.settings.family_dir / "agents"
            if scope == "family"
            else self.settings.users_dir / member_id / "agents"
        )
        save_agent(folder, current)

        return f"агент {agent_id} обновлён"

    def tool_subagent(self, member_id: str, args: dict) -> str:
        if not self.allow_subagent or not self.subagent_cb:
            raise ToolError("Субагенты здесь недоступны")
        agent_id = str(args.get("agent") or args.get("id") or "")
        prompt = str(args.get("prompt") or args.get("text") or "")
        if not args.get("tasks") and (not agent_id or not prompt):
            raise ToolError("Нужны agent и prompt")
        tasks = args.get("tasks") or [{**args, "agent": agent_id, "prompt": prompt}]
        if args.get("background") is True:
            if len(self.background) >= self.settings.max_parallel:
                raise ToolError("Достигнут лимит фоновых поручений")
            self.background.append(self.executor.submit(self.subagent_cb, member_id, tasks))
            return "Поручение запущено. Продолжай независимую работу. Отчёт поступит до итогового ответа."
        return self.subagent_cb(member_id, tasks)
