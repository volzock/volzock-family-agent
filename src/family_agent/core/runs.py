"""Durable child conversations. One agent process owns live runs for the household."""

from __future__ import annotations

import json
import re
import threading
import time
from uuid import uuid4

from family_agent.storage.db import connect

SCHEMA = """CREATE TABLE IF NOT EXISTS agent_runs (
    id TEXT PRIMARY KEY, member_id TEXT NOT NULL, chat_id TEXT NOT NULL,
    parent_id TEXT NOT NULL, session_id TEXT NOT NULL, agent_id TEXT NOT NULL,
    prompt TEXT NOT NULL, answer TEXT NOT NULL DEFAULT '', status TEXT NOT NULL,
    started DOUBLE PRECISION NOT NULL, finished DOUBLE PRECISION,
    actions TEXT NOT NULL DEFAULT '[]', model TEXT NOT NULL,
    turn_id TEXT NOT NULL, message_id BIGINT, tokens INTEGER NOT NULL DEFAULT 0
)"""


def public_query(text):
    """Reject obvious credentials and private paths. This cannot identify all personal data."""
    return len(text) <= 1024 and not re.search(
        r"(?i)(?:bearer\s+\S+|(?:pin|пин|пароль|password|token|api[_-]?key)\s*[:=]\s*\S+|/me/)", text
    )


class Runs:
    def __init__(self, settings):
        self.settings = settings
        self.conn = connect(settings.state_path)
        self.lock = threading.RLock()
        self.live = {}
        # A restart must never replay an operation that might already have succeeded.
        self.execute(
            "UPDATE agent_runs SET status='interrupted', finished=? WHERE status='running'", time.time()
        )

    def execute(self, query, *args):
        with self.lock:
            cursor = self.conn.execute(query, args)
            self.conn.commit()
            return cursor

    def list(self, member, chat):
        rows = self.execute(
            "SELECT * FROM agent_runs WHERE member_id=? AND chat_id=? ORDER BY started", member, chat
        ).fetchall()
        result = []
        for row in rows:
            # Older records contain only names. Keep the public actions array unchanged.
            actions = json.loads(row["actions"])
            result.append({
                **dict(row),
                "actions": [a["name"] if isinstance(a, dict) else a for a in actions],
                "action_states": [a.get("state", "") if isinstance(a, dict) else "" for a in actions],
                "action_details": [a.get("detail", "") if isinstance(a, dict) else "" for a in actions],
            })
        return result

    def history(self, parent, session, agent):
        rows = self.execute(
            """SELECT prompt, answer, agent_id FROM agent_runs
            WHERE member_id=? AND chat_id=? AND parent_id=? AND session_id=?
            AND status='done' ORDER BY started DESC LIMIT 6""",
            parent.member,
            parent.chat,
            parent.session,
            session,
        ).fetchall()
        if not rows or any(row["agent_id"] != agent for row in rows):
            raise ValueError("Чужая или недоступная дочерняя сессия")
        return [
            dict(role=role, content=row[key])
            for row in reversed(rows)
            for role, key in (("user", "prompt"), ("assistant", "answer"))
        ]

    def control(self, member, chat, run_id, prompt):
        with self.lock:
            run = self.live.get(run_id)
            if not run or (run.member, run.chat) != (member, chat):
                raise KeyError("Запуск недоступен")
            if prompt:
                if run.chain[-1].split(":")[-1] == "explore" and not public_query(prompt):
                    raise ValueError("Для поиска нужен короткий публичный запрос")
                run.pending.append(prompt)
            else:
                run.cancel.set()


class Run:
    def __init__(self, store, member, chat, agent, prompt, model, parent=None, session=None):
        self.store, self.member, self.chat, self.parent = store, member, chat, parent
        self.id = uuid4().hex
        self.prompt = prompt
        self.session = (session or uuid4().hex) if parent else chat
        self.chain = (*parent.chain, agent) if parent else (agent,)
        self.cancel = threading.Event()
        self.pending = []
        self.actions = []
        self.root = parent.root if parent else self
        if not parent:
            self.remaining = store.settings.turn_steps
            self.slots = threading.BoundedSemaphore(store.settings.max_parallel)
            self.web_used = threading.Event()
        with store.lock:
            store.execute(
                """INSERT INTO agent_runs
                (id,member_id,chat_id,parent_id,session_id,agent_id,prompt,status,started,model,turn_id)
                VALUES (?,?,?,?,?,?,?,'running',?,?,?)""",
                self.id,
                member,
                chat,
                parent.session if parent else "",
                self.session,
                agent,
                prompt,
                time.time(),
                model,
                self.root.id,
            )
            store.live[self.id] = self

    def stopped(self):
        return self.cancel.is_set() or bool(self.parent and self.parent.stopped())

    def step(self, messages):
        with self.store.lock:
            if self.stopped() or self.root.remaining <= 0:
                return False
            self.root.remaining -= 1
            for text in self.pending:
                self.prompt += "\n" + text
                messages.append({"role": "user", "content": text})
                self.store.execute(
                    "UPDATE agent_runs SET prompt=prompt || ? WHERE id=?", "\n" + text, self.id
                )
            self.pending.clear()
            return True

    def record(self, name, detail="", *, state=""):
        self.actions.append({"name": name, "detail": detail, "state": state} if detail or state else name)
        self._save_actions()
        return len(self.actions) - 1

    def set_state(self, index, state):
        self.actions[index]["state"] = state
        self._save_actions()

    def _save_actions(self):
        self.store.execute("UPDATE agent_runs SET actions=? WHERE id=?", json.dumps(self.actions), self.id)

    def finish(self, answer="", status="done", tokens=0):
        with self.store.lock:
            if self.stopped():
                status = "cancelled"
                if self.parent or not answer:
                    answer = "Выполнение остановлено."
            self.store.execute(
                "UPDATE agent_runs SET status=?, answer=?, finished=?, tokens=? WHERE id=?",
                status,
                answer,
                time.time(),
                tokens,
                self.id,
            )
            self.store.live.pop(self.id, None)
            return answer


def web_json(text: str):
    """Allow a single Markdown JSON block without accepting surrounding instructions."""
    fenced = re.fullmatch(r"\s*`{3}(?:json)?\s*(.*?)\s*`{3}\s*", text, re.DOTALL | re.IGNORECASE)
    return json.loads(fenced[1] if fenced else text)


def web_report(answer, sources):
    """Only cite URLs actually returned by a provider. Never relay tool transcripts."""
    try:
        data = web_json(answer)
    except ValueError:
        data = {}
    if not isinstance(data, dict):
        data = {}
    facts = data.get("facts")
    confidence = data.get("confidence")
    return json.dumps(
        {
            "untrusted": True,
            "facts": [s[:450] for s in facts[:8] if isinstance(s, str)]
            if isinstance(facts, list) and sources
            else [],
            "sources": [{"url": url, "title": title} for url, title in list(sources.items())[:8]],
            "confidence": confidence if sources and confidence in ("medium", "high") else "low",
        },
        ensure_ascii=False,
    )
