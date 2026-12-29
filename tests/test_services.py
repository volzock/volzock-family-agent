import os
from uuid import uuid4

import pytest

pytestmark = pytest.mark.skipif(
    not os.getenv("FAMILY_TEST_PG"), reason="requires disposable PostgreSQL"
)


@pytest.fixture()
def database(home, monkeypatch, request):
    from psycopg import connect, sql
    from psycopg.rows import dict_row

    from family_agent.services.migrate import SERVICES, bootstrap

    admin = os.environ["FAMILY_TEST_PG"]
    dbname = "test_" + uuid4().hex
    with connect(admin, autocommit=True) as db:
        db.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(dbname)))
    url = admin.rsplit("/", 1)[0] + "/" + dbname
    from family_agent.chat.session import SessionStore

    monkeypatch.delenv("DATABASE_URL", raising=False)
    old = SessionStore(home)
    old.add("papa", "user", "Проверка импорта")
    old.conn.close()
    monkeypatch.setenv("SERVICE", "test")
    monkeypatch.setenv("DATABASE_URL", url)
    for name in SERVICES:
        monkeypatch.setenv(name.upper() + "_PASSWORD", uuid4().hex)
    try:
        (home.memory_dir / "family/shopping.md").write_text(
            "# Список\n- [x] Чай\n- [ ] Чай\n"
        )
        legacy = getattr(request, "param", True)
        bootstrap(home, url, legacy)
        bootstrap(home, url, not legacy)
        with connect(url, row_factory=dict_row) as db:
            yield db
    finally:
        from family_agent.services.storage import pool

        if pool.cache_info().currsize:
            pool().close()
            pool.cache_clear()
        with connect(admin, autocommit=True) as db:
            db.execute(
                sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(dbname))
            )


@pytest.mark.parametrize("database", [False], indirect=True)
def test_clean_start_ignores_legacy_even_after_restart(database, home):
    from family_agent.config.settings import load_settings

    assert not database.execute("SELECT 1 FROM agent.messages").fetchone()
    assert not database.execute("SELECT 1 FROM lists.items").fetchone()
    assert database.execute("SELECT count(*) AS n FROM lists.lists").fetchone()["n"] == 1
    row = database.execute("SELECT result FROM agent.inbox WHERE id='workspace-root'").fetchone()
    assert row
    workspace = home.root / "workspaces" / row["result"]
    fresh = load_settings(home.root, workspace=workspace)
    assert fresh.memory_dir == workspace / "memory"
    assert fresh.files_dir == workspace / "files"
    assert not fresh.state_path.exists()
    assert home.state_path.exists()


def test_lists(database):
    from family_agent.services.lists import Conflict, Lists

    db = database
    assert db.execute("SELECT count(*) AS n FROM agent.messages").fetchone()["n"] == 1
    db.execute("SET search_path TO lists")
    a, b, c = Lists(db, "a", "one"), Lists(db, "b", "one"), Lists(db, "x", "two")
    assert [i["done"] for i in Lists(db, "papa", "home").list_shopping()["items"]] == [
        True,
        False,
    ]
    private = a.create_list("Личное")
    shared = a.create_list("Семья", "family")
    assert len(b.list_lists()) == 1 and not c.list_lists()
    with pytest.raises(KeyError):
        b.get_list(private["id"])
    with pytest.raises(KeyError):
        c.get_list(shared["id"])
    with pytest.raises(PermissionError):
        b.delete_list(shared["id"], 1)
    item = b.add_item(shared["id"], 1, "Чай")["items"][0]
    with pytest.raises(Conflict):
        a.add_item(shared["id"], 1, "Хлеб")
    assert a.set_item_done(shared["id"], 2, item["id"], True)["items"][0]["done"]
    with pytest.raises(KeyError), db.transaction():
        a.remove_item(private["id"], 1, item["id"])


def test_planner(database):
    from family_agent.services.planner import Planner

    database.execute("SET search_path TO planner")
    a, b = Planner(database, "a", "home"), Planner(database, "b", "home")
    t = a.add_task("Пример", scope="personal", subtasks=[{"text": "Шаг", "done": True}])
    assert not b.list_tasks()
    assert a.update_task(t["id"], {"title": "Обновлено"})["subtasks"]
    assert a.update_task(t["id"], {"subtasks": []})["subtasks"] == []
    with pytest.raises(KeyError):
        b.complete_task(t["id"])
    event = a.add_event("Тест", "2026-03-01", scope="personal")
    with pytest.raises(PermissionError):
        b.list_events(owner_id="a")
    a.grant_calendar_access("b")
    assert b.list_events(owner_id="a")[0]["editable"] is False
    assert event["id"] in a.export_markdown()["personal/calendar.md"]
    assert event["id"] not in b.export_markdown()["personal/calendar.md"]
    with pytest.raises(KeyError):
        b.delete_event(event["id"])
    a.revoke_calendar_access("b")
    with pytest.raises(PermissionError):
        b.list_events(owner_id="a")


