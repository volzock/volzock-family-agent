from fastapi.testclient import TestClient

from family_agent.api import create_app
from family_agent.core.runtime import AgentRuntime


def test_create_task_in_column(home):
    client = TestClient(create_app(AgentRuntime(home)))
    login = client.post("/api/login", json={"member_id": "papa", "pin": "1111"})
    assert login.status_code == 200
    for status in ("todo", "doing", "done"):
        body = {"title": status}
        if status != "todo":
            body["status"] = status
        response = client.post("/api/tasks", json=body)
        assert response.status_code == 200
        assert response.json()["status"] == status
    tasks = client.get("/api/tasks").json()
    assert {t["title"]: t["status"] for t in tasks} == {
        "todo": "todo", "doing": "doing", "done": "done",
    }


def test_subtasks_round_trip_and_visibility(home):
    runtime = AgentRuntime(home)
    client = TestClient(create_app(runtime))
    client.post("/api/login", json={"member_id": "papa", "pin": "1111"})
    legacy = client.post("/api/tasks", json={"title": "Старая задача"}).json()
    assert legacy["subtasks"] == []
    steps = [{"text": "Взять билеты", "done": False}, {"text": "Выбрать дату", "done": True}]
    note = "Заметка\n- [x] пример\n## [fake] заголовок"
    task = client.post("/api/tasks", json={
        "title": "Поездка", "scope": "personal", "subtasks": steps, "note": note,
    }).json()
    path = "/api/tasks/" + task["id"]
    client.patch(path, json={"status": "doing"})
    stored = client.get("/api/tasks").json()[-1]
    assert stored["subtasks"] == steps
    assert stored["note"] == note
    assert stored["status"] == "doing"
    assert client.patch(path, json={"subtasks": [{"text": "  "}]}).status_code == 400
    client.post("/api/login", json={"member_id": "mama", "pin": "2222"})
    assert client.get("/api/tasks").json() == [legacy]
    assert client.patch(path, json={"subtasks": []}).status_code == 404
    client.post("/api/login", json={"member_id": "papa", "pin": "1111"})
    steps[0]["done"] = True
    client.patch(path, json={"subtasks": steps})
    assert runtime.tasks.list_tasks("papa")[-1]["subtasks"] == steps
    client.patch(path, json={"subtasks": []})
    assert runtime.tasks.list_tasks("papa")[-1]["subtasks"] == []


def test_suggest_subtasks_is_preview_only(home):
    from family_agent.integrations.llm import ScriptedChat

    model = ScriptedChat([
        '```json\n{"subtasks":["Взять билеты", "Выбрать дату", "выбрать дату", null, ""]}\n```',
        "invalid JSON",
    ])
    runtime = AgentRuntime(home, model=model)
    client = TestClient(create_app(runtime))
    path = "/api/tasks/suggest-subtasks"
    payload = {"title": "Поездка", "existing": ["Взять билеты"]}
    assert client.post(path, json=payload).status_code == 401
    client.post("/api/login", json={"member_id": "papa", "pin": "1111"})
    assert client.post(path, json={"title": " "}).status_code == 400
    assert client.post(path, json=payload).json() == {"suggestions": ["Выбрать дату"]}
    assert client.post(path, json=payload).status_code == 502
    assert runtime.tasks.list_tasks("papa") == []
