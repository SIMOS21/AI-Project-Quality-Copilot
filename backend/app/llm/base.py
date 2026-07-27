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


class LLMProviderError(Exception):
    code = "LLM_PROVIDER_FAILED"
    safe_message = "The language model could not generate a response."


class LLMProviderConfigurationError(LLMProviderError):
    code = "LLM_PROVIDER_NOT_CONFIGURED"
    safe_message = "The language-model provider is not configured."


class LLMProviderResponseError(LLMProviderError):
    code = "LLM_PROVIDER_INVALID_RESPONSE"
    safe_message = "The language-model provider returned an invalid response."


class LLMProvider(Protocol):
    @property
    def identity(self) -> LLMIdentity: ...

    def complete(self, messages: list[LLMMessage]) -> LLMCompletion: ...
