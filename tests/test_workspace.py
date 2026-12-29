import pytest
from fastapi.testclient import TestClient

from family_agent.api import create_app
from family_agent.core.runtime import AgentRuntime
from family_agent.integrations.llm import ScriptedChat

ROOT = "/api/workspace"


@pytest.fixture
def workspace(home):
    runtime = AgentRuntime(home, ScriptedChat([]))
    client = TestClient(create_app(runtime))
    assert client.get(ROOT).status_code == 401

    def login(user):
        m = runtime.identity.family.by_id(user)
        assert client.post(
            "/api/login", json={"member_id": user, "pin": m.pin}
        ).is_success

    login("papa")
    return client, runtime, login


def test_access_and_moves(workspace):
    client, runtime, login = workspace
    private = "/me/example.md"
    shared = "/family/example.md"

    def upload():
        return client.post(
            ROOT + "/upload",
            params={"folder": "/me"},
            files={"file": ("example.md", b"first")},
        )

    def read(path, rev):
        return client.get(ROOT + "/content", params={"path": path, "revision": rev})

    rev = upload().json()["revision"]
    assert upload().status_code == 409
    assert read(private, rev).content == b"first"
    login("mama")
    assert private not in [f["path"] for f in client.get(ROOT).json()]
    assert read(private, rev).status_code == 404
    assert read("/people/papa/example.md", rev).status_code == 400
    login("papa")
    move = {"action": "move", "path": private, "revision": rev, "destination": shared}
    assert client.post(ROOT, json=move).status_code == 403
    assert client.post(ROOT, json=dict(move, publish=True)).is_success
    login("mama")
    assert read(shared, rev).content == b"first"
    save = {"action": "save", "path": shared, "revision": rev, "text": "second"}
    new = client.post(ROOT, json=save).json()["revision"]
    assert client.post(ROOT, json=save).status_code == 409
    assert read(shared, new).content == b"second"
    assert client.post(
        ROOT, json={"action": "delete", "path": shared, "revision": new}
    ).is_success
    assert read(shared, new).status_code == 404
    assert not runtime.index.search("example", member_id="mama")


def test_paths_and_directories(workspace):
    client, runtime, _ = workspace
    fs = runtime.fs.root
    (fs / "family" / "link").symlink_to(fs / "people" / "mama")
    for path in [
        "/family/link/leak",
        "/me/../mama/leak",
        "/family",
        "/me",
        "/family//a",
        "/me/.",
    ]:
        assert client.post(
            ROOT, json={"action": "create", "path": path}
        ).status_code in (
            400,
            403,
        )
    assert "/family/link" not in [f["path"] for f in client.get(ROOT).json()]
    assert client.post(ROOT, json={"action": "mkdir", "path": "/me/docs"}).is_success
    assert client.post(
        ROOT, json={"action": "create", "path": "/me/docs/doc.md"}
    ).is_success
    rev = next(
        f["revision"] for f in client.get(ROOT).json() if f["path"] == "/me/docs"
    )
    folder = {"path": "/me/docs", "revision": rev}
    assert client.post(ROOT, json=dict(folder, action="delete")).status_code == 409
    assert client.post(
        ROOT, json=dict(folder, action="move", destination="/me/books")
    ).is_success
    assert (fs / "people" / "papa" / "books" / "doc.md").is_file()


def test_workspace_polling(workspace):
    client, runtime, login = workspace

    def poll(since=""):
        return client.get(ROOT, params={"since": since}).json()

    first = poll()
    version = first["revision"]
    assert poll(version) == {"revision": version}
    runtime.fs.save_upload("mama", "hidden.md", b"private", personal=True)
    assert poll(version) == {"revision": version}
    runtime.fs.save_upload("papa", "agent.md", b"first", personal=True)
    created = poll(version)
    assert any(i["path"] == "/me/inbox/agent.md" for i in created["items"])
    file = runtime.fs.root / "people" / "papa" / "inbox" / "agent.md"
    file.write_text("changed")
    edited = poll(created["revision"])
    assert edited["revision"] != created["revision"]
    login("mama")
    assert all("agent.md" not in i["path"] for i in poll(edited["revision"])["items"])
    login("papa")
    file.unlink()
    assert all("agent.md" not in i["path"] for i in poll(edited["revision"])["items"])
