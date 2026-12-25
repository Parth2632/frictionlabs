"""LLMClient tests. No network: httpx.MockTransport plays the part of Groq and Ollama."""

import json

import httpx
import pytest
from pydantic import BaseModel

from app.core.config import Settings
from app.llm.client import LLMClient, LLMRequestError, LLMValidationError, ProviderUnavailable


def groq_ok(text="hello"):
    return httpx.Response(
        200,
        json={
            "choices": [{"message": {"content": text}}],
            "usage": {"prompt_tokens": 10, "completion_tokens": 5},
        },
    )


def ollama_ok(text="local hello"):
    return httpx.Response(
        200,
        json={"message": {"content": text}, "prompt_eval_count": 7, "eval_count": 3},
    )


def make_client(groq_handler=None, ollama_handler=None, provider="groq", key="test-key"):
    """Build a client whose HTTP layer routes by hostname to the given handler functions."""
    calls = {"groq": 0, "ollama": 0}

    def route(request: httpx.Request) -> httpx.Response:
        name = "groq" if "groq" in request.url.host else "ollama"
        calls[name] += 1
        handler = groq_handler if name == "groq" else ollama_handler
        assert handler is not None, f"unexpected call to {name}"
        return handler(request)

    settings = Settings(
        _env_file=None,
        llm_provider=provider,
        groq_api_key=key,
        groq_base_url="https://api.groq.test/v1",
        ollama_base_url="http://ollama.test:11434",
    )
    http = httpx.AsyncClient(transport=httpx.MockTransport(route))
    return LLMClient(settings, http), calls


async def test_groq_success_reports_tokens_and_latency():
    client, calls = make_client(groq_handler=lambda r: groq_ok())
    resp = await client.complete([{"role": "user", "content": "hi"}])
    assert (resp.provider, resp.text, resp.used_fallback) == ("groq", "hello", False)
    assert resp.total_tokens == 15
    assert resp.latency_ms >= 0
    assert calls == {"groq": 1, "ollama": 0}


async def test_rate_limit_falls_back_to_ollama():
    client, calls = make_client(
        groq_handler=lambda r: httpx.Response(429), ollama_handler=lambda r: ollama_ok()
    )
    resp = await client.complete([{"role": "user", "content": "hi"}], model="groq-only-model")
    assert resp.provider == "ollama" and resp.used_fallback
    # The groq model name must NOT be sent to Ollama.
    assert resp.model != "groq-only-model"
    assert calls == {"groq": 1, "ollama": 1}


async def test_timeout_falls_back_to_ollama():
    def slow(request):
        raise httpx.ReadTimeout("too slow")

    client, _ = make_client(groq_handler=slow, ollama_handler=lambda r: ollama_ok())
    resp = await client.complete([{"role": "user", "content": "hi"}])
    assert resp.provider == "ollama" and resp.used_fallback


async def test_missing_key_falls_back_without_calling_groq():
    client, calls = make_client(ollama_handler=lambda r: ollama_ok(), key="")
    resp = await client.complete([{"role": "user", "content": "hi"}])
    assert resp.provider == "ollama"
    assert calls["groq"] == 0


async def test_bad_request_does_not_fall_back():
    # A 400 is our bug; hiding it behind Ollama would make it much harder to find.
    client, calls = make_client(groq_handler=lambda r: httpx.Response(400, text="bad model"))
    with pytest.raises(LLMRequestError):
        await client.complete([{"role": "user", "content": "hi"}])
    assert calls["ollama"] == 0


async def test_ollama_primary_has_no_fallback():
    def down(request):
        raise httpx.ConnectError("refused")

    client, _ = make_client(ollama_handler=down, provider="ollama")
    with pytest.raises(ProviderUnavailable):
        await client.complete([{"role": "user", "content": "hi"}])


async def test_both_providers_down_raises():
    def down(request):
        raise httpx.ConnectError("refused")

    client, _ = make_client(groq_handler=lambda r: httpx.Response(503), ollama_handler=down)
    with pytest.raises(ProviderUnavailable):
        await client.complete([{"role": "user", "content": "hi"}])


class Pick(BaseModel):
    element_id: int


async def test_structured_retries_once_with_the_error_then_succeeds():
    seen_bodies = []
    replies = iter(['{"element_id": "not a number"}', '{"element_id": 4}'])

    def handler(request):
        seen_bodies.append(request.read().decode())
        return groq_ok(next(replies))

    client, _ = make_client(groq_handler=handler)
    value, calls = await client.complete_structured([{"role": "user", "content": "JSON pls"}], Pick)
    assert value.element_id == 4
    assert len(calls) == 2  # both calls are returned so tokens can be counted
    assert "not valid" in seen_bodies[1]  # the retry showed the model its mistake


async def test_structured_gives_up_after_one_retry():
    client, calls = make_client(groq_handler=lambda r: groq_ok("not json at all"))
    with pytest.raises(LLMValidationError):
        await client.complete_structured([{"role": "user", "content": "JSON pls"}], Pick)
    assert calls["groq"] == 2  # exactly one retry, never a loop


