"""Deterministic token-overlap reranker for development and tests."""

from __future__ import annotations

import re

from app.reranking.base import Reranker, RerankerIdentity

_TOKEN_RE = re.compile(r"\w+", flags=re.UNICODE)


def _tokens(value: str) -> list[str]:
    return [token.casefold() for token in _TOKEN_RE.findall(value) if len(token) > 1]


class LocalOverlapReranker(Reranker):
    """Simple deterministic reranker requiring no model or external service."""

    def __init__(self, *, model: str = "local-overlap-v1") -> None:
        self._identity = RerankerIdentity(provider="local_overlap", model=model)

    @property
    def identity(self) -> RerankerIdentity:
        return self._identity

    def score(self, query: str, passages: list[str]) -> list[float]:
        query_tokens = _tokens(query)
        query_set = set(query_tokens)
        if not query_set:
            return [0.0 for _ in passages]

        phrase = " ".join(query_tokens)
        output: list[float] = []
        for passage in passages:
            passage_tokens = _tokens(passage)
            passage_set = set(passage_tokens)
            overlap = len(query_set & passage_set) / len(query_set)
            phrase_bonus = 0.15 if phrase and phrase in " ".join(passage_tokens) else 0.0
            output.append(min(1.0, overlap + phrase_bonus))
        return output