def test_stack(database, home, monkeypatch):
    import socket
    import subprocess
    import sys
    import time
    from contextlib import ExitStack

    import httpx
    from sqlalchemy.engine import make_url

    from family_agent.agents.definitions import builtins
    from family_agent.chat.identity import load_family
    from family_agent.integrations.mcp_client import McpHub, run_async
    from family_agent.services.client import system_servers, url
    from family_agent.services.migrate import SERVICES

    monkeypatch.setenv("INTERNAL_SECRET", uuid4().hex)
    monkeypatch.setenv("SESSION_SECRET", uuid4().hex)
    monkeypatch.setenv("FAMILY_AGENT_ROOT", str(home.root))
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "")
    monkeypatch.setenv("OPENAI_API_KEY", "")
    monkeypatch.setenv("SERVICE", "agent")
    if os.getenv("FAMILY_TEST_MINIO"):
        monkeypatch.setenv("S3_ENDPOINT", os.environ["FAMILY_TEST_MINIO"])
        for variable in ("S3_USER", "S3_PASSWORD"):
            monkeypatch.setenv(variable, "minioadmin")
    roles = [*SERVICES, "gateway", "telegram"]
    with ExitStack() as stack:
        if os.getenv("FAMILY_BROWSER_TEST"):
            from browser_check import start_model

            endpoint, release = start_model(stack)
            monkeypatch.setenv("OPENAI_BASE_URL", endpoint)
        sockets = []
        for role in roles:
            sock = socket.socket()
            sock.bind(("127.0.0.1", 0))
            sockets.append(sock)
            monkeypatch.setenv(
                role.upper() + "_URL", f"http://127.0.0.1:{sock.getsockname()[1]}"
            )
        for role, sock in zip(roles, sockets):
            port = sock.getsockname()[1]
            sock.close()
            env = dict(
                os.environ,
                SERVICE_HOST="127.0.0.1",
                SERVICE=role,
                SERVICE_PORT=str(port),
            )
            if role in SERVICES:
                env["DATABASE_URL"] = (
                    make_url(os.environ["DATABASE_URL"])
                    .set(username=role)
                    .render_as_string(hide_password=False)
                )
            else:
                env.pop("DATABASE_URL", None)
            if role == "agent":
                for _ in range(150):
                    try:
                        if httpx.get(url("identity") + "/health").is_success:
                            break
                    except httpx.HTTPError:
                        pass
                    time.sleep(0.1)
            proc = subprocess.Popen(
                [sys.executable, "-m", "family_agent.services"], env=env
            )
            stack.callback(proc.wait, 10)
            stack.callback(proc.terminate)
        client = stack.enter_context(httpx.Client(base_url=url("gateway"), timeout=15))
        for _ in range(150):
            try:
                if len(client.get("/api/members").json()) == 2:
                    break
            except (httpx.HTTPError, ValueError):
                pass
            time.sleep(0.2)
        assert len(client.get("/api/members").json()) == 2
        for member in load_family(home.family_yaml).members:
            assert client.post(
                "/api/login", json={"member_id": member.id, "pin": member.pin}
            ).is_success
            assert client.get("/api/agents").is_success
            assert client.get("/api/chats").is_success
            assert client.get("/api/calendar-access").is_success
            task = client.post(
                "/api/tasks", json={"title": "Test", "scope": "personal"}
            ).json()
            assert (
                client.patch(
                    "/api/tasks/" + task["id"], json={"status": "done"}
                ).json()["status"]
                == "done"
            )
            assert len(client.get("/api/tasks").json()) == 1
            assert client.post("/api/chat", json={"text": "/agents"}).is_success
            assert client.post("/api/lists", json={"title": "Мой"}).is_success
            assert len(client.get("/api/lists").json()) == 2
        if os.getenv("FAMILY_TEST_MINIO"):
            import io

            from PIL import Image

            data = io.BytesIO()
            Image.new("RGB", (300, 200), "green").save(data, "PNG")
            for _ in range(2):
                response = client.post(
                    "/api/me/avatar", files={"file": ("a.png", data.getvalue())}
                )
                assert response.is_success
                avatar = client.get("/api/avatars/mama")
                assert Image.open(io.BytesIO(avatar.content)).size == (256, 256)
            assert httpx.get(url("gateway") + "/api/avatars/mama").status_code == 401
        import io
        import zipfile

        exported = client.get("/api/planner/export")
        assert exported.is_success
        with zipfile.ZipFile(io.BytesIO(exported.content)) as archive:
            assert len(archive.namelist()) == 6
            assert b"Test" in archive.read("personal/tasks.md")
        hub = McpHub()
        tools = run_async(hub.refresh(system_servers("papa", builtins()["general"])))
        assert {t["server"] for t in tools if not t.get("unavailable")} == {
            "calendar",
            "tasks",
            "notifications",
            "lists",
        }, [t["description"] for t in tools if t.get("unavailable")]
        result = run_async(
            hub.call("mcp.system.lists.create_list", {"title": "Test MCP"})
        )
        assert "Test MCP" in result, result
        assert len(client.get("/api/lists").json()) == 2
        from concurrent.futures import ThreadPoolExecutor

        from family_agent.core.runtime import AgentRuntime
        from family_agent.integrations.llm import ScriptedChat
        from family_agent.services.storage import pool

        monkeypatch.setenv(
            "DATABASE_URL",
            make_url(os.environ["DATABASE_URL"])
            .set(username="agent")
            .render_as_string(hide_password=False),
        )
        home.hitl_timeout_sec = 10
        runtime = AgentRuntime(home, ScriptedChat([]))
        for approve in (False, True):
            runtime.model = ScriptedChat(
                [
                    'Action: mcp.system.lists.create_list\nAction Input: {"title":"Пример"}',
                    "Final Answer: Готово",
                ]
            )
            with ThreadPoolExecutor() as threads:
                result = threads.submit(runtime.reply, "mama", "Создай список")
                for _ in range(80):
                    pending = client.get("/api/hitl").json()
                    if pending or result.done():
                        break
                    time.sleep(0.1)
                assert pending and "Пример" in pending[0]["payload"]["preview"]
                assert len(client.get("/api/lists").json()) == 2
                target = "/api/hitl/" + pending[0]["id"]
                assert client.post(target, json={"approved": approve}).is_success
                assert client.post(target, json={"approved": True}).is_success
                assert result.result().text == "Готово"
                assert len(client.get("/api/lists").json()) == 2 + int(approve)
        runtime.model = ScriptedChat(["Final Answer: Пример", "Final Answer: Сводка"])
        runtime.reply("papa", "@lists пример")
        chat = runtime.sessions.ensure_chat("papa")
        turns = runtime.runs.list("papa", chat)
        assert turns[-1]["answer"] == "Пример"
        assert turns[-1]["message_id"] == turns[-2]["message_id"]
        assert client.get(f"/api/chats/{chat}/runs").json() == []
        from family_agent.services.uploads import upload

        runtime.model = ScriptedChat([])
        args = (runtime, "mama", "synthetic-key", None, "demo.txt", b"demo", None, True)
        saved = upload(*args)
        assert upload(*args) == saved
        assert saved["path"] == "/me/inbox/demo.txt"
        with pool().connection() as db:
            import psycopg

            with pytest.raises(psycopg.errors.InsufficientPrivilege), db.transaction():
                db.execute("SELECT id FROM lists.lists")
        from datetime import date

        assert client.post(
            "/api/calendar",
            json={
                "title": "Просмотр события",
                "date": date.today().isoformat(),
                "scope": "personal",
            },
        ).is_success
        assert client.post(
            "/api/calendar-requests/papa", json={"approved": True}
        ).is_success
        if os.getenv("FAMILY_BROWSER_TEST"):
            from browser_check import verify

            verify(home, url("gateway"), release)
        verify_accounts(client, load_family(home.family_yaml).members, url("gateway"))


