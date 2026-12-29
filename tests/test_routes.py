"""Both launch modes must register the same planner endpoints exactly once."""

from family_agent.api import create_app
from family_agent.core.runtime import AgentRuntime
from family_agent.services.gateway import application


def test_planner_routes(home, monkeypatch):
    monkeypatch.setenv("SESSION_SECRET", home.session_secret)
    standalone = create_app(AgentRuntime(home))
    gateway = application()

    def planner_routes(app):
        return sorted(
            (route.path, method)
            for route in app.routes
            if route.path.startswith(("/api/calendar", "/api/tasks", "/api/epics"))
            for method in route.methods
        )

    routes = planner_routes(standalone)
    assert ("/api/calendar", "POST") in routes
    assert ("/api/tasks/{task_id}", "PATCH") in routes
    assert ("/api/epics", "GET") in routes
    assert len(routes) == len(set(routes))
    # Suggestions need the model and are forwarded to the agent by the gateway.
    routes.remove(("/api/tasks/suggest-subtasks", "POST"))
    assert planner_routes(gateway) == routes
