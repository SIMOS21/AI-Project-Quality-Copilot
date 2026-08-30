"""Reranker provider contract tests."""

from __future__ import annotations

import math
from typing import Any

import httpx
import pytest

from app.reranking.base import RerankerConfigurationError, RerankerError
from app.reranking.local_overlap import LocalOverlapReranker
from app.reranking.nvidia_nim import NvidiaNimReranker


def test_local_overlap_is_deterministic_and_normalized() -> None:
    provider = LocalOverlapReranker()
    scores = provider.score(
        "critical audit action",
        ["critical audit action is assigned", "unrelated project note"],
    )
    assert scores[0] == 1.0
    assert scores[1] == 0.0


def test_nvidia_ranking_adapter_orders_scores_by_original_index(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[dict[str, Any]] = []

    class FakeResponse:
        @staticmethod
        def raise_for_status() -> None:
            return None

        @staticmethod
        def json() -> dict[str, Any]:
            return {
                "rankings": [
                    {"index": 1, "logit": -2.0},
                    {"index": 0, "logit": 2.0},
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
    provider = NvidiaNimReranker(
        provider_name="nvidia_nim",
        model="nvidia/reranker",
        base_url="https://integrate.api.nvidia.com/",
        api_key="secret",
        timeout_seconds=11,
    )
    scores = provider.score("question", ["first", "second"])

    assert scores[0] > scores[1]
    assert math.isclose(scores[0], 1 / (1 + math.exp(-2.0)))
    request = calls[1]
    assert request["url"] == "https://integrate.api.nvidia.com/v1/retrieval/nvidia/reranker/reranking"
    assert request["headers"]["Authorization"] == "Bearer secret"
    assert request["json"] == {
        "model": "nvidia/reranker",
        "query": {"text": "question"},
        "passages": [{"text": "first"}, {"text": "second"}],
        "truncate": "END",
    }


def test_nvidia_adapter_requires_configuration_and_fails_safely(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    with pytest.raises(RerankerConfigurationError):
        NvidiaNimReranker(
            provider_name="nvidia_nim",
            model="model",
            base_url="",
            api_key="",
            timeout_seconds=30,
        )

    class ErrorClient:
        def __init__(self, *, timeout: float) -> None:
            self.timeout = timeout

        def __enter__(self) -> "ErrorClient":
            return self

        def __exit__(self, *_: object) -> None:
            return None

        def post(self, *_: object, **__: object) -> object:
            raise httpx.ConnectError("secret remote failure")

    monkeypatch.setattr(httpx, "Client", ErrorClient)
    provider = NvidiaNimReranker(
        provider_name="nvidia_nim",
        model="model",
        base_url="https://provider.example",
        api_key="secret-key",
        timeout_seconds=5,
    )
    with pytest.raises(RerankerError) as raised:
        provider.score("query", ["passage"])
    assert "secret" not in str(raised.value).lower()


def test_reranker_classifies_auth_rate_limit_and_unavailable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.reranking.base import (
        RerankerAuthenticationError,
        RerankerRateLimitError,
        RerankerUnavailableError,
    )

    statuses = iter([403, 429, 503])

    class FakeResponse:
        def __init__(self, status_code: int) -> None:
            self.status_code = status_code
            self.headers = {"Retry-After": "11"}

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
    provider = NvidiaNimReranker(
        provider_name="nvidia_nim",
        model="nvidia/reranker",
        base_url="https://provider.example",
        api_key="secret-key",
        timeout_seconds=5,
    )

    with pytest.raises(RerankerAuthenticationError):
        provider.score("query", ["passage"])
    with pytest.raises(RerankerRateLimitError) as rate_limited:
        provider.score("query", ["passage"])
    assert rate_limited.value.retry_after_seconds == 11
    with pytest.raises(RerankerUnavailableError):
        provider.score("query", ["passage"])
