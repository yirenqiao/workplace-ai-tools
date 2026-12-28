"""Commercial APIs, through the official SDKs. ONLY gateway.py may import this module (tested).

OpenAI, Gemini and company servers all speak the OpenAI protocol, so they share one client.
Model names are never guessed: the UI lists what the user's own key can use.
"""
from __future__ import annotations

from collections.abc import Iterator
from urllib.parse import urlparse

from . import keys
from .errors import AIError

BASE_URLS = {
    "openai": "https://api.openai.com/v1",
    "gemini": "https://generativelanguage.googleapis.com/v1beta/openai/",
}


def _base_url(provider: str, url: str) -> str:
    if provider != "compatible":
        return BASE_URLS[provider]
    parsed = urlparse(url or "")
    local = parsed.hostname in ("127.0.0.1", "localhost", "::1")
    if parsed.scheme != "https" and not (parsed.scheme == "http" and local):
        raise AIError("url_not_https")
    return url


def _key(provider: str) -> str:
    key = keys.load(provider)
    if not key:
        raise AIError("key_missing")
    return key


def _translate(exc: Exception) -> AIError:
    """SDK exceptions (both SDKs use the same class names) -> our error codes."""
    names = {c.__name__ for c in type(exc).__mro__}
    if "AuthenticationError" in names or "PermissionDeniedError" in names:
        return AIError("key_invalid")
    if "NotFoundError" in names:
        return AIError("api_model_unknown")
    if "RateLimitError" in names:
        return AIError("api_limit")
    if "APITimeoutError" in names:
        return AIError("api_timeout")
    if "APIConnectionError" in names:
        return AIError("offline")
    if "APIStatusError" in names:
        return AIError("api_error", status=getattr(exc, "status_code", 0))
    return AIError("api_error", status=0)


def list_models(provider: str, url: str = "") -> list[str]:
    try:
        if provider == "anthropic":
            import anthropic
            with anthropic.Anthropic(api_key=_key(provider), timeout=20, max_retries=0) as api:
                return [m.id for m in api.models.list(limit=100).data]
        import openai
        with openai.OpenAI(api_key=_key(provider), base_url=_base_url(provider, url), timeout=20, max_retries=0) as api:
            return sorted(m.id for m in api.models.list().data)
    except AIError:
        raise
    except Exception as exc:  # noqa: BLE001
        raise _translate(exc) from exc


def stream(provider: str, model: str, url: str, messages: list[dict], max_tokens: int,
           schema: dict | None = None) -> Iterator[dict]:
    if not model:
        raise AIError("api_model_missing")
    try:
        if provider == "anthropic":
            yield from _anthropic(model, messages, max_tokens, schema)
        else:
            yield from _openai(provider, model, url, messages, max_tokens, schema)
    except AIError:
        raise
    except Exception as exc:  # noqa: BLE001
        raise _translate(exc) from exc


def _anthropic(model: str, messages: list[dict], max_tokens: int, schema: dict | None) -> Iterator[dict]:
    import anthropic
    system = "\n\n".join(m["content"] for m in messages if m["role"] == "system")
    turns = [{"role": m["role"], "content": m["content"]} for m in messages if m["role"] != "system"]
    output: dict = {"effort": "low"} if "haiku-4" not in model else {}
    if schema:
        output["format"] = {"type": "json_schema", "schema": schema}
    # max_tokens also has to cover the thinking of the model, so it is not taken from the local setting
    args: dict = {"model": model, "max_tokens": max(max_tokens, 16000), "system": system, "messages": turns}
    if output:
        args["output_config"] = output
    if any(name in model for name in ("opus-5-5", "opus-5-6", "sonnet-5-5", "sonnet-5-6", "fable-5")):
        # a declined request is answered by the model Anthropic assigns instead of stopping
        args.update(betas=["server-side-fallback-2026-07-01"], fallbacks="default")
    with anthropic.Anthropic(api_key=_key("anthropic"), timeout=120, max_retries=1) as api:
        source = api.beta.messages if "betas" in args else api.messages
        with source.stream(**args) as events:
            for text in events.text_stream:
                yield {"type": "delta", "text": text}
            final = events.get_final_message()
    if final.stop_reason == "refusal":
        raise AIError("api_refused")
    yield {"type": "usage", "prompt_tokens": final.usage.input_tokens,
           "completion_tokens": final.usage.output_tokens,
           "finish": "length" if final.stop_reason == "max_tokens" else "stop"}


def _openai(provider: str, model: str, url: str, messages: list[dict], max_tokens: int,
            schema: dict | None) -> Iterator[dict]:
    import openai
    args: dict = {"model": model, "messages": messages, "stream": True}
    if provider == "openai":
        args["max_completion_tokens"] = max(max_tokens, 8000)
    else:
        args["max_tokens"] = max(max_tokens, 8000)
    if schema:
        args["response_format"] = {"type": "json_schema", "json_schema": {"name": "result", "schema": schema}}
    usage: dict = {"type": "usage", "finish": "stop"}
    with openai.OpenAI(api_key=_key(provider), base_url=_base_url(provider, url), timeout=120, max_retries=1) as api:
        for chunk in api.chat.completions.create(**args):
            if chunk.usage:
                usage.update(prompt_tokens=chunk.usage.prompt_tokens, completion_tokens=chunk.usage.completion_tokens)
            for choice in chunk.choices:
                if choice.delta and choice.delta.content:
                    yield {"type": "delta", "text": choice.delta.content}
                if choice.finish_reason:
                    usage["finish"] = choice.finish_reason
    yield usage
