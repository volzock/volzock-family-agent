"""List operations used by both the HTTP facade and MCP."""

from uuid import uuid4


class Conflict(ValueError):
    pass


def label(value):
    if not isinstance(value, str) or not value.strip() or len(value) > 2000:
        raise ValueError("Введите текст длиной до 2000 символов")
    return value.strip()


class Lists:
    def __init__(self, conn, user, family):
        self.db = conn
        self.user = user
        self.family = family

    def list_lists(self):
        return self.db.execute(
            """SELECT * FROM lists WHERE family_id=%s AND
            (scope='family' OR owner_id=%s) ORDER BY created_at,id""",
            (self.family, self.user),
        ).fetchall()

    def get_list(self, list_id: str):
        row = self.db.execute(
            """SELECT * FROM lists WHERE id=%s AND family_id=%s
            AND (scope='family' OR owner_id=%s) FOR UPDATE""",
            (list_id, self.family, self.user),
        ).fetchone()
        if not row:
            raise KeyError("Список не найден")
        row["items"] = self.db.execute(
            "SELECT * FROM items WHERE list_id=%s ORDER BY position,id", (list_id,)
        ).fetchall()
        return row

    def create_list(self, title: str, scope: str = "personal"):
        if scope not in ("personal", "family"):
            raise ValueError("Неизвестный тип списка")
        id = uuid4().hex
        self.db.execute(
            "INSERT INTO lists(id, family_id, owner_id, scope, title) VALUES(%s,%s,%s,%s,%s)",
            (id, self.family, self.user, scope, label(title)),
        )
        return self.get_list(id)

    def _change(self, list_id, version, owner=False):
        row = self.get_list(list_id)
        if owner and row["owner_id"] != self.user:
            raise PermissionError("Только создатель может изменить список")
        if row["version"] != version:
            raise Conflict("Список уже изменён. Обновите его и повторите действие.")
        self.db.execute("UPDATE lists SET version=version+1 WHERE id=%s", (list_id,))
        return row["items"]

    def delete_list(self, list_id: str, version: int):
        self._change(list_id, version, True)
        self.db.execute("DELETE FROM lists WHERE id=%s", (list_id,))
        return {"ok": True}

    def rename_list(self, list_id: str, version: int, title: str):
        self._change(list_id, version, True)
        self.db.execute("UPDATE lists SET title=%s WHERE id=%s", (label(title), list_id))
        return self.get_list(list_id)

    def add_item(self, list_id: str, version: int, text: str):
        items = self._change(list_id, version)
        position = items[-1]["position"] + 1 if items else 0
        self.db.execute(
            "INSERT INTO items(id,list_id,text,position) VALUES(%s,%s,%s,%s)",
            (uuid4().hex, list_id, label(text), position),
        )
        return self.get_list(list_id)

    def _item(self, list_id, version, item_id):
        items = self._change(list_id, version)
        for i, item in enumerate(items):
            if item["id"] == item_id:
                return items, i
        raise KeyError("Пункт не найден")

    def move_item(self, list_id: str, version: int, item_id: str, position: int):
        items, i = self._item(list_id, version, item_id)
        if not 0 <= position < len(items):
            raise ValueError("Неверная позиция")
        items.insert(position, items.pop(i))
        with self.db.cursor() as cur:
            cur.executemany(
                "UPDATE items SET position=%s WHERE id=%s", [(j, r["id"]) for j, r in enumerate(items)]
            )
        return self.get_list(list_id)

    def update_item(self, list_id: str, version: int, item_id: str, text: str):
        self._item(list_id, version, item_id)
        self.db.execute("UPDATE items SET text=%s WHERE id=%s", (label(text), item_id))
        return self.get_list(list_id)

    def set_item_done(self, list_id: str, version: int, item_id: str, done: bool):
        self._item(list_id, version, item_id)
        self.db.execute("UPDATE items SET done=%s WHERE id=%s", (done, item_id))
        return self.get_list(list_id)

    def remove_item(self, list_id: str, version: int, item_id: str):
        self._item(list_id, version, item_id)
        self.db.execute("DELETE FROM items WHERE id=%s", (item_id,))
        return self.get_list(list_id)

    def list_shopping(self):
        row = self.db.execute(
            "SELECT list_id FROM imports WHERE source='family/shopping.md'"
        ).fetchone()
        if not row:
            raise KeyError("Создайте список покупок через create_list")
        return self.get_list(row["list_id"])

    def add_shopping_item(self, text: str, version: int):
        return self.add_item(self.list_shopping()["id"], version, text)

    def check_shopping_item(self, text: str, version: int):
        row = self.list_shopping()
        matches = [i for i in row["items"] if i["text"].casefold() == text.casefold()]
        if len(matches) != 1:
            raise ValueError("Уточните пункт и используйте set_item_done")
        return self.set_item_done(row["id"], version, matches[0]["id"], True)
