"""NVIDIA NeMo Retriever NIM /v1/ranking adapter."""

from __future__ import annotations

import math
from typing import Any

import httpx

from app.reranking.base import (
    Reranker,
    RerankerConfigurationError,
    RerankerError,
    RerankerIdentity,
    RerankerResponseError,
    validate_scores,
)


class NvidiaNimReranker(Reranker):
    """Call an OpenAI-compatible NVIDIA ranking endpoint.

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
                response = client.post(
                    f"{self._base_url}/v1/ranking",
                    headers={
                        "Authorization": f"Bearer {self._api_key}",
                        "Accept": "application/json",
                        "Content-Type": "application/json",
                    },
                    json=payload,
                )
                response.raise_for_status()
                body: Any = response.json()
        except (httpx.HTTPError, ValueError) as exc:
            raise RerankerError() from exc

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
