import json
from contextlib import contextmanager
from types import SimpleNamespace

import anthropic
import httpx
import pytest
from fastapi.testclient import TestClient

from app.ai import Ai, AiFel, OgiltigtSvar
from app.main import create_app

SCHEMA = {"type": "object", "properties": {"svar": {"type": "string"}}, "required": ["svar"],
          "additionalProperties": False}


def claude(stop_reason="end_turn", text='{"svar": "ja"}', sent=None):
    usage = SimpleNamespace(input_tokens=100, output_tokens=20, cache_creation_input_tokens=None,
                            cache_read_input_tokens=0)
    message = SimpleNamespace(stop_reason=stop_reason, usage=usage, content=[
        SimpleNamespace(type="thinking", thinking=""), SimpleNamespace(type="text", text=text)])

    @contextmanager
    def stream(**request):
        if sent is not None:
            sent.update(request)
        yield SimpleNamespace(get_final_message=lambda: message)

    return SimpleNamespace(beta=SimpleNamespace(messages=SimpleNamespace(stream=stream)))


def http_ai(lager, env, answer, sent=None, status=200):
    def handle(request):
        if sent is not None:
            sent.update(url=str(request.url), auth=request.headers.get("authorization"), body=json.loads(request.content))
        return httpx.Response(status, json=answer)
    return Ai(lager, env, httpx.MockTransport(handle))


def test_claude_request_and_usage(lager):
    sent = {}
    ai = Ai(lager, {"ANTHROPIC_API_KEY": "x"}, claude_client=claude(sent=sent))
    assert ai.ask("system", "fråga", SCHEMA) == {"svar": "ja"}
    assert sent["model"] == "claude-opus-5-6"
    assert sent["output_config"]["format"] == {"type": "json_schema", "schema": SCHEMA}
    assert "thinking" not in sent and "temperature" not in sent
    assert ai.used() == 120


@pytest.mark.parametrize("reason, error", [("refusal", AiFel), ("max_tokens", OgiltigtSvar),
                                           ("schema_enforcement_failed", OgiltigtSvar)])
def test_claude_stop_reasons(lager, reason, error):
    ai = Ai(lager, {"ANTHROPIC_API_KEY": "x"}, claude_client=claude(reason))
    with pytest.raises(error):
        ai.ask("s", "p", SCHEMA)


@pytest.mark.parametrize("env, host", [("OPENAI_API_KEY", "api.openai.com"),
                                       ("GEMINI_API_KEY", "generativelanguage.googleapis.com")])
def test_openai_compatible_providers(lager, env, host):
    sent = {}
    answer = {"choices": [{"message": {"content": '{"svar": "ja"}'}, "finish_reason": "stop"}],
              "usage": {"total_tokens": 50}}
    ai = http_ai(lager, {env: "hemlig"}, answer, sent)
    assert ai.ask("s", "p", SCHEMA) == {"svar": "ja"}
    assert host in sent["url"] and sent["auth"] == "Bearer hemlig"
    assert sent["body"]["response_format"]["json_schema"]["strict"] is True
    assert ai.used() == 50


def test_ollama_sends_no_key_and_ignores_the_budget(lager):
    sent = {}
    ai = http_ai(lager, {"OLLAMA_URL": "http://dator:11434/"}, {"message": {"content": '{"svar": "ja"}'}}, sent)
    ai._count(10_000_000)
    assert ai.ask("s", "p", SCHEMA) == {"svar": "ja"}
    assert sent["url"] == "http://dator:11434/api/chat" and sent["auth"] is None
    assert sent["body"]["format"] == SCHEMA


def test_budget_stops_the_call(lager):
    ai = Ai(lager, {"ANTHROPIC_API_KEY": "x"}, claude_client=claude())
    ai.configure("claude", "", "10000")
    ai._count(10_000)
    with pytest.raises(AiFel, match="tak"):
        ai.ask("s", "p", SCHEMA)


@pytest.mark.parametrize("status, text", [(401, "nyckeln"), (404, "modellen"), (429, "krediten"), (503, "tillfälligt")])
def test_errors_are_explained_without_the_key(lager, status, text):
    with pytest.raises(AiFel, match=text) as error:
        http_ai(lager, {"OPENAI_API_KEY": "hemlig"}, {}, status=status).ask("s", "p", SCHEMA)
    assert "hemlig" not in str(error.value)


def test_overload_in_the_middle_of_the_answer_is_temporary(lager):
    """Svaret från Claude har redan börjat, så statusen är 200."""
    def stream(**_request):
        response = httpx.Response(200, request=httpx.Request("POST", "https://api.anthropic.com"))
        raise anthropic.APIStatusError("Overloaded", response=response, body={"error": {"type": "overloaded_error"}})

    client = SimpleNamespace(beta=SimpleNamespace(messages=SimpleNamespace(stream=stream)))
    with pytest.raises(AiFel, match="tillfälligt"):
        Ai(lager, {"ANTHROPIC_API_KEY": "x"}, claude_client=client).ask("s", "p", SCHEMA)


def test_missing_key(lager):
    with pytest.raises(AiFel, match="Nycklar"):
        Ai(lager, {}).ask("s", "p", SCHEMA)


def test_model_follows_the_provider(lager):
    ai = Ai(lager, {})
    ai.configure("openai", "claude-opus-5-6", "500000")
    assert ai.config()["model"] == "gpt-6.2-sol"
    with pytest.raises(AiFel):
        ai.configure("openai", "http://x y", "500000")


def test_connection_can_be_tried_from_the_page(lager):
    sent = {}
    ai = http_ai(lager, {"OLLAMA_URL": "http://dator"}, {"message": {"content": '{"svar": "Stockholm"}'}}, sent)
    client = TestClient(create_app(lager, ai=ai))
    client.post("/start", data={"namn": "Anna", "losenord": "hemligt-ord", "igen": "hemligt-ord"})
    assert "Den svarade: Stockholm" in client.post("/ai/prova").text
