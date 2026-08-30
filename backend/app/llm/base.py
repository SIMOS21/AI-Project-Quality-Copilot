"""Provider-neutral LLM contracts and safe provider errors."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class LLMIdentity:
    provider: str
    model: str


@dataclass(frozen=True)
class LLMMessage:
    role: str
    content: str


@dataclass(frozen=True)
class LLMCompletion:
    text: str
    provider: str
    model: str
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    total_tokens: int | None = None
    latency_ms: int | None = None
    generation_id: str | None = None
    finish_reason: str | None = None
    retry_count: int = 0
    fallback_used: bool = False
    cached: bool = False


class LLMProviderError(Exception):
    code = "LLM_PROVIDER_FAILED"
    safe_message = "The language model could not generate a response."

    def __init__(self, *, retry_after_seconds: int | None = None) -> None:
        super().__init__(self.safe_message)
        self.retry_after_seconds = retry_after_seconds


class LLMProviderConfigurationError(LLMProviderError):
    code = "LLM_PROVIDER_NOT_CONFIGURED"
    safe_message = "The language-model provider is not configured."


class LLMProviderAuthenticationError(LLMProviderError):
    code = "LLM_PROVIDER_AUTHENTICATION_FAILED"
    safe_message = "The language-model provider authentication failed."


class LLMProviderResponseError(LLMProviderError):
    code = "LLM_PROVIDER_INVALID_RESPONSE"
    safe_message = "The language-model provider returned an invalid response."


class LLMProviderRateLimitError(LLMProviderError):
    code = "LLM_PROVIDER_RATE_LIMITED"
    safe_message = "The language-model provider rate limit was reached."


class LLMProviderUnavailableError(LLMProviderError):
    code = "LLM_PROVIDER_UNAVAILABLE"
    safe_message = "The language-model provider is temporarily unavailable."


class LLMProvider(Protocol):
    @property
    def identity(self) -> LLMIdentity: ...

    def complete(self, messages: list[LLMMessage]) -> LLMCompletion: ...
