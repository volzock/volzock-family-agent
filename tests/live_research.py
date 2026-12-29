"""Opt-in real network check. Run explicitly with pytest tests/live_research.py -q -s."""

import json
from pathlib import Path

from family_agent.config.settings import load_settings
from family_agent.core.runtime import AgentRuntime


def test_live_research(home):
    # Only use the project model and web settings. All user data is temporary.
    config = load_settings(Path(__file__).resolve().parents[1])
    for key in (
        "openai_base_url",
        "openai_api_key",
        "openai_model",
        "web_backend",
        "web_search_backend",
        "web_extract_backend",
    ):
        setattr(home, key, getattr(config, key))
    runtime = AgentRuntime(home)
    chat = runtime.sessions.create_chat("papa")["id"]
    result = runtime.reply(
        "papa",
        "@research Чем отличаются экспозиции Московского планетария и Музея космонавтики в Москве?",
        chat_id=chat,
        on_delta=lambda _: None,
    )
    child = runtime.runs.list("papa", chat)[-1]
    print(home.openai_model, child["status"], child["actions"])
    print(result.text)
    assert child["status"] == "done"
    assert "web_extract" in child["actions"] and "research_write" in child["actions"]
    data = json.loads(child["answer"])
    assert data["facts"] and len(data["sources"]) >= 2
