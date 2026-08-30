"""Unit tests for local and OpenAI-compatible embedding providers."""

from __future__ import annotations

import math
from typing import Any

import httpx
import pytest

from app.embeddings.base import (
    EmbeddingProviderConfigurationError,
    EmbeddingProviderError,
    EmbeddingProviderResponseError,
    validate_embeddings,
)
from app.embeddings.local_hash import LocalHashEmbeddingProvider
from app.embeddings.openai_compatible import OpenAICompatibleEmbeddingProvider


def test_local_hash_is_deterministic_normalized_and_fixed_size() -> None:
    provider = LocalHashEmbeddingProvider(model="local-hash-v1", dimensions=1024)
    first = provider.embed(["Project quality owner Alice"])[0]
    second = provider.embed(["Project quality owner Alice"])[0]
    other = provider.embed(["Risk mitigation owner Bob"])[0]

    assert first == second
    assert first != other
    assert len(first) == 1024
    assert math.isclose(sum(value * value for value in first), 1.0, rel_tol=1e-9)


def test_external_provider_requires_url_key_and_model() -> None:
    with pytest.raises(EmbeddingProviderConfigurationError):
        OpenAICompatibleEmbeddingProvider(
            provider_name="nvidia_nim",
            model="model",
            dimensions=1024,
            base_url="",
            api_key="",
            timeout_seconds=30,
        )


def test_openai_compatible_adapter_orders_vectors_by_response_index(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[dict[str, Any]] = []

    class FakeResponse:
        status_code = 200

        @staticmethod
        def json() -> dict[str, Any]:
            return {
                "data": [
                    {"index": 1, "embedding": [2.0, 0.0]},
                    {"index": 0, "embedding": [1.0, 0.0]},
                ]
            }

    class FakeClient:
        def __init__(self, *, timeout: float) -> None:
            calls.append({"timeout": timeout})

        def __enter__(self) -> "FakeClient":
            return self

        def __exit__(self, *_: object) -> None:
            return None

        def post(self, url: str, **kwargs: Any) -> FakeResponse:
            calls.append({"url": url, **kwargs})
            return FakeResponse()

    monkeypatch.setattr(httpx, "Client", FakeClient)
    provider = OpenAICompatibleEmbeddingProvider(
        provider_name="openrouter",
        model="embedding-model",
        dimensions=2,
        base_url="https://provider.example/v1/",
        api_key="secret-key",
        timeout_seconds=12,
    )

    vectors = provider.embed(["first", "second"])

    assert vectors == [[1.0, 0.0], [2.0, 0.0]]
    request = calls[1]
    assert request["url"] == "https://provider.example/v1/embeddings"
    assert request["json"] == {"model": "embedding-model", "input": ["first", "second"]}
    assert request["headers"]["Authorization"] == "Bearer secret-key"


def test_external_http_and_invalid_response_fail_safely(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class ErrorClient:
        def __init__(self, *, timeout: float) -> None:
            self.timeout = timeout

        def __enter__(self) -> "ErrorClient":
            return self

        def __exit__(self, *_: object) -> None:
            return None

        def post(self, *_: object, **__: object) -> object:
            raise httpx.ConnectError("secret remote details")

    monkeypatch.setattr(httpx, "Client", ErrorClient)
    provider = OpenAICompatibleEmbeddingProvider(
        provider_name="nvidia_nim",
        model="embedding-model",
        dimensions=2,
        base_url="https://provider.example/v1",
        api_key="secret-key",
        timeout_seconds=5,
    )
    with pytest.raises(EmbeddingProviderError) as raised:
        provider.embed(["text"])
    assert "secret" not in str(raised.value).lower()

    with pytest.raises(EmbeddingProviderResponseError):
        validate_embeddings([[1.0]], expected_count=1, dimensions=2)


def test_embedding_provider_classifies_auth_rate_limit_and_unavailable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.embeddings.base import (
        EmbeddingProviderAuthenticationError,
        EmbeddingProviderRateLimitError,
        EmbeddingProviderUnavailableError,
    )

    statuses = iter([401, 429, 503])

    class FakeResponse:
        def __init__(self, status_code: int) -> None:
            self.status_code = status_code
            self.headers = {"Retry-After": "9"}

        @staticmethod
        def json() -> dict[str, Any]:
            return {}

    class FakeClient:
        def __init__(self, *, timeout: float) -> None:
            self.timeout = timeout

        def __enter__(self) -> "FakeClient":
            return self

        def __exit__(self, *_: object) -> None:
            return None

        def post(self, *_: object, **__: object) -> FakeResponse:
            return FakeResponse(next(statuses))

    monkeypatch.setattr(httpx, "Client", FakeClient)
    provider = OpenAICompatibleEmbeddingProvider(
        provider_name="nvidia_nim",
        model="embedding-model",
        dimensions=1024,
        base_url="https://provider.example/v1",
        api_key="secret-key",
        timeout_seconds=5,
    )

    with pytest.raises(EmbeddingProviderAuthenticationError):
        provider.embed_query(["query"])
    with pytest.raises(EmbeddingProviderRateLimitError) as rate_limited:
        provider.embed_query(["query"])
    assert rate_limited.value.retry_after_seconds == 9
    with pytest.raises(EmbeddingProviderUnavailableError):
        provider.embed_query(["query"])
