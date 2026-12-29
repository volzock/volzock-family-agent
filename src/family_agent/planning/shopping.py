from __future__ import annotations

from family_agent.storage.markdown_ops import parse_checklist, render_checklist
from family_agent.storage.memory import MemoryStore


class ShoppingList:
    PATH = "family/shopping.md"

    def __init__(self, memory: MemoryStore):
        self.memory = memory

    def list_items(self, member_id: str) -> list[dict]:
        return parse_checklist(self.memory.read(member_id, self.PATH))

    def add(self, member_id: str, text: str) -> list[dict]:
        items = self.list_items(member_id)
        items.append({"done": False, "text": text.strip()})
        self.memory.write(member_id, self.PATH, render_checklist("Покупки", items))
        return items

    def check(self, member_id: str, text: str) -> list[dict]:
        items = self.list_items(member_id)
        needle = text.strip().lower()
        found = False
        for item in items:
            if needle in item["text"].lower():
                item["done"] = True
                found = True
        if not found:
            raise KeyError(f"Пункт не найден: {text}")
        self.memory.write(member_id, self.PATH, render_checklist("Покупки", items))
        return items
