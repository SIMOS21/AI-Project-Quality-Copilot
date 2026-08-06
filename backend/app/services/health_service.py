"""Orchestrates dependency health checks for the health endpoint."""

from dataclasses import dataclass

from sqlalchemy.orm import Session

from app.core.logging import get_logger
from app.db.health import check_database
from app.db.redis_client import get_redis_client

logger = get_logger(__name__)


@dataclass(frozen=True)
class DependencyStatus:
    """Result of checking each required backing service."""

    database_ok: bool
    redis_ok: bool

    @property
    def all_ok(self) -> bool:
        return self.database_ok and self.redis_ok


def check_redis() -> bool:
    """Ping Redis to confirm it is reachable.

    Returns False rather than raising. Caught deliberately broadly for
    the same reason as `check_database`: a dependency check must never
    let an internal exception propagate to the client. The full
    exception is logged server-side only.
    """
    try:
        client = get_redis_client()
        return bool(client.ping())
    except Exception:
        logger.exception("Redis health check failed")
        return False


def get_dependency_status(db: Session) -> DependencyStatus:
    """Check all backing services required for the health endpoint."""
    return DependencyStatus(
        database_ok=check_database(db),
        redis_ok=check_redis(),
    )
