"""Redis-backed LLM runtime controls without a real Redis server."""

from __future__ import annotations

import uuid

import pytest

from app.core.config import Settings
from app.llm.quota import ChatQuotaExceededError, ChatQuotaManager
from app.llm.semantic_cache import CachedCitationSnapshot, SemanticChatCache


class FakePipeline:
    def __init__(self, client: "FakeRedis") -> None:
        self.client = client
        self.operations: list[tuple[str, tuple]] = []

    def incr(self, key: str) -> "FakePipeline":
        self.operations.append(("incr", (key,)))
        return self

    def incrby(self, key: str, amount: int) -> "FakePipeline":
        self.operations.append(("incrby", (key, amount)))
        return self

    def expire(self, key: str, seconds: int) -> "FakePipeline":
        self.operations.append(("expire", (key, seconds)))
        return self

    def setex(self, key: str, seconds: int, value: str) -> "FakePipeline":
        self.operations.append(("setex", (key, seconds, value)))
        return self

    def sadd(self, key: str, value: str) -> "FakePipeline":
        self.operations.append(("sadd", (key, value)))
        return self

    def execute(self) -> list[object]:
        values: list[object] = []
        for name, arguments in self.operations:
            values.append(getattr(self.client, name)(*arguments))
        return values


class FakeRedis:
    def __init__(self) -> None:
        self.values: dict[str, object] = {}
        self.sets: dict[str, set[str]] = {}

    def pipeline(self, transaction: bool = True) -> FakePipeline:
        return FakePipeline(self)

    def get(self, key: str) -> object | None:
        return self.values.get(key)

    def setex(self, key: str, seconds: int, value: str) -> bool:
        self.values[key] = value
        return True

    def sadd(self, key: str, value: str) -> int:
        before = len(self.sets.setdefault(key, set()))
        self.sets[key].add(value)
        return int(len(self.sets[key]) > before)

    def smembers(self, key: str) -> set[str]:
        return set(self.sets.get(key, set()))

    def srem(self, key: str, *values: str) -> int:
        removed = 0
        for value in values:
            if value in self.sets.get(key, set()):
                self.sets[key].remove(value)
                removed += 1
        return removed

    def scard(self, key: str) -> int:
        return len(self.sets.get(key, set()))

    def spop(self, key: str) -> str | None:
        values = self.sets.get(key, set())
        return values.pop() if values else None

    def delete(self, key: str) -> int:
        existed = key in self.values
        self.values.pop(key, None)
        return int(existed)

    def expire(self, key: str, seconds: int) -> bool:
        return True

    def incr(self, key: str) -> int:
        value = int(self.values.get(key, 0)) + 1
        self.values[key] = value
        return value

    def incrby(self, key: str, amount: int) -> int:
        value = int(self.values.get(key, 0)) + amount
        self.values[key] = value
        return value


def settings(**overrides: object) -> Settings:
    return Settings(
        jwt_secret_key="test-only-secret-key-do-not-use-in-production-1234567890",
        **overrides,
    )


def test_semantic_cache_is_scoped_by_knowledge_base_version() -> None:
    client = FakeRedis()
    config = settings(
        chat_semantic_cache_enabled=True,
        chat_semantic_cache_similarity_threshold=0.99,
    )
    cache = SemanticChatCache(config, client=client)  # type: ignore[arg-type]
    project_id = uuid.uuid4()
    citation = CachedCitationSnapshot(
        chunk_id=str(uuid.uuid4()),
        document_id=str(uuid.uuid4()),
        document_version_id=str(uuid.uuid4()),
        source_rank=1,
        filename="audit.txt",
        version_number=1,
        chunk_index=0,
        source_kind="text",
        page_number=None,
        sheet_name=None,
        section_title=None,
        quote="Alice owns the action.",
        score=0.9,
    )
    scope = {"mode": "hybrid", "history": "empty"}
    cache.put(
        project_id=project_id,
        knowledge_base_version=1,
        provider="openrouter",
        model="model",
        scope=scope,
        question="Who owns the action?",
        answer="Alice owns the action. [S1]",
        citations=[citation],
    )
    hit = cache.get(
        project_id=project_id,
        knowledge_base_version=1,
        provider="openrouter",
        model="model",
        scope=scope,
        question="Who owns the action?",
    )
    assert hit is not None
    assert hit.answer.endswith("[S1]")

    stale = cache.get(
        project_id=project_id,
        knowledge_base_version=2,
        provider="openrouter",
        model="model",
        scope=scope,
        question="Who owns the action?",
    )
    assert stale is None


def test_response_cache_exact_repeat_returns_exact_hit() -> None:
    client = FakeRedis()
    config = settings(
        chat_semantic_cache_enabled=True,
        chat_semantic_cache_similarity_threshold=0.9999,
    )
    cache = SemanticChatCache(config, client=client)  # type: ignore[arg-type]
    project_id = uuid.uuid4()
    citation = CachedCitationSnapshot(
        chunk_id=str(uuid.uuid4()),
        document_id=str(uuid.uuid4()),
        document_version_id=str(uuid.uuid4()),
        source_rank=1,
        filename="audit.txt",
        version_number=1,
        chunk_index=0,
        source_kind="text",
        page_number=2,
        sheet_name=None,
        section_title="Planning",
        quote="The milestone was delayed.",
        score=0.9,
    )
    scope = {"mode": "hybrid", "history": "empty"}
    cache.put(
        project_id=project_id,
        knowledge_base_version=3,
        provider="nvidia_nim",
        model="model",
        scope=scope,
        question="  What   was DELAYED? ",
        answer="The milestone was delayed. [S1]",
        citations=[citation],
    )

    hit = cache.get(
        project_id=project_id,
        knowledge_base_version=3,
        provider="nvidia_nim",
        model="model",
        scope=scope,
        question="what was delayed?",
    )

    assert hit is not None
    assert hit.similarity == 1.0
    assert hit.original_question == "  What   was DELAYED? "


def test_chat_quota_rejects_third_request_in_hour() -> None:
    client = FakeRedis()
    config = settings(
        chat_quota_enabled=True,
        chat_quota_requests_per_hour=2,
        chat_quota_tokens_per_day=1000,
        chat_quota_fail_open=False,
    )
    quota = ChatQuotaManager(config, client=client)  # type: ignore[arg-type]
    actor_id = uuid.uuid4()
    project_id = uuid.uuid4()
    quota.check_request(actor_id=actor_id, project_id=project_id)
    quota.check_request(actor_id=actor_id, project_id=project_id)
    with pytest.raises(ChatQuotaExceededError):
        quota.check_request(actor_id=actor_id, project_id=project_id)
