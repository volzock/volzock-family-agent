import httpcore
import httpx
import pytest

from family_agent.integrations.llm import ModelUnavailable, OpenAIChat, local_connection


def test_lan_retries_only_before_sending(home, monkeypatch):
    home.openai_base_url = "http://192.168.3.21:8080/v1"
    model = OpenAIChat(home)
    attempts = []

    async def offline(self, *args, **kwargs):
        attempts.append(kwargs["timeout"])
        raise httpcore.ConnectTimeout()

    monkeypatch.setattr(httpcore.AnyIOBackend, "connect_tcp", offline)
    with pytest.raises(ModelUnavailable, match="подключиться"):
        model.stream([], lambda _: None)
    assert attempts == [15, 15, 15]

    sent = []

    async def stalled(self, request):
        sent.append(request.method)
        raise httpx.ReadTimeout("test", request=request)

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", stalled)
    with pytest.raises(ModelUnavailable, match="не прислал"):
        model.stream([], lambda _: None)
    assert sent == ["POST"]
    assert local_connection("https://api.openai.com/v1") == {}
