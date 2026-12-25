"""LLMClient: one interface over Groq (default) and Ollama (fallback).

Design notes:
- We talk to both providers over plain HTTP (httpx) instead of their SDKs: two small JSON
  endpoints, fewer dependencies, and tests can fake the network with httpx.MockTransport.
- Fallback policy: only "the provider is temporarily unusable" errors (rate limit, timeout,
  5xx, connection refused, missing API key) trigger fallback. A 400 means OUR request is wrong;
  sending the same bad request to Ollama would just hide the bug.
- Every call logs provider, model, tokens and latency.
"""

import asyncio
import logging
import re
import time
from typing import Protocol, TypeVar

import httpx
from pydantic import BaseModel, ValidationError

from app.core.config import Settings, get_settings

log = logging.getLogger("frictionlabs.llm")

Messages = list[dict[str, str]]  # [{"role": "system"|"user"|"assistant", "content": "..."}]
T = TypeVar("T", bound=BaseModel)


# ---------- errors ----------


class LLMError(Exception):
    """Base class for everything this module raises."""


class ProviderUnavailable(LLMError):
    """Temporary provider problem. The client reacts by trying the fallback provider."""


class LLMRequestError(LLMError):
    """The provider rejected the request itself (bad model name, bad key, ...). No fallback."""


class LLMValidationError(LLMError):
    """The model's output didn't match the schema, even after one retry."""


# ---------- result ----------


class LLMResponse(BaseModel):
    text: str
    provider: str
    model: str
    prompt_tokens: int = 0
    completion_tokens: int = 0
    latency_ms: int = 0
    used_fallback: bool = False

    @property
    def total_tokens(self) -> int:
        return self.prompt_tokens + self.completion_tokens


# ---------- providers ----------


class Provider(Protocol):
    name: str
    default_model: str

    async def chat(
        self,
        messages: Messages,
        *,
        model: str,
        temperature: float,
        max_tokens: int,
        json_mode: bool,
    ) -> LLMResponse: ...


# A 429 that says "retry in a few seconds" (e.g. Groq's per-minute token window) is worth waiting
# out: falling back to a slow local model for every such blip would be much worse. Longer waits
# (e.g. a daily quota) are not waited for; the client falls back instead.
MAX_RETRY_AFTER_SECONDS = 30


async def _post_json(
    http: httpx.AsyncClient, url: str, *, max_wait: float = MAX_RETRY_AFTER_SECONDS,
    retries: int = 1, **kwargs,
) -> dict:
    """POST and translate every failure into one of our two error types. A 429 that says
    "retry in N seconds" (N <= max_wait) is waited out, up to `retries` times."""
    for attempt in range(retries + 1):
        try:
            resp = await http.post(url, **kwargs)
        except httpx.TimeoutException as e:
            raise ProviderUnavailable(f"timeout calling {url}") from e
        except httpx.TransportError as e:  # connection refused, DNS failure, ...
            raise ProviderUnavailable(f"cannot reach {url}: {e}") from e

        wait = _retry_after_seconds(resp, max_wait)
        if resp.status_code == 503 and wait is None:  # overloaded, and it did not say how long
            wait = min(5 * (attempt + 1), max_wait)
        if resp.status_code in (429, 503) and attempt < retries and wait is not None:
            log.info("%s from %s; waiting %.1fs then retrying", resp.status_code, url, wait)
            await asyncio.sleep(wait)
            continue
        break

    if resp.status_code == 429 or resp.status_code >= 500:
        raise ProviderUnavailable(f"{url} returned {resp.status_code}")
    if resp.status_code >= 400:
        raise LLMRequestError(f"{url} returned {resp.status_code}: {resp.text[:300]}")
    return resp.json()


def _retry_after_seconds(resp: httpx.Response, max_wait: float) -> float | None:
    # Groq says it in a header; Gemini in the body, as "retryDelay": "7s".
    said = re.search(r'"retryDelay":\s*"([\d.]+)s"', resp.text) if resp.status_code == 429 else None
    try:
        wait = float(resp.headers.get("retry-after") or (said[1] if said else ""))
    except ValueError:
        return None
    return wait if 0 <= wait <= max_wait else None


