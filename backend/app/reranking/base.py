"""Provider-neutral reranking contracts and safe error types."""

from __future__ import annotations

import math
from abc import ABC, abstractmethod
from dataclasses import dataclass


class RerankerError(Exception):
    """Base error whose details are safe to map to a generic API failure."""

    safe_message = "The reranking provider could not complete the request."


class RerankerConfigurationError(RerankerError):
    safe_message = "The reranking provider is not configured."


class RerankerResponseError(RerankerError):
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
