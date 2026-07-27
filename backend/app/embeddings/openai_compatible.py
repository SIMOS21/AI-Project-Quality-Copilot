"""OpenAI-compatible embeddings adapter for external providers."""

from __future__ import annotations

from typing import Any

import httpx

from app.embeddings.base import (
    EmbeddingProviderConfigurationError,
    EmbeddingProviderError,
    EmbeddingProviderIdentity,
    EmbeddingProviderResponseError,
)


class OpenAICompatibleEmbeddingProvider:
    def __init__(
        self,
        *,
        provider_name: str,
        model: str,
        dimensions: int,
        base_url: str,
        api_key: str,
        timeout_seconds: float,
    ) -> None:
        if not base_url.strip() or not api_key.strip() or not model.strip():
            raise EmbeddingProviderConfigurationError()
        self._identity = EmbeddingProviderIdentity(
            provider=provider_name, model=model, dimensions=dimensions
        )
        self._endpoint = f"{base_url.rstrip('/')}/embeddings"
        self._api_key = api_key
        self._timeout = timeout_seconds

    @property
    def identity(self) -> EmbeddingProviderIdentity:
        return self._identity

    def embed(self, texts: list[str]) -> list[list[float]]:
        try:
            with httpx.Client(timeout=self._timeout) as client:
                response = client.post(
                    self._endpoint,
                    headers={
                        "Authorization": f"Bearer {self._api_key}",
                        "Content-Type": "application/json",
                    },
                    json={"model": self.identity.model, "input": texts},
                )
        except httpx.HTTPError as exc:
            raise EmbeddingProviderError() from exc
        if response.status_code < 200 or response.status_code >= 300:
            raise EmbeddingProviderError()
        try:
            payload: dict[str, Any] = response.json()
            rows = payload["data"]
            ordered = sorted(rows, key=lambda item: int(item.get("index", 0)))
            return [[float(value) for value in item["embedding"]] for item in ordered]
        except (KeyError, TypeError, ValueError) as exc:
            raise EmbeddingProviderResponseError() from exc
