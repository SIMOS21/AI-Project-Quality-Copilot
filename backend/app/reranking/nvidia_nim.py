"""NVIDIA NeMo Retriever NIM reranking adapter."""

from __future__ import annotations

import math
from typing import Any

import httpx

from app.reranking.base import (
    Reranker,
    RerankerAuthenticationError,
    RerankerConfigurationError,
    RerankerError,
    RerankerIdentity,
    RerankerRateLimitError,
    RerankerResponseError,
    RerankerUnavailableError,
    validate_scores,
)


class NvidiaNimReranker(Reranker):
    """Call the NVIDIA NeMo Retriever reranking endpoint.

    NVIDIA returns logits, not probabilities. They are converted with a
    numerically stable sigmoid so callers always receive [0, 1] scores.
    """

    def __init__(
        self,
        *,
        provider_name: str,
        model: str,
        base_url: str,
        api_key: str,
        timeout_seconds: float,
    ) -> None:
        if not model.strip() or not base_url.strip() or not api_key.strip():
            raise RerankerConfigurationError()
        self._identity = RerankerIdentity(
            provider=provider_name.strip().lower(), model=model.strip()
        )
        self._base_url = base_url.rstrip("/")
        self._api_key = api_key
        self._timeout_seconds = timeout_seconds

    @property
    def identity(self) -> RerankerIdentity:
        return self._identity

    @staticmethod
    def _sigmoid(value: float) -> float:
        if value >= 0:
            z = math.exp(-value)
            return 1.0 / (1.0 + z)
        z = math.exp(value)
        return z / (1.0 + z)

    def score(self, query: str, passages: list[str]) -> list[float]:
        if not passages:
            return []
        payload = {
            "model": self.identity.model,
            "query": {"text": query},
            "passages": [{"text": passage} for passage in passages],
            "truncate": "END",
        }
        try:
            with httpx.Client(timeout=self._timeout_seconds) as client:
                endpoint = (
                    f"{self._base_url}/v1/retrieval/"
                    f"{self.identity.model}/reranking"
                )
                response = client.post(
                    endpoint,
                    headers={
                        "Authorization": f"Bearer {self._api_key}",
                        "Accept": "application/json",
                        "Content-Type": "application/json",
                    },
                    json=payload,
                )
        except (httpx.TimeoutException, httpx.ConnectError, httpx.NetworkError) as exc:
            raise RerankerUnavailableError() from exc
        except httpx.HTTPError as exc:
            raise RerankerError() from exc

        retry_after: int | None = None
        headers = getattr(response, "headers", {})
        getter = getattr(headers, "get", None)
        raw_retry_after = getter("Retry-After") if callable(getter) else None
        if raw_retry_after:
            try:
                retry_after = max(0, int(float(raw_retry_after)))
            except ValueError:
                retry_after = None

        status_code = int(getattr(response, "status_code", 200))
        if status_code in {401, 403}:
            raise RerankerAuthenticationError()
        if status_code == 429:
            raise RerankerRateLimitError(retry_after_seconds=retry_after)
        if status_code >= 500:
            raise RerankerUnavailableError(retry_after_seconds=retry_after)
        if status_code < 200 or status_code >= 300:
            raise RerankerError()

        try:
            body: Any = response.json()
        except ValueError as exc:
            raise RerankerResponseError() from exc

        rankings = body.get("rankings") if isinstance(body, dict) else None
        if not isinstance(rankings, list) or len(rankings) != len(passages):
            raise RerankerResponseError()

        ordered: list[float | None] = [None] * len(passages)
        for item in rankings:
            if not isinstance(item, dict):
                raise RerankerResponseError()
            index = item.get("index")
            logit = item.get("logit")
            if not isinstance(index, int) or not 0 <= index < len(passages):
                raise RerankerResponseError()
            if ordered[index] is not None:
                raise RerankerResponseError()
            try:
                numeric = float(logit)
            except (TypeError, ValueError) as exc:
                raise RerankerResponseError() from exc
            if not math.isfinite(numeric):
                raise RerankerResponseError()
            ordered[index] = self._sigmoid(numeric)

        if any(score is None for score in ordered):
            raise RerankerResponseError()
        return validate_scores(
            [float(score) for score in ordered if score is not None],
            expected_count=len(passages),
        )
