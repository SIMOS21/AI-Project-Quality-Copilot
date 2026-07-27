"""Redis client factory.

`redis.Redis.from_url` builds a connection pool lazily; no socket is
opened until the first command is issued. Importing this module never
connects to Redis.
"""

import redis

from app.core.config import get_settings


def get_redis_client() -> redis.Redis:
    """Return a Redis client configured from application settings."""
    settings = get_settings()
    return redis.Redis.from_url(
        settings.redis_url,
        socket_connect_timeout=2,
        socket_timeout=2,
    )
