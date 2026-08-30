"""Provider-neutral embedding interfaces."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Protocol


class EmbeddingProviderError(Exception):
    """Safe provider failure suitable for API mapping and telemetry."""

    code = "EMBEDDING_PROVIDER_FAILED"
    safe_message = "The embedding provider could not process the request."

    def __init__(self, *, retry_after_seconds: int | None = None) -> None:
        super().__init__(self.safe_message)
        self.retry_after_seconds = retry_after_seconds


class EmbeddingProviderConfigurationError(EmbeddingProviderError):
    code = "EMBEDDING_PROVIDER_NOT_CONFIGURED"
    safe_message = "The embedding provider is not configured correctly."


class EmbeddingProviderAuthenticationError(EmbeddingProviderError):
    code = "EMBEDDING_PROVIDER_AUTHENTICATION_FAILED"
    safe_message = "The embedding provider authentication failed."


class EmbeddingProviderRateLimitError(EmbeddingProviderError):
    code = "EMBEDDING_PROVIDER_RATE_LIMITED"
    safe_message = "The embedding provider rate limit was reached."


class EmbeddingProviderUnavailableError(EmbeddingProviderError):
    code = "EMBEDDING_PROVIDER_UNAVAILABLE"
    safe_message = "The embedding provider is temporarily unavailable."


class EmbeddingProviderResponseError(EmbeddingProviderError):
    code = "EMBEDDING_PROVIDER_INVALID_RESPONSE"
    safe_message = "The embedding provider returned an invalid response."


@dataclass(frozen=True)
class EmbeddingProviderIdentity:
    provider: str
    model: str
    dimensions: int


class EmbeddingProvider(Protocol):
    @property
    def identity(self) -> EmbeddingProviderIdentity: ...

    def embed(self, texts: list[str]) -> list[list[float]]: ...


def validate_embeddings(
    vectors: list[list[float]], *, expected_count: int, dimensions: int
) -> list[list[float]]:
    if len(vectors) != expected_count:
        raise EmbeddingProviderResponseError()
    normalized: list[list[float]] = []
    for vector in vectors:
        values = [float(item) for item in vector]
        if len(values) != dimensions or not all(math.isfinite(item) for item in values):
            raise EmbeddingProviderResponseError()
        normalized.append(values)
    return normalized
