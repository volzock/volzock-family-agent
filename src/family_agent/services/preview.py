"""Resolve a human-readable target without giving the model any new data."""

import json

from .client import rpc

LABELS = {
    "add_item": "Добавить пункт",
    "remove_item": "Удалить пункт",
    "move_item": "Переместить пункт",
    "update_item": "Изменить пункт",
    "set_item_done": "Изменить отметку",
    "create_list": "Создать список",
    "rename_list": "Переименовать список",
    "delete_list": "Удалить список",
    "add_task": "Создать задачу",
    "complete_task": "Завершить задачу",
    "update_task": "Изменить задачу",
    "add_epic": "Создать эпик",
    "update_epic": "Изменить эпик",
    "add_event": "Создать событие",
    "update_event": "Изменить событие",
    "delete_event": "Удалить событие",
    "set_reminder": "Создать напоминание",
    "cancel_reminder": "Отменить напоминание",
    "grant_calendar_access": "Открыть доступ к календарю",
    "revoke_calendar_access": "Отозвать доступ к календарю",
    "request_calendar_access": "Запросить просмотр календаря",
    "deny_calendar_access": "Отклонить запрос",
    "mark_notification_read": "Отметить уведомление прочитанным",
    "add_shopping_item": "Добавить покупку",
    "check_shopping_item": "Отметить покупку",
}


def describe(user, tool, args):
    _, _, group, action = tool.split(".", 3)
    current = {}
    target = {}
    if group == "lists" and (
        "list_id" in args or action in ("add_shopping_item", "check_shopping_item")
    ):
        target = (
            rpc("lists", "get_list", user, list_id=args["list_id"])
            if "list_id" in args
            else rpc("lists", "list_shopping", user)
        )
        current = target
        if "item_id" in args:
            current = next((x for x in target["items"] if x["id"] == args["item_id"]), None)
            if not current:
                raise ValueError("Пункт недоступен")
    if group in ("tasks", "calendar"):
        for field, read in (
            ("task_id", "list_tasks"),
            ("event_id", "list_events"),
            ("epic_id", "list_epics"),
        ):
            if field in args:
                target = next((r for r in rpc("planner", read, user) if r["id"] == args[field]), None)
                if not target:
                    raise ValueError("Запись недоступна")
                current = target
                break
    if target and action in LABELS:
        if args.setdefault("version", target["version"]) != target["version"]:
            raise ValueError("Данные изменились. Повторите запрос.")
    heading = LABELS.get(action, "Вызов " + tool)
    scope = (
        target.get("scope")
        or args.get("scope")
        or ("personal" if group in ("lists", "notifications") else "family")
    )
    lines = [heading]
    if target or action.startswith(("add_", "create_")):
        lines.append("Для всей семьи" if scope == "family" else "Личное")
    if target:
        lines.append(target["title"])
    if action == "delete_list":
        lines.append("Пунктов для удаления — " + str(len(target["items"])))
    if current.get("text"):
        lines.append(current["text"])
    fields = args.get("fields", args)
    if not isinstance(fields, dict):
        raise ValueError("Неверные параметры")
    for field, value in fields.items():
        if field in ("version", "scope", "list_id", "item_id", "task_id", "event_id", "epic_id"):
            continue
        name = {
            "time": "Время",
            "date": "Дата",
            "title": "Название",
            "text": "Текст",
            "done": "Выполнено",
            "status": "Статус",
            "fire_at": "Когда",
            "viewer_id": "Кому",
            "owner_id": "Чей календарь",
            "position": "Позиция",
        }.get(field, field)
        before = str(current[field]) + " → " if field in current else ""
        lines.append(f"{name} · {before}{json.dumps(value, ensure_ascii=False)}")
    if action == "complete_task" and current:
        lines.append("Статус · " + current["status"] + " → done")
    return "\n".join(lines)
