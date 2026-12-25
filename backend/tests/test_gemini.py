"""Gemini speaks the same format as Groq, with its own key, model and way of saying "wait"."""

import httpx

from app.core.config import Settings
from app.llm.client import LLMClient

HI = [{"role": "user", "content": "hi"}]


def ok():
    return httpx.Response(200, json={"choices": [{"message": {"content": "hello"}}]})


def make(handler, **extra):
    seen = []

    def route(request):
        seen.append(request)
        if "ollama" in request.url.host:
            return httpx.Response(200, json={"message": {"content": "local"}})
        return handler(len(seen))

    settings = Settings(_env_file=None, llm_provider="gemini", gemini_api_key="g-test",
                        groq_api_key="never-send-me", ollama_base_url="http://ollama.test:11434", **extra)
    return LLMClient(settings, httpx.AsyncClient(transport=httpx.MockTransport(route))), settings, seen


async def test_gemini_is_called_with_its_own_key_and_model():
    client, settings, seen = make(lambda n: ok())
    resp = await client.complete(HI)
    assert (resp.provider, resp.text) == ("gemini", "hello")
    assert str(seen[0].url) == "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions"
    assert seen[0].headers["authorization"] == "Bearer g-test"
    named = {client.primary_model, settings.active_model, settings.active_vision_model}
    assert named == {settings.gemini_model}


async def test_without_a_key_it_falls_back_to_the_local_model():
    client, _, seen = make(lambda n: ok())
    settings = Settings(_env_file=None, llm_provider="gemini", gemini_api_key="",
                        ollama_base_url="http://ollama.test:11434")
    client = LLMClient(settings, client._http)
    resp = await client.complete(HI)
    assert resp.provider == "ollama" and resp.used_fallback
    assert all("googleapis" not in r.url.host for r in seen)


async def test_the_wait_gemini_asks_for_is_respected(monkeypatch):
    waits = []

    async def sleep(seconds):
        waits.append(seconds)

    monkeypatch.setattr("app.llm.client.asyncio.sleep", sleep)
    limited = httpx.Response(429, json=[{"error": {"details": [{"retryDelay": "7s"}]}}])
    client, _, _ = make(lambda n: limited if n == 1 else ok())
    resp = await client.complete(HI)
    assert resp.text == "hello" and waits == [7.0]


def test_the_eval_can_name_a_gemini_model():
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).parents[2] / "eval"))
    import run_eval

    s = run_eval.make_settings("gemini:some-model", 5)
    assert (s.llm_provider, s.gemini_model) == ("gemini", "some-model")


async def test_an_overloaded_service_is_tried_again(monkeypatch):
    waits = []

    async def sleep(seconds):
        waits.append(seconds)

    monkeypatch.setattr("app.llm.client.asyncio.sleep", sleep)
    client, _, _ = make(lambda n: httpx.Response(503) if n < 3 else ok(), llm_rate_limit_retries=2)
    resp = await client.complete(HI)
    assert resp.provider == "gemini" and waits == [5, 10]
