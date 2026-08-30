"""Redis transport resilience tests for the DB-authoritative Agent queue."""

from __future__ import annotations

import uuid

from app.core.config import Settings
from app.workers import agent_queue


class FakeQueueRedis:
    def __init__(self) -> None:
        self.items: list[str] = []

    def lpos(self, key: str, value: str):
        del key
        try:
            return self.items.index(value)
        except ValueError:
            return None

    def rpush(self, key: str, value: str) -> int:
        del key
        self.items.append(value)
        return len(self.items)

    def blpop(self, key: str, timeout: int):
        del timeout
        if not self.items:
            return None
        return key, self.items.pop(0)

    def ping(self) -> bool:
        return True


def _settings() -> Settings:
    return Settings(
        jwt_secret_key="test-only-secret-key-do-not-use-in-production-1234567890",
        redis_url="redis://unused:6379/0",
        agent_queue_key="aqc:test:runs",
    )


def test_agent_enqueue_is_idempotent_for_pending_list_item(monkeypatch) -> None:
    client = FakeQueueRedis()
    monkeypatch.setattr(agent_queue, "_client", lambda _settings: client)
    run_id = uuid.uuid4()

    assert agent_queue.enqueue_agent_run(_settings(), run_id) is True
    assert agent_queue.enqueue_agent_run(_settings(), run_id) is False
    assert client.items == [str(run_id)]


def test_agent_run_can_be_reenqueued_after_transport_item_is_consumed(monkeypatch) -> None:
    client = FakeQueueRedis()
    monkeypatch.setattr(agent_queue, "_client", lambda _settings: client)
    settings = _settings()
    run_id = uuid.uuid4()

    assert agent_queue.enqueue_agent_run(settings, run_id) is True
    assert agent_queue.dequeue_agent_run(settings) == run_id
    assert client.items == []

    # If the worker crashes before changing the DB row from QUEUED to RUNNING,
    # reconciliation can safely place the DB-authoritative run back in Redis.
    assert agent_queue.enqueue_agent_run(settings, run_id) is True
    assert client.items == [str(run_id)]