class GroqProvider:
    """Any OpenAI-style chat endpoint; Groq unless a subclass says otherwise."""

    name = "groq"

    def __init__(self, http: httpx.AsyncClient, settings: Settings):
        self._http = http
        self._base_url = getattr(settings, f"{self.name}_base_url").rstrip("/")
        self._api_key = getattr(settings, f"{self.name}_api_key").get_secret_value()
        self.default_model = getattr(settings, f"{self.name}_model")
        self._retry = {"max_wait": settings.llm_max_retry_after_seconds,
                       "retries": settings.llm_rate_limit_retries}

    async def chat(self, messages, *, model, temperature, max_tokens, json_mode) -> LLMResponse:
        if not self._api_key:
            # Treated as "unavailable" so a fresh clone without a key still works via Ollama.
            raise ProviderUnavailable(f"{self.name.upper()}_API_KEY is not set")

        body: dict = {
            "model": model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        if json_mode:
            # Groq requires the word "JSON" to appear in the prompt when this is on.
            body["response_format"] = {"type": "json_object"}

        start = time.perf_counter()
        data = await _post_json(
            self._http,
            f"{self._base_url}/chat/completions",
            json=body,
            headers={"Authorization": f"Bearer {self._api_key}"},
            **self._retry,
        )
        latency_ms = int((time.perf_counter() - start) * 1000)

        usage = data.get("usage", {})
        return LLMResponse(
            text=data["choices"][0]["message"]["content"] or "",
            provider=self.name,
            model=model,
            prompt_tokens=usage.get("prompt_tokens", 0),
            completion_tokens=usage.get("completion_tokens", 0),
            latency_ms=latency_ms,
        )


class GeminiProvider(GroqProvider):
    name = "gemini"


def _ollama_messages(messages, keep_images: bool):
    """Ollama wants plain-text content, with pictures as bare base64 in a separate `images` list.
    Text-only models cannot take pictures, so for them the pictures are dropped."""
    out = []
    for m in messages:
        if isinstance(m["content"], list):
            text = "\n".join(part["text"] for part in m["content"] if part.get("type") == "text")
            images = [part["image_url"]["url"].split(",", 1)[-1]  # strip "data:image/png;base64,"
                      for part in m["content"] if part.get("type") == "image_url"]
            m = {**m, "content": text}
            if keep_images and images:
                m["images"] = images
        out.append(m)
    return out


class OllamaProvider:
    name = "ollama"

    def __init__(self, http: httpx.AsyncClient, settings: Settings):
        self._http = http
        self._base_url = settings.ollama_base_url.rstrip("/")
        self._timeout = settings.ollama_timeout_seconds  # local models are slow on CPU
        self.default_model = settings.ollama_model
        self._vision_model = settings.ollama_vision_model
        self._num_ctx = settings.ollama_num_ctx

    async def chat(self, messages, *, model, temperature, max_tokens, json_mode) -> LLMResponse:
        body: dict = {
            "model": model,
            "messages": _ollama_messages(messages, keep_images=model == self._vision_model),
            "stream": False,  # one JSON reply instead of a token stream
            "options": {"temperature": temperature, "num_predict": max_tokens,
                        "num_ctx": self._num_ctx},
        }
        if json_mode:
            body["format"] = "json"
        # Roughly four characters to a token. Ollama cuts an oversized prompt without saying so.
        if sum(len(m["content"]) for m in body["messages"]) // 4 > self._num_ctx - max_tokens:
            log.warning("prompt too long for %d tokens of context; Ollama will drop part of it",
                        self._num_ctx)

        start = time.perf_counter()
        data = await _post_json(
            self._http, f"{self._base_url}/api/chat", json=body, timeout=self._timeout
        )
        latency_ms = int((time.perf_counter() - start) * 1000)

        return LLMResponse(
            text=data["message"]["content"],
            provider=self.name,
            model=model,
            prompt_tokens=data.get("prompt_eval_count", 0),
            completion_tokens=data.get("eval_count", 0),
            latency_ms=latency_ms,
        )


# ---------- the client ----------


class LLMClient:
    def __init__(self, settings: Settings | None = None, http: httpx.AsyncClient | None = None):
        settings = settings or get_settings()
        # `http` is injectable so tests can pass a client with a fake transport.
        self._http = http or httpx.AsyncClient(timeout=settings.llm_timeout_seconds)
        providers: dict[str, Provider] = {
            "groq": GroqProvider(self._http, settings),
            "gemini": GeminiProvider(self._http, settings),
            "ollama": OllamaProvider(self._http, settings),
        }
        self._primary = providers[settings.llm_provider]
        # Ollama is the safety net for the hosted providers. If Ollama is already primary, there is nothing
        # to fall back to.
        self._fallback = (providers["ollama"]
                          if settings.llm_provider != "ollama" and settings.llm_fallback_enabled
                          else None)
        # Models that actually answered, in order of first use. After a fallback this differs
        # from primary_model, and a report must name the model that really did the work.
        self.models_used: list[str] = []

    @property
    def primary_model(self) -> str:
        return self._primary.default_model

    async def aclose(self) -> None:
        await self._http.aclose()

    async def complete(
        self,
        messages: Messages,
        *,
        model: str | None = None,
        temperature: float = 0.2,
        max_tokens: int = 800,
        json_mode: bool = False,
    ) -> LLMResponse:
        # A `model` override only makes sense for the primary: a Groq model name means nothing
        # to Ollama, so the fallback always uses its own configured model.
        kwargs = dict(temperature=temperature, max_tokens=max_tokens, json_mode=json_mode)
        try:
            primary_model = model or self._primary.default_model
            resp = await self._call(self._primary, messages, primary_model, **kwargs)
            return self._note(resp)
        except ProviderUnavailable as primary_error:
            if self._fallback is None:
                raise
            log.warning("%s unavailable (%s); falling back to %s",
                        self._primary.name, primary_error, self._fallback.name)
            fb = self._fallback
            resp = await self._call(fb, messages, fb.default_model, **kwargs)
            return self._note(resp.model_copy(update={"used_fallback": True}))

    def _note(self, resp: LLMResponse) -> LLMResponse:
        if resp.model not in self.models_used:
            self.models_used.append(resp.model)
        return resp

    async def complete_structured(
        self, messages: Messages, schema: type[T], **kwargs
    ) -> tuple[T, list[LLMResponse]]:
        """Ask for JSON and validate it against `schema`.

        On invalid output, retry ONCE, showing the model its own answer and the validation
        error. Returns the parsed object plus every underlying call (the caller needs all of
        them for token accounting, retries included). Raises LLMValidationError if the retry
        also fails; the agent loop counts that as a failed step.
        """
        messages = list(messages)
        calls: list[LLMResponse] = []
        last_error: ValidationError | None = None

        for _attempt in range(2):
            try:
                resp = await self.complete(messages, json_mode=True, **kwargs)
            except LLMRequestError as e:
                # Groq answers 400 "Failed to validate JSON" when the model produced broken JSON.
                # That is a bad model reply, not a bad request: treat it like invalid output.
                # (gpt-oss also sometimes tries to call a tool we never offered: same treatment.)
                if not any(k in str(e) for k in ("validate JSON", "json_validate_failed", "called a tool")):
                    raise
                last_error = e  # type: ignore[assignment]
                messages = messages + [{"role": "user", "content":
                                        "Your last reply was not valid JSON. Reply with JSON only."}]
                continue
            calls.append(resp)
            try:
                return schema.model_validate_json(resp.text), calls
            except ValidationError as e:
                last_error = e
                messages = messages + [
                    {"role": "assistant", "content": resp.text},
                    {
                        "role": "user",
                        "content": "Your reply was not valid. Fix these errors and reply with "
                        f"JSON only:\n{e}",
                    },
                ]
        raise LLMValidationError(f"invalid output after retry: {last_error}")

    async def _call(self, provider: Provider, messages, model, **kwargs) -> LLMResponse:
        resp = await provider.chat(messages, model=model, **kwargs)
        log.info(
            "llm_call provider=%s model=%s prompt_tokens=%d completion_tokens=%d latency_ms=%d",
            resp.provider, resp.model, resp.prompt_tokens, resp.completion_tokens, resp.latency_ms,
        )
        return resp