async def test_short_retry_after_waits_and_retries_groq_instead_of_falling_back():
    attempts = []

    def handler(request):
        attempts.append(1)
        if len(attempts) == 1:
            return httpx.Response(429, headers={"retry-after": "0"})
        return groq_ok("second try worked")

    client, calls = make_client(groq_handler=handler)
    resp = await client.complete([{"role": "user", "content": "hi"}])
    assert resp.provider == "groq" and not resp.used_fallback
    assert calls == {"groq": 2, "ollama": 0}


async def test_long_retry_after_falls_back_immediately():
    # e.g. a daily quota: waiting hours is pointless, so go straight to the local model.
    client, calls = make_client(
        groq_handler=lambda r: httpx.Response(429, headers={"retry-after": "3600"}),
        ollama_handler=lambda r: ollama_ok(),
    )
    resp = await client.complete([{"role": "user", "content": "hi"}])
    assert resp.used_fallback and calls == {"groq": 1, "ollama": 1}


async def test_retry_happens_only_once():
    client, calls = make_client(
        groq_handler=lambda r: httpx.Response(429, headers={"retry-after": "0"}),
        ollama_handler=lambda r: ollama_ok(),
    )
    resp = await client.complete([{"role": "user", "content": "hi"}])
    assert resp.used_fallback and calls == {"groq": 2, "ollama": 1}


async def test_fallback_can_be_disabled_so_evals_never_mix_models():
    import httpx

    from app.core.config import Settings
    from app.llm.client import LLMClient, ProviderUnavailable

    def handler(request):
        if "groq" in request.url.host:
            return httpx.Response(500, json={"error": {"message": "boom"}})
        raise AssertionError("fallback must not be called")

    http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    settings = Settings(_env_file=None, groq_api_key="k", llm_fallback_enabled=False)
    client = LLMClient(settings, http=http)
    with pytest.raises(ProviderUnavailable):
        await client.complete([{"role": "user", "content": "hi"}])


async def test_per_minute_rate_limits_are_waited_out_repeatedly_when_configured():
    import httpx

    from app.core.config import Settings
    from app.llm.client import LLMClient

    calls = {"n": 0}

    def handler(request):
        calls["n"] += 1
        if calls["n"] <= 3:
            return httpx.Response(429, headers={"retry-after": "0"}, json={})
        return httpx.Response(200, json={"choices": [{"message": {"content": "ok"}}], "usage": {}})

    settings = Settings(_env_file=None, groq_api_key="k", llm_fallback_enabled=False,
                        llm_rate_limit_retries=4, llm_max_retry_after_seconds=60)
    client = LLMClient(settings, http=httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    assert (await client.complete([{"role": "user", "content": "hi"}])).text == "ok"
    assert calls["n"] == 4

    calls["n"] = -100  # always 429 with a wait longer than allowed: no waiting, immediate error
    def too_long(request):
        return httpx.Response(429, headers={"retry-after": "3600"}, json={})
    client = LLMClient(settings, http=httpx.AsyncClient(transport=httpx.MockTransport(too_long)))
    import pytest

    from app.llm.client import ProviderUnavailable
    with pytest.raises(ProviderUnavailable):
        await client.complete([{"role": "user", "content": "hi"}])


async def test_broken_json_rejected_by_groq_is_retried_like_invalid_output():
    import httpx
    from pydantic import BaseModel

    from app.core.config import Settings
    from app.llm.client import LLMClient

    class Out(BaseModel):
        x: int

    calls = {"n": 0}

    def handler(request):
        calls["n"] += 1
        if calls["n"] == 1:
            return httpx.Response(400, json={"error": {"message": "Failed to validate JSON."}})
        return httpx.Response(200, json={"choices": [{"message": {"content": '{"x": 1}'}}], "usage": {}})

    settings = Settings(_env_file=None, groq_api_key="k", llm_fallback_enabled=False)
    client = LLMClient(settings, http=httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    out, _ = await client.complete_structured([{"role": "user", "content": "hi"}], Out)
    assert out.x == 1 and calls["n"] == 2


async def test_records_the_model_that_really_answered():
    """With no Groq key the local model does the work, and the report must say so."""
    reply = {"message": {"content": "hi"}, "prompt_eval_count": 1, "eval_count": 1}
    http = httpx.AsyncClient(transport=httpx.MockTransport(lambda _: httpx.Response(200, json=reply)))
    client = LLMClient(Settings(llm_provider="groq", groq_api_key="", ollama_model="local-model"), http)
    await client.complete([{"role": "user", "content": "x"}])
    assert client.models_used == ["local-model"]
    await client.aclose()


async def test_ollama_is_given_room_for_a_large_page_and_a_cut_is_logged(caplog):
    sent = []

    def handler(request):
        sent.append(json.loads(request.content))
        return ollama_ok()

    client, _ = make_client(ollama_handler=handler, provider="ollama")
    await client.complete([{"role": "user", "content": "hi"}])
    assert sent[0]["options"]["num_ctx"] == 8192
    assert "too long" not in caplog.text
    await client.complete([{"role": "user", "content": "word " * 8000}])
    assert "too long" in caplog.text
