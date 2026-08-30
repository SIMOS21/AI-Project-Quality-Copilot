"""Provider-neutral reranking contracts and safe error types."""

from __future__ import annotations

import math
from abc import ABC, abstractmethod
from dataclasses import dataclass


class RerankerError(Exception):
    """Safe reranking failure suitable for API mapping and telemetry."""

    code = "RERANKER_PROVIDER_FAILED"
    safe_message = "The reranking provider could not complete the request."

    def __init__(self, *, retry_after_seconds: int | None = None) -> None:
        super().__init__(self.safe_message)
        self.retry_after_seconds = retry_after_seconds


class RerankerConfigurationError(RerankerError):
    code = "RERANKER_PROVIDER_NOT_CONFIGURED"
    safe_message = "The reranking provider is not configured."


class RerankerAuthenticationError(RerankerError):
    code = "RERANKER_PROVIDER_AUTHENTICATION_FAILED"
    safe_message = "The reranking provider authentication failed."


class RerankerRateLimitError(RerankerError):
    code = "RERANKER_PROVIDER_RATE_LIMITED"
    safe_message = "The reranking provider rate limit was reached."


class RerankerUnavailableError(RerankerError):
    code = "RERANKER_PROVIDER_UNAVAILABLE"
    safe_message = "The reranking provider is temporarily unavailable."


class RerankerResponseError(RerankerError):
    code = "RERANKER_PROVIDER_INVALID_RESPONSE"
    safe_message = "The reranking provider returned an invalid response."


@dataclass(frozen=True)
class RerankerIdentity:
    provider: str
    model: str


class Reranker(ABC):
    """Score candidate passages against one query.

    Returned scores are aligned with the input passage order and normalized
    into the closed interval [0, 1]. Higher is more relevant.
    """

    @property
    @abstractmethod
    def identity(self) -> RerankerIdentity:
        raise NotImplementedError

    @abstractmethod
    def score(self, query: str, passages: list[str]) -> list[float]:
        raise NotImplementedError


def validate_scores(scores: list[float], *, expected_count: int) -> list[float]:
    if len(scores) != expected_count:
        raise RerankerResponseError()
    normalized = [float(score) for score in scores]
    if not all(math.isfinite(score) and 0.0 <= score <= 1.0 for score in normalized):
        raise RerankerResponseError()
    return normalized