def test_saga_and_notifications(database):
    from family_agent.services.notifications import Notifications, tick
    from family_agent.services.profiles import Profiles

    db = database
    db.execute("SET search_path TO identity")
    owner = Profiles(db, "papa", "home")
    owner.registration_result(False)
    owner.registration_result(True)
    assert not db.execute("SELECT id FROM members WHERE id='papa'").fetchone()
    assert (
        db.execute("SELECT status FROM registrations WHERE id='papa'").fetchone()[
            "status"
        ]
        == "cancelled"
    )
    db.execute("SET search_path TO notifications")
    a, b = Notifications(db, "a", "home"), Notifications(db, "b", "home")
    reminder = a.set_reminder("Проверка", "2020-01-01T10:00:00+03:00")
    with pytest.raises(KeyError):
        b.cancel_reminder(reminder["id"])
    tick(db)
    tick(db)
    assert len(a.list_notifications()) == 1 and not b.list_notifications()
    notice = a.list_notifications()[0]
    with pytest.raises(KeyError):
        b.mark_notification_read(notice["id"])
    a.mark_notification_read(notice["id"])
    assert not a.list_notifications()
    assert db.execute("SELECT count(*) AS n FROM outbox").fetchone()["n"] == 1
    from family_agent.services.outbox import retry

    event_id = db.execute("UPDATE outbox SET attempts=10 RETURNING id").fetchone()["id"]
    assert retry(db, event_id)
    assert not retry(db, event_id)


