"""Deterministic local embedding provider for development and tests.

This provider is deliberately dependency-free and does not claim semantic
quality comparable to a production embedding model. It enables repeatable
local development, database migrations, integration tests, and API demos.
"""

from __future__ import annotations

import hashlib
import math
import re

from app.embeddings.base import EmbeddingProviderIdentity

_TOKEN_RE = re.compile(r"[\w'-]+", re.UNICODE)


class LocalHashEmbeddingProvider:
    def __init__(self, *, model: str, dimensions: int) -> None:
        self._identity = EmbeddingProviderIdentity(
            provider="local_hash", model=model, dimensions=dimensions
        )

    @property
    def identity(self) -> EmbeddingProviderIdentity:
        return self._identity

    def embed(self, texts: list[str]) -> list[list[float]]:
        return [self._embed_one(text) for text in texts]

    def _embed_one(self, text: str) -> list[float]:
        vector = [0.0] * self.identity.dimensions
        tokens = _TOKEN_RE.findall(text.casefold())
        if not tokens:
            tokens = [text.casefold() or "empty"]
        for position, token in enumerate(tokens):
            digest = hashlib.sha256(f"{position % 7}:{token}".encode("utf-8")).digest()
            index = int.from_bytes(digest[:8], "big") % self.identity.dimensions
            sign = 1.0 if digest[8] & 1 else -1.0
            weight = 1.0 + min(len(token), 24) / 24.0
            vector[index] += sign * weight
        norm = math.sqrt(sum(value * value for value in vector))
        if norm == 0:
            vector[0] = 1.0
            return vector
        return [value / norm for value in vector]
