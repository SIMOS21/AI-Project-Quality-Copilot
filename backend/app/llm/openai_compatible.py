"""OpenAI-compatible Chat Completions provider for OpenRouter and NVIDIA NIM."""

from __future__ import annotations

import time
from collections.abc import Mapping
from typing import Any

import httpx

from app.llm.base import (
    LLMCompletion,
    LLMIdentity,
    LLMMessage,
    LLMProviderAuthenticationError,
    LLMProviderConfigurationError,
    LLMProviderError,
    LLMProviderRateLimitError,
    LLMProviderResponseError,
    LLMProviderUnavailableError,
)

_RETRYABLE_STATUS_CODES = {429, 500, 502, 503, 504}


def _chat_completions_url(base_url: str) -> str:
    normalized = base_url.rstrip("/")
    if normalized.endswith("/chat/completions"):
        return normalized
    return f"{normalized}/chat/completions"


def _header(headers: object, name: str) -> str | None:
    if isinstance(headers, Mapping):
        value = headers.get(name) or headers.get(name.lower())
        return str(value) if value is not None else None
    getter = getattr(headers, "get", None)
    if callable(getter):
        value = getter(name)
        return str(value) if value is not None else None
    return None


def _retry_after_seconds(response: object) -> int | None:
    raw = _header(getattr(response, "headers", {}), "Retry-After")
    if not raw:
        return None
    try:
        return max(0, int(float(raw)))
    except ValueError:
        return None


class OpenAICompatibleChatProvider:
    def __init__(
        self,
        *,
        provider: str,
        model: str,
        base_url: str | None,
        api_key: str | None,
        timeout_seconds: float,
        temperature: float,
        max_output_tokens: int,
        site_url: str | None = None,
        app_title: str | None = None,
        max_retries: int = 0,
        retry_backoff_seconds: float = 0.5,
    ) -> None:
        if not base_url or not api_key:
            raise LLMProviderConfigurationError()
        self._identity = LLMIdentity(provider=provider, model=model)
        self._base_url = base_url
        self._api_key = api_key
        self._timeout_seconds = timeout_seconds
        self._temperature = temperature
        self._max_output_tokens = max_output_tokens
        self._site_url = site_url
        self._app_title = app_title
        self._max_retries = max_retries
        self._retry_backoff_seconds = retry_backoff_seconds

    @property
    def identity(self) -> LLMIdentity:
        return self._identity

    def _headers(self) -> dict[str, str]:
        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Accept": "application/json",
            "Content-Type": "application/json",
        }
        if self.identity.provider == "openrouter":
            if self._site_url:
                headers["HTTP-Referer"] = self._site_url
            if self._app_title:
                headers["X-OpenRouter-Title"] = self._app_title
        return headers

    def _payload(self, messages: list[LLMMessage]) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "model": self.identity.model,
            "messages": [
                {"role": message.role, "content": message.content}
                for message in messages
            ],
            "temperature": self._temperature,
            "max_tokens": self._max_output_tokens,
            "stream": False,
        }

        # Nemotron 3 can spend the output-token budget on internal reasoning.
        # For grounded project RAG we want the token budget available for the
        # auditable answer itself, so thinking is disabled explicitly.
        if (
            self.identity.provider == "nvidia_nim"
            and self.identity.model == "nvidia/nemotron-3-nano-30b-a3b"
        ):
            payload["chat_template_kwargs"] = {
                "enable_thinking": False
            }

        return payload

    def complete(self, messages: list[LLMMessage]) -> LLMCompletion:
        started = time.perf_counter()
        last_error: Exception | None = None
        last_retry_after: int | None = None

        for attempt in range(self._max_retries + 1):
            try:
                with httpx.Client(timeout=self._timeout_seconds) as client:
                    response = client.post(
                        _chat_completions_url(self._base_url),
                        headers=self._headers(),
                        json=self._payload(messages),
                    )
                status_code = int(getattr(response, "status_code", 200))
                last_retry_after = _retry_after_seconds(response)

                if status_code in _RETRYABLE_STATUS_CODES:
                    if attempt < self._max_retries:
                        delay = (
                            float(last_retry_after)
                            if last_retry_after is not None
                            else self._retry_backoff_seconds * (2**attempt)
                        )
                        if delay > 0:
                            time.sleep(delay)
                        continue
                    if status_code == 429:
                        raise LLMProviderRateLimitError(
                            retry_after_seconds=last_retry_after
                        )
                    raise LLMProviderUnavailableError(
                        retry_after_seconds=last_retry_after
                    )

                if status_code in {401, 403}:
                    raise LLMProviderAuthenticationError()
                if status_code >= 400:
                    raise LLMProviderError()

                raise_for_status = getattr(response, "raise_for_status", None)
                if callable(raise_for_status):
                    raise_for_status()
                body = response.json()
                return self._parse_completion(
                    body,
                    response=response,
                    latency_ms=round((time.perf_counter() - started) * 1000),
                    retry_count=attempt,
                )
            except (LLMProviderRateLimitError, LLMProviderUnavailableError):
                raise
            except LLMProviderError:
                raise
            except (httpx.TimeoutException, httpx.ConnectError, httpx.NetworkError) as exc:
                last_error = exc
                if attempt < self._max_retries:
                    delay = self._retry_backoff_seconds * (2**attempt)
                    if delay > 0:
                        time.sleep(delay)
                    continue
                raise LLMProviderUnavailableError() from exc
            except (httpx.HTTPError, ValueError) as exc:
                last_error = exc
                if attempt < self._max_retries:
                    delay = self._retry_backoff_seconds * (2**attempt)
                    if delay > 0:
                        time.sleep(delay)
                    continue
                raise LLMProviderError() from exc

        raise LLMProviderError(retry_after_seconds=last_retry_after) from last_error

    def _parse_completion(
        self,
        body: object,
        *,
        response: object,
        latency_ms: int,
        retry_count: int,
    ) -> LLMCompletion:
        try:
            if not isinstance(body, dict):
                raise TypeError("completion body must be an object")
            choice = body["choices"][0]
            text = choice["message"]["content"]
            if not isinstance(text, str) or not text.strip():
                raise TypeError("empty completion")
            raw_finish_reason = choice.get("finish_reason")
            finish_reason = (
                str(raw_finish_reason) if raw_finish_reason is not None else None
            )
            usage = body.get("usage") or {}
            prompt_tokens = usage.get("prompt_tokens")
            completion_tokens = usage.get("completion_tokens")
            total_tokens = usage.get("total_tokens")
            generation_id = (
                _header(getattr(response, "headers", {}), "X-Generation-Id")
                or body.get("id")
            )
        except (KeyError, IndexError, TypeError, AttributeError) as exc:
            raise LLMProviderResponseError() from exc

        return LLMCompletion(
            text=text.strip(),
            provider=self.identity.provider,
            model=self.identity.model,
            prompt_tokens=(int(prompt_tokens) if prompt_tokens is not None else None),
            completion_tokens=(
                int(completion_tokens) if completion_tokens is not None else None
            ),
            total_tokens=(int(total_tokens) if total_tokens is not None else None),
            latency_ms=latency_ms,
            generation_id=(str(generation_id) if generation_id else None),
            finish_reason=finish_reason,
            retry_count=retry_count,
        )
