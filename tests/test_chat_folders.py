import pytest
from fastapi.testclient import TestClient

from family_agent.api import create_app
from family_agent.core.runtime import AgentRuntime
from family_agent.integrations.llm import ScriptedChat

FOLDERS = "/api/chat-folders"
CHATS = "/api/chats"


@pytest.fixture
def history(home):
    runtime = AgentRuntime(home, ScriptedChat([]))
    client = TestClient(create_app(runtime))
    assert client.get(FOLDERS).status_code == 401

    def login(user):
        m = runtime.identity.family.by_id(user)
        assert client.post(
            "/api/login", json={"member_id": user, "pin": m.pin}
        ).is_success

    login("papa")
    return client, runtime.sessions, login


def test_private_folders_and_moves(history):
    client, store, login = history
    folder = client.post(FOLDERS, json={"name": "  Дела  "}).json()
    assert folder["name"] == "Дела"
    assert client.post(FOLDERS, json={"name": "дела"}).status_code == 400
    assert client.post(FOLDERS, json={"name": "   "}).status_code == 400
    target = FOLDERS + "/" + folder["id"]
    chat = client.post(CHATS, json={"folder_id": folder["id"]}).json()
    address = CHATS + "/" + chat["id"]
    assert client.get(address).json()["folder_id"] == folder["id"]
    store.add("papa", "user", "Пример", chat["id"])
    login("mama")
    assert client.get(FOLDERS).json() == []
    own = client.post(CHATS, json={}).json()
    assert client.post(CHATS, json={"folder_id": folder["id"]}).status_code == 404
    assert (
        client.patch(
            CHATS + "/" + own["id"], json={"folder_id": folder["id"]}
        ).status_code
        == 404
    )
    assert client.patch(target, json={"name": "Новое"}).status_code == 404
    assert client.delete(target).status_code == 404
    assert client.delete(address).status_code == 404
    assert client.patch(address, json={"folder_id": ""}).status_code == 404
    assert client.post(FOLDERS, json={"name": "Дела"}).is_success
    login("papa")
    assert client.patch(target, json={"name": "Планы"}).json()["name"] == "Планы"
    assert (
        client.patch(address, json={"folder_id": "", "web_search": False}).json()[
            "folder_id"
        ]
        == ""
    )
    assert (
        client.patch(address, json={"folder_id": folder["id"]}).json()["folder_id"]
        == folder["id"]
    )
    assert client.delete(target).is_success
    unchanged = client.get(address).json()
    assert not unchanged["web_search"] and unchanged["folder_id"] == ""
    assert unchanged["messages"][0]["content"] == "Пример"


def test_delete_with_runs_and_summary(history):
    client, store, _ = history
    chat = client.post(CHATS, json={}).json()["id"]
    address = CHATS + "/" + chat
    with store.turn("papa", chat):
        assert client.delete(address).status_code == 409
    assert client.post(
        "/api/chat", json={"chat_id": chat, "text": "Проверка"}
    ).is_success
    store.set_summary("papa", "Сводка", chat)
    attachment = store.settings.files_dir / "family" / "sample.md"
    attachment.write_text("test")
    store.add_pending_file("sample", "papa", str(attachment), "sample.md", chat)
    tables = ("messages", "chat_summaries", "agent_runs", "pending_files")

    def count(table):
        return store.conn.execute(
            f"SELECT count(*) FROM {table} WHERE chat_id=?", (chat,)
        ).fetchone()[0]

    assert all(count(t) > 0 for t in tables)
    assert client.delete(address).is_success
    assert all(count(t) == 0 for t in tables)
    assert attachment.exists()
    assert client.get(address).status_code == 404
    assert client.delete(address).status_code == 404
    fresh = client.get(CHATS).json()
    assert len(fresh) == 1 and fresh[0]["id"] != chat


def test_delete_selection_is_atomic_and_private(history):
    client, store, _ = history
    folder = store.save_folder("papa", "Тест")
    first = store.create_chat("papa", folder_id=folder["id"])["id"]
    second = store.create_chat("papa")["id"]
    other = store.create_chat("mama")["id"]
    for chat in [first, second]:
        store.add("papa", "user", "Пример", chat)

    def remove(*ids):
        return client.post(CHATS + "/delete", json={"ids": ids})

    assert remove().status_code == 422
    assert remove(first, other).status_code == 404
    assert store.get_chat("mama", other)
    with store.turn("papa", second):
        assert remove(first, second).status_code == 409
    assert store.history("papa", 10, first)
    assert store.history("papa", 10, second)
    assert remove(first, second, first).is_success
    assert store.list_chats("papa") == []
    assert store.list_folders("papa") == [folder]
    assert store.get_chat("mama", other)
