"""Redis-backed queue helpers for controlled Agent missions."""

from __future__ import annotations

import uuid
from functools import lru_cache

from redis import Redis
from redis.exceptions import RedisError

from app.core.config import Settings


class AgentQueueError(RuntimeError):
    """Raised when the Agent dispatch queue is unavailable."""


@lru_cache(maxsize=8)
def _client_for(redis_url: str, poll_seconds: int) -> Redis:
    return Redis.from_url(
        redis_url,
        decode_responses=True,
        socket_connect_timeout=3,
        socket_timeout=max(3, poll_seconds + 2),
        health_check_interval=30,
    )


def _client(settings: Settings) -> Redis:
    return _client_for(settings.redis_url, settings.agent_worker_poll_seconds)


def enqueue_agent_run(settings: Settings, run_id: uuid.UUID) -> None:
    try:
        _client(settings).rpush(settings.agent_queue_key, str(run_id))
    except RedisError as exc:  # pragma: no cover - exercised in deployment
        raise AgentQueueError("Agent queue is unavailable.") from exc


def dequeue_agent_run(settings: Settings) -> uuid.UUID | None:
    try:
        item = _client(settings).blpop(
            settings.agent_queue_key,
            timeout=settings.agent_worker_poll_seconds,
        )
    except RedisError as exc:  # pragma: no cover - exercised in deployment
        raise AgentQueueError("Agent queue is unavailable.") from exc
    if not item:
        return None
    _, value = item
    try:
        return uuid.UUID(value)
    except (TypeError, ValueError) as exc:
        raise AgentQueueError("Agent queue contained an invalid run identifier.") from exc


def queue_is_ready(settings: Settings) -> bool:
    try:
        return bool(_client(settings).ping())
    except RedisError:
        return False
