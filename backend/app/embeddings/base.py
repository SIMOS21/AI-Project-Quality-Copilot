"""Provider-neutral embedding interfaces."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Protocol


class EmbeddingProviderError(Exception):
    """Safe provider failure that may be mapped to a gateway error."""

    safe_message = "The embedding provider could not process the request."


class EmbeddingProviderConfigurationError(EmbeddingProviderError):
    safe_message = "The embedding provider is not configured correctly."


class EmbeddingProviderResponseError(EmbeddingProviderError):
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
