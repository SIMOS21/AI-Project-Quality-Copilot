"""Project-scoped response-similarity cache backed by ordinary Redis.

The cache deliberately avoids requiring Redis Stack/RediSearch so it works with
this project's existing ``redis:7-alpine`` service. Exact normalized questions
are resolved by key first. Near-duplicate questions are then compared with a
deterministic local token-hash vector over a bounded, TTL-limited set of entries.
This is intentionally a low-cost similarity cache, not the production semantic
retrieval embedder. The knowledge-base version and cache algorithm are part of
the namespace, which invalidates stale or incompatible answers automatically.
"""

from __future__ import annotations

import hashlib
import json
import math
import uuid
from dataclasses import asdict, dataclass
from typing import Any

import redis

from app.core.config import Settings
from app.core.logging import get_logger
from app.db.redis_client import get_redis_client
from app.embeddings.local_hash import LocalHashEmbeddingProvider

logger = get_logger(__name__)


@dataclass(frozen=True)
class CachedCitationSnapshot:
    chunk_id: str
    document_id: str
    document_version_id: str
    source_rank: int
    filename: str
    version_number: int
    chunk_index: int
    source_kind: str
    page_number: int | None
    sheet_name: str | None
    section_title: str | None
    quote: str
    score: float


@dataclass(frozen=True)
class SemanticCacheHit:
    answer: str
    citations: list[CachedCitationSnapshot]
    similarity: float
    original_question: str


def _normalize(value: str) -> str:
    return " ".join(value.casefold().split())


def _cosine(left: list[float], right: list[float]) -> float:
    if len(left) != len(right):
        return -1.0
    dot = sum(a * b for a, b in zip(left, right, strict=True))
    left_norm = math.sqrt(sum(value * value for value in left))
    right_norm = math.sqrt(sum(value * value for value in right))
    if left_norm == 0 or right_norm == 0:
        return -1.0
    return dot / (left_norm * right_norm)


class SemanticChatCache:
    # Public configuration retains the historical ``semantic_cache`` name for
    # backward compatibility. The implementation is a deterministic response
    # similarity cache; version the algorithm so old Redis entries can never be
    # reinterpreted after scoring changes.
    _dimensions = 256
    _algorithm = "local-token-hash-v2"

    def __init__(
        self,
        settings: Settings,
        client: redis.Redis | None = None,
    ) -> None:
        self._settings = settings
        self._client = client or get_redis_client()
        self._embedder = LocalHashEmbeddingProvider(
            model="chat-cache-local-hash-v1", dimensions=self._dimensions
        )

    def _namespace(
        self,
        *,
        project_id: uuid.UUID,
        knowledge_base_version: int,
        provider: str,
        model: str,
        scope: dict[str, Any],
    ) -> str:
        scope_json = json.dumps(scope, sort_keys=True, separators=(",", ":"), default=str)
        digest = hashlib.sha256(
            f"{self._algorithm}\0{provider}\0{model}\0{scope_json}".encode("utf-8")
        ).hexdigest()[:24]
        return f"aqc:chat-cache:{project_id}:kb{knowledge_base_version}:{digest}"

    def _handle_error(self, exc: Exception) -> None:
        if self._settings.chat_semantic_cache_fail_open:
            logger.warning("Semantic chat cache failed; continuing without cache")
            return
        raise exc

    def get(
        self,
        *,
        project_id: uuid.UUID,
        knowledge_base_version: int,
        provider: str,
        model: str,
        scope: dict[str, Any],
        question: str,
    ) -> SemanticCacheHit | None:
        if not self._settings.chat_semantic_cache_enabled:
            return None
        namespace = self._namespace(
            project_id=project_id,
            knowledge_base_version=knowledge_base_version,
            provider=provider,
            model=model,
            scope=scope,
        )
        index_key = f"{namespace}:entries"
        normalized = _normalize(question)
        question_hash = hashlib.sha256(normalized.encode("utf-8")).hexdigest()
        exact_key = f"{namespace}:{question_hash}"
        best: SemanticCacheHit | None = None
        stale_members: list[bytes | str] = []

        def decode_hit(raw_value: bytes | str, *, similarity: float) -> SemanticCacheHit:
            raw_text = raw_value.decode("utf-8") if isinstance(raw_value, bytes) else raw_value
            payload = json.loads(raw_text)
            citations = [
                CachedCitationSnapshot(**item) for item in payload.get("citations", [])
            ]
            if not citations:
                raise ValueError("cached grounded answer has no citations")
            return SemanticCacheHit(
                answer=str(payload["answer"]),
                citations=citations,
                similarity=similarity,
                original_question=str(payload.get("question", "")),
            )

        try:
            # Exact normalized repeats are the common case and should not scan
            # the bounded set or perform vector similarity work.
            exact_raw = self._client.get(exact_key)
            if exact_raw is not None:
                return decode_hit(exact_raw, similarity=1.0)

            query_vector = getattr(
                self._embedder, "embed_query", self._embedder.embed
            )([normalized])[0]
            members = list(self._client.smembers(index_key))[
                : self._settings.chat_semantic_cache_max_entries
            ]
            for member in members:
                raw = self._client.get(member)
                if raw is None:
                    stale_members.append(member)
                    continue
                raw_text = raw.decode("utf-8") if isinstance(raw, bytes) else raw
                payload = json.loads(raw_text)
                vector = [float(item) for item in payload.get("vector", [])]
                similarity = _cosine(query_vector, vector)
                if similarity < self._settings.chat_semantic_cache_similarity_threshold:
                    continue
                candidate = decode_hit(raw, similarity=similarity)
                if best is None or candidate.similarity > best.similarity:
                    best = candidate
            if stale_members:
                self._client.srem(index_key, *stale_members)
            return best
        except (redis.RedisError, ValueError, TypeError, KeyError, json.JSONDecodeError) as exc:
            self._handle_error(exc)
            return None

    def put(
        self,
        *,
        project_id: uuid.UUID,
        knowledge_base_version: int,
        provider: str,
        model: str,
        scope: dict[str, Any],
        question: str,
        answer: str,
        citations: list[CachedCitationSnapshot],
    ) -> None:
        if not self._settings.chat_semantic_cache_enabled or not citations:
            return
        namespace = self._namespace(
            project_id=project_id,
            knowledge_base_version=knowledge_base_version,
            provider=provider,
            model=model,
            scope=scope,
        )
        index_key = f"{namespace}:entries"
        normalized = _normalize(question)
        question_hash = hashlib.sha256(normalized.encode("utf-8")).hexdigest()
        entry_key = f"{namespace}:{question_hash}"
        vector = getattr(
            self._embedder, "embed_query", self._embedder.embed
        )([normalized])[0]
        payload = {
            "question": question,
            "answer": answer,
            "vector": vector,
            "citations": [asdict(citation) for citation in citations],
        }
        ttl = self._settings.chat_semantic_cache_ttl_seconds
        try:
            pipeline = self._client.pipeline(transaction=True)
            pipeline.setex(entry_key, ttl, json.dumps(payload, ensure_ascii=False))
            pipeline.sadd(index_key, entry_key)
            pipeline.expire(index_key, ttl + 60)
            pipeline.execute()
            count = int(self._client.scard(index_key))
            overflow = count - self._settings.chat_semantic_cache_max_entries
            for _ in range(max(0, overflow)):
                removed = self._client.spop(index_key)
                if removed:
                    self._client.delete(removed)
        except (redis.RedisError, ValueError, TypeError) as exc:
            self._handle_error(exc)