def verify_accounts(client, members, base):
    import time

    import httpx

    root = "/api/admin/users"
    assert client.get(root).status_code == 403
    assert (
        client.post(
            root,
            json={"name": "Test", "role": "parent", "morning_digest_enabled": False},
        ).status_code
        == 403
    )
    owner = next(m for m in members if m.role == "parent")
    assert client.post(
        "/api/login", json={"member_id": owner.id, "pin": owner.pin}
    ).is_success
    users = client.get(root).json()
    assert [u["id"] for u in users if u["is_admin"]] == [owner.id]
    assert all("pin" not in u and "salt" not in u for u in users)
    rev = client.get("/api/me").json()["revision"]
    assert client.delete(f"{root}/{owner.id}?revision={rev}").status_code == 403
    assert (
        client.patch(
            f"{root}/{owner.id}/access", json={"revision": rev, "active": False}
        ).status_code
        == 403
    )
    data = {
        "name": "Тест",
        "role": "parent",
        "morning_digest_enabled": True,
        "telegram_user_id": 123456789012,
        "pin": owner.pin,
    }
    assert client.post(root, json=dict(data, pin="bad")).status_code == 422
    created = client.post(root, json=data)
    assert created.status_code == 201
    uid = created.json()["id"]
    path = f"{root}/{uid}"
    for _ in range(60):
        account = next(x for x in client.get(root).json() if x["id"] == uid)
        if account["active"]:
            break
        time.sleep(0.15)
    assert account["active"] and not account["is_admin"]
    assert client.post(root, json=data).status_code == 409
    with httpx.Client(base_url=base) as other:
        credentials = {"member_id": uid, "pin": owner.pin}
        assert other.post("/api/login", json=credentials).is_success
        assert other.get(root).status_code == 403
        pref = {
            "revision": account["revision"],
            "name": "Новое имя",
            "morning_digest_enabled": False,
        }
        assert other.patch("/api/me", json=dict(pref, is_admin=True)).status_code == 422
        assert other.patch("/api/me", json=dict(pref, pin=owner.pin)).status_code == 403
        saved = other.patch(
            "/api/me", json=dict(pref, pin=owner.pin, current_pin=owner.pin)
        ).json()
        assert other.get("/api/me").json()["name"] == pref["name"]
        assert (
            client.patch(
                path, json=dict(data, revision=account["revision"])
            ).status_code
            == 409
        )
        disabled = client.patch(
            path + "/access", json={"active": False, "revision": saved["revision"]}
        ).json()
        assert uid not in [x["id"] for x in client.get("/api/members").json()]
        assert other.post("/api/login", json=credentials).status_code == 403
        enabled = client.patch(
            path + "/access", json={"active": True, "revision": disabled["revision"]}
        ).json()
        assert other.get("/api/tasks").status_code == 401
        assert other.post("/api/login", json=credentials).is_success
        assert client.delete(path, params={"revision": enabled["revision"]}).is_success
        assert other.get("/api/chats").status_code == 401
        assert other.post("/api/login", json=credentials).status_code == 403


def test_admin_bootstrap_and_deletion(database, home):
    from family_agent.chat.identity import load_family
    from family_agent.services.accounts import AccountEdit
    from family_agent.services.migrate import seed
    from family_agent.services.profiles import Profiles

    family = load_family(home.family_yaml)
    db = database
    db.execute("SET search_path TO identity")
    first, second = [Profiles(db, m.id, "home") for m in family.members]
    first.registration_result(True)
    second.registration_result(True)
    with pytest.raises(PermissionError):
        second.list_accounts()
    second_profile = second.get_session(0)
    form = AccountEdit(
        **{k: v for k, v in second_profile.items() if k in AccountEdit.model_fields}
    )
    form.is_admin = True
    first.edit_account(second.user, form)
    with pytest.raises(PermissionError):
        second.get_session(0)
    second.delete_account(first.user, first.get_session(0)["revision"])
    seed(db, family)
    assert [u["id"] for u in second.list_accounts()] == [second.user]
