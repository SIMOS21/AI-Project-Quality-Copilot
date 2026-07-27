"""OpenAI-compatible Chat Completions provider for OpenRouter and NVIDIA NIM."""

from __future__ import annotations

import httpx

from app.llm.base import (
    LLMCompletion,
    LLMIdentity,
    LLMMessage,
    LLMProviderConfigurationError,
    LLMProviderError,
    LLMProviderResponseError,
)


def _chat_completions_url(base_url: str) -> str:
    normalized = base_url.rstrip("/")
    if normalized.endswith("/chat/completions"):
        return normalized
    return f"{normalized}/chat/completions"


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

    @property
    def identity(self) -> LLMIdentity:
        return self._identity

    def complete(self, messages: list[LLMMessage]) -> LLMCompletion:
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

        payload = {
            "model": self.identity.model,
            "messages": [
                {"role": message.role, "content": message.content} for message in messages
            ],
            "temperature": self._temperature,
            "max_tokens": self._max_output_tokens,
            "stream": False,
        }
        try:
            with httpx.Client(timeout=self._timeout_seconds) as client:
                response = client.post(
                    _chat_completions_url(self._base_url),
                    headers=headers,
                    json=payload,
                )
                response.raise_for_status()
                body = response.json()
        except (httpx.HTTPError, ValueError) as exc:
            raise LLMProviderError() from exc

        try:
            text = body["choices"][0]["message"]["content"]
            if not isinstance(text, str) or not text.strip():
                raise TypeError("empty completion")
            usage = body.get("usage") or {}
            prompt_tokens = usage.get("prompt_tokens")
            completion_tokens = usage.get("completion_tokens")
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
        )
