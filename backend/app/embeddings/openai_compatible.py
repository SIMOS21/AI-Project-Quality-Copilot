"""OpenAI-compatible embeddings adapter for external providers."""

from __future__ import annotations

from typing import Any

import httpx

from app.embeddings.base import (
    EmbeddingProviderAuthenticationError,
    EmbeddingProviderConfigurationError,
    EmbeddingProviderError,
    EmbeddingProviderIdentity,
    EmbeddingProviderRateLimitError,
    EmbeddingProviderResponseError,
    EmbeddingProviderUnavailableError,
)


def _retry_after_seconds(response: object) -> int | None:
    headers = getattr(response, "headers", {})
    getter = getattr(headers, "get", None)
    raw = getter("Retry-After") if callable(getter) else None
    if not raw:
        return None
    try:
        return max(0, int(float(raw)))
    except ValueError:
        return None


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

        self._provider_name = provider_name.strip().lower()
        self._identity = EmbeddingProviderIdentity(
            provider=self._provider_name,
            model=model,
            dimensions=dimensions,
        )
        self._endpoint = f"{base_url.rstrip('/')}/embeddings"
        self._api_key = api_key
        self._timeout = timeout_seconds

    @property
    def identity(self) -> EmbeddingProviderIdentity:
        return self._identity

    def _embed(
        self,
        texts: list[str],
        *,
        input_type: str | None = None,
    ) -> list[list[float]]:
        payload: dict[str, Any] = {
            "model": self.identity.model,
            "input": texts,
        }

        # NVIDIA Retriever models distinguish document/passages from queries.
        # These parameters are only added for NVIDIA NIM so that OpenRouter
        # and generic OpenAI-compatible providers keep their original payload.
        if self._provider_name == "nvidia_nim":
            payload.update(
                {
                    "dimensions": self.identity.dimensions,
                    "encoding_format": "float",
                    "truncate": "END",
                }
            )
            if input_type is not None:
                payload["input_type"] = input_type

        try:
            with httpx.Client(timeout=self._timeout) as client:
                response = client.post(
                    self._endpoint,
                    headers={
                        "Authorization": f"Bearer {self._api_key}",
                        "Content-Type": "application/json",
                    },
                    json=payload,
                )
        except (httpx.TimeoutException, httpx.ConnectError, httpx.NetworkError) as exc:
            raise EmbeddingProviderUnavailableError() from exc
        except httpx.HTTPError as exc:
            raise EmbeddingProviderError() from exc

        status_code = response.status_code
        retry_after = _retry_after_seconds(response)
        if status_code in {401, 403}:
            raise EmbeddingProviderAuthenticationError()
        if status_code == 429:
            raise EmbeddingProviderRateLimitError(retry_after_seconds=retry_after)
        if status_code >= 500:
            raise EmbeddingProviderUnavailableError(retry_after_seconds=retry_after)
        if status_code < 200 or status_code >= 300:
            raise EmbeddingProviderError()

        try:
            payload_response: dict[str, Any] = response.json()
            rows = payload_response["data"]
            ordered = sorted(
                rows,
                key=lambda item: int(item.get("index", 0)),
            )
            return [
                [float(value) for value in item["embedding"]]
                for item in ordered
            ]
        except (KeyError, TypeError, ValueError) as exc:
            raise EmbeddingProviderResponseError() from exc

    def embed(self, texts: list[str]) -> list[list[float]]:
        """Backward-compatible generic embedding call."""
        return self._embed(texts)

    def embed_query(self, texts: list[str]) -> list[list[float]]:
        """Embed user/search queries."""
        return self._embed(texts, input_type="query")

    def embed_passages(self, texts: list[str]) -> list[list[float]]:
        """Embed document chunks during indexing."""
        return self._embed(texts, input_type="passage")
