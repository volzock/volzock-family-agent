import os
from uuid import uuid4

import httpx
from itsdangerous import URLSafeTimedSerializer
from opentelemetry.propagate import inject

GROUPS = {"tasks": "planner", "calendar": "planner", "lists": "lists", "notifications": "notifications"}
SYSTEM_TOOLS = {
    "tasks": "list_tasks add_task update_task complete_task list_epics add_epic update_epic",
    "calendar": "list_events add_event update_event delete_event request_calendar_access grant_calendar_access deny_calendar_access revoke_calendar_access",
    "lists": "list_lists get_list create_list rename_list delete_list add_item update_item set_item_done move_item remove_item list_shopping add_shopping_item check_shopping_item",
    "notifications": "list_notifications mark_notification_read list_reminders set_reminder cancel_reminder",
}


def url(service):
    return os.getenv(service.upper() + "_URL", f"http://{service}:8000")


def signer(target):
    return URLSafeTimedSerializer(os.environ["INTERNAL_SECRET"], salt="family-internal-" + target)


def headers(service, user, key=None):
    token = signer(service).dumps([os.environ["SERVICE"], user, key or uuid4().hex])
    result = {"Authorization": "Bearer " + token}
    inject(result)
    return result


def rpc(service, action, user="", key=None, **args):
    response = httpx.post(
        f"{url(service)}/internal/{action}",
        headers=headers(service, user, key),
        json=args,
        timeout=360 if action == "reply" else 10,
        trust_env=False,
    )
    if response.status_code in (400, 403, 404, 409, 422):
        from .lists import Conflict

        raise {403: PermissionError, 404: KeyError, 409: Conflict}.get(
            response.status_code, ValueError
        )(response.json()["detail"])
    response.raise_for_status()
    return response.json()


class RemotePlanner:
    def __getattr__(self, action):
        def call(user, **args):
            if action.startswith("update_"):
                id_key = action[7:] + "_id"
                return rpc("planner", action, user, **{id_key: args.pop(id_key)}, fields=args)
            return rpc("planner", action, user, **args)

        return call

    def delete_event(self, user, event_id):
        return rpc("planner", "delete_event", user, event_id=event_id)

    def can_view(self, owner, viewer):
        return rpc("planner", "can_view", viewer, owner_id=owner)

    def request(self, owner, requester):
        return rpc("planner", "request_calendar_access", requester, owner_id=owner)

    def grant(self, owner, viewer_id):
        return rpc("planner", "grant_calendar_access", owner, viewer_id=viewer_id)

    def deny(self, owner, requester_id):
        return rpc("planner", "deny_calendar_access", owner, requester_id=requester_id)

    def revoke(self, owner, viewer_id):
        return rpc("planner", "revoke_calendar_access", owner, viewer_id=viewer_id)


def system_servers(user, agent):
    result = {}
    disabled = os.getenv("DISABLED_MCP", "").split(",")
    for group, service in GROUPS.items():
        name = "system:" + group
        if name in disabled:
            continue
        if agent.mcp:
            if name not in agent.mcp:
                continue
        elif agent.id not in {"general", "family", service}:
            continue
        result[name] = {
            "owner": "system",
            "server": group,
            "type": "remote",
            "url": url(service) + "/mcp/" + group,
            "headers": headers(service, user),
            "principal": user,
        }
    return result
