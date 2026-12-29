import json

import pytest
from fastapi.testclient import TestClient

from family_agent.api import create_app
from family_agent.core.runtime import AgentRuntime
from family_agent.integrations.llm import ScriptedChat

ROOT = "/api/config-files"
SOURCE = ROOT + "/source"


@pytest.fixture
def editor(home):
    runtime = AgentRuntime(home, ScriptedChat([]))
    client = TestClient(create_app(runtime))
    assert client.get(ROOT).status_code == 401

    def login(user):
        m = runtime.identity.family.by_id(user)
        assert client.post("/api/login", json={"member_id": user, "pin": m.pin}).is_success

    login("papa")
    return client, runtime, login


def test_private_mcp_source(home, editor):
    client, rt, login = editor
    key = "me/extensions/mcp/demo.json"
    server = {"id": "demo", "url": "https://1.1.1.1/a", "token": "synthetic"}
    assert client.post("/api/extensions/mcp", json=server).is_success
    result = client.get(SOURCE, params={"key": key})
    assert server["token"] not in result.text
    data = result.json()
    assert data["protected"]

    def save(obj, **extra):
        return client.patch(SOURCE, params={"key": key}, json={**data, "source": json.dumps(obj), **extra})

    form = json.loads(data["source"])
    assert save(form).is_success
    assert rt.capabilities.mcp_servers_for("papa")["papa:demo"]["headers"]
    assert save(form).status_code == 409
    data = client.get(SOURCE, params={"key": key}).json()
    assert save({**form, "url": "https://1.1.1.1/b"}).status_code == 422
    assert save({**form, "url": "https://127.0.0.1/"}, token="").status_code == 422
    assert save({**form, "command": ["test"]}).status_code == 422
    assert save({**form, "url": "https://1.1.1.1/b"}, token="").is_success
    spec = rt.capabilities.mcp_servers_for("papa")["papa:demo"]
    assert not spec["headers"] and spec["url"].endswith("/b")
    login("mama")
    assert client.get(SOURCE, params={"key": key}).status_code == 404
    assert save(form).status_code == 404


def test_hot_reload_and_conflict(home, editor):
    client, rt, login = editor
    key = "preset/agents/general.md"
    initial = client.get(ROOT).json()
    assert "files" not in client.get(ROOT, params={"revision": initial["revision"]}).json()
    original = client.get(SOURCE, params={"key": key}).json()

    def patch(key, body):
        return client.patch(SOURCE, params={"key": key}, json=body)

    assert patch(key, {**original, "source": "---\nmode: [\n---\nx"}).status_code == 422
    assert patch(key, {**original, "source": original["source"] + "\nТест"}).is_success
    assert rt.capabilities.resolve_agent("papa", "general").system.endswith("Тест")
    assert not rt.capabilities.resolve_agent("mama", "general").system.endswith("Тест")
    key = "me/agents/general.md"
    opened = client.get(SOURCE, params={"key": key}).json()
    path = home.users_dir / "papa" / "agents" / "general.md"
    path.write_text("---\nsteps: 3\n---\nНовая версия")
    assert rt.capabilities.resolve_agent("papa", "general").steps == 3
    assert patch(key, opened).status_code == 409
    path.write_text("---\nsteps:")
    assert rt.capabilities.resolve_agent("papa", "general").steps == 3
    assert any(f["invalid"] and f["id"] == key for f in client.get(ROOT).json()["files"])
    path.write_text("---\nsteps: 5\n---\nНовая версия")
    assert rt.capabilities.resolve_agent("papa", "general").steps == 5
    assert client.get(ROOT).json()["revision"] != initial["revision"]
    path.unlink()
    assert rt.capabilities.resolve_agent("papa", "general").steps == 8


def test_config_projection_and_skills(home, editor):
    client, rt, login = editor
    path = home.users_dir / "papa" / "opencode.json"
    path.parent.mkdir(exist_ok=True, parents=True)
    protected = {"mcp": {"servers": {"local": {"command": ["synthetic"]}}}, "skills": ["./skills"]}
    path.write_text(json.dumps(protected))
    key = "me/opencode.json"
    data = client.get(SOURCE, params={"key": key}).json()
    assert "synthetic" not in data["source"]
    for forbidden in (protected, {"agents": {"demo": {"system": "{env:EXAMPLE}"}}}):
        assert (
            client.patch(
                SOURCE, params={"key": key}, json={**data, "source": json.dumps(forbidden)}
            ).status_code
            == 422
        )
    assert client.patch(
        SOURCE, params={"key": key}, json={**data, "source": '{"default_agent":"lists"}'}
    ).is_success
    assert rt.capabilities.default_agent_id("papa") == "lists"
    assert protected.items() <= json.loads(path.read_text()).items()
    path.write_text("{")
    assert rt.capabilities.default_agent_id("papa") == "lists"
    key = "preset/extensions/skills/travel/SKILL.md"
    original = client.get(SOURCE, params={"key": key}).json()
    assert client.patch(SOURCE, params={"key": key}, json={**original, "source": "bad"}).status_code == 422
    raw = "---\nname: travel\ndescription: Тест\ncustom: yes\n---\nНовый навык"
    assert client.patch(SOURCE, params={"key": key}, json={**original, "source": raw}).is_success
    assert rt.capabilities.skills_for("papa")["travel"].body == "Новый навык"
    assert rt.capabilities.skills_for("mama")["travel"].body != "Новый навык"
    path = home.users_dir / "papa" / "extensions/skills/travel/SKILL.md"
    assert path.read_text() == raw
    path.write_text(raw + " 2")
    assert rt.capabilities.skills_for("papa")["travel"].body.endswith("2")


def test_no_arbitrary_paths(home, editor):
    client, _, _ = editor
    agents = home.users_dir / "papa" / "agents"
    agents.mkdir(parents=True, exist_ok=True)
    (agents / "link.md").symlink_to(home.family_yaml)
    for key in [
        "me/agents/link.md",
        "me/../family.yaml",
        "me/.env",
        "family/opencode.json",
        "me/agents/../../mama/test.md",
    ]:
        assert client.get(SOURCE, params={"key": key}).status_code == 404
        assert client.patch(SOURCE, params={"key": key}, json={}).status_code == 404


def test_shared_reload_without_source_access(home, editor):
    from family_agent.agents.shares import ShareStore

    client, rt, login = editor
    other = ShareStore(home.shares_yaml)
    login("mama")
    path = home.users_dir / "papa" / "skills/secret-skill/SKILL.md"
    other.publish("papa", "skill", "secret-skill", "family")
    assert "secret-skill" in client.get("/api/agents").json()["skills"]
    index = client.get(ROOT).json()
    assert not any("secret-skill" in f["id"] for f in index["files"])
    path.write_text(path.read_text() + "\nДополнение")
    assert client.get(ROOT).json()["revision"] != index["revision"]
    assert rt.capabilities.skills_for("mama")["secret-skill"].body.endswith("Дополнение")
    other.unpublish("papa", "skill", "secret-skill")
    assert "secret-skill" not in client.get("/api/agents").json()["skills"]
