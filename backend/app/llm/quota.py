"""Redis-backed fixed-window chat quotas with safe fail-open support."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import redis

from app.core.config import Settings
from app.core.logging import get_logger
from app.db.redis_client import get_redis_client

logger = get_logger(__name__)


class ChatQuotaExceededError(Exception):
    code = "CHAT_QUOTA_EXCEEDED"
    safe_message = "The chat usage quota has been reached."

    def __init__(self, retry_after_seconds: int) -> None:
        super().__init__(self.safe_message)
        self.retry_after_seconds = max(1, retry_after_seconds)


def _seconds_until(value: datetime) -> int:
    return max(1, int((value - datetime.now(UTC)).total_seconds()))


class ChatQuotaManager:
    def __init__(
        self,
        settings: Settings,
        client: redis.Redis | None = None,
    ) -> None:
        self._settings = settings
        self._client = client or get_redis_client()

    def _handle_redis_error(self, exc: Exception) -> None:
        if self._settings.chat_quota_fail_open:
            logger.warning("Chat quota Redis operation failed; continuing fail-open")
            return
        raise exc

    def check_request(self, *, actor_id: uuid.UUID, project_id: uuid.UUID) -> None:
        if not self._settings.chat_quota_enabled:
            return
        now = datetime.now(UTC)
        hour_start = now.replace(minute=0, second=0, microsecond=0)
        next_hour = hour_start + timedelta(hours=1)
        day_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
        next_day = day_start + timedelta(days=1)
        request_key = (
            f"aqc:quota:requests:{actor_id}:{project_id}:{hour_start:%Y%m%d%H}"
        )
        token_key = f"aqc:quota:tokens:{actor_id}:{project_id}:{day_start:%Y%m%d}"
        try:
            token_value = self._client.get(token_key)
            used_tokens = int(token_value or 0)
            if used_tokens >= self._settings.chat_quota_tokens_per_day:
                raise ChatQuotaExceededError(_seconds_until(next_day))

            pipeline = self._client.pipeline(transaction=True)
            pipeline.incr(request_key)
            pipeline.expire(request_key, _seconds_until(next_hour) + 60)
            count, _ = pipeline.execute()
            if int(count) > self._settings.chat_quota_requests_per_hour:
                raise ChatQuotaExceededError(_seconds_until(next_hour))
        except ChatQuotaExceededError:
            raise
        except (redis.RedisError, ValueError, TypeError) as exc:
            self._handle_redis_error(exc)

    def record_tokens(
        self,
        *,
        actor_id: uuid.UUID,
        project_id: uuid.UUID,
        total_tokens: int | None,
    ) -> None:
        if not self._settings.chat_quota_enabled or not total_tokens:
            return
        now = datetime.now(UTC)
        day_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
        next_day = day_start + timedelta(days=1)
        token_key = f"aqc:quota:tokens:{actor_id}:{project_id}:{day_start:%Y%m%d}"
        try:
            pipeline = self._client.pipeline(transaction=True)
            pipeline.incrby(token_key, max(0, int(total_tokens)))
            pipeline.expire(token_key, _seconds_until(next_day) + 60)
            pipeline.execute()
        except (redis.RedisError, ValueError, TypeError) as exc:
            self._handle_redis_error(exc)
