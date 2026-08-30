"""Primary/fallback LLM provider composition."""

from __future__ import annotations

from dataclasses import replace

from app.core.logging import get_logger
from app.llm.base import LLMCompletion, LLMIdentity, LLMMessage, LLMProvider, LLMProviderError

logger = get_logger(__name__)


class FallbackLLMProvider:
    """Try the configured primary provider, then a separately configured fallback."""

    def __init__(self, primary: LLMProvider, fallback: LLMProvider) -> None:
        self._primary = primary
        self._fallback = fallback

    @property
    def identity(self) -> LLMIdentity:
        return self._primary.identity

    def complete(self, messages: list[LLMMessage]) -> LLMCompletion:
        try:
            return self._primary.complete(messages)
        except LLMProviderError as exc:
            logger.warning(
                "Primary LLM provider failed; trying fallback primary=%s fallback=%s code=%s",
                self._primary.identity.provider,
                self._fallback.identity.provider,
                getattr(exc, "code", "LLM_PROVIDER_FAILED"),
            )
            completion = self._fallback.complete(messages)
            return replace(completion, fallback_used=True)
