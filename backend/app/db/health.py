"""Database dependency health check."""

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.logging import get_logger

logger = get_logger(__name__)


def check_database(db: Session) -> bool:
    """Run a lightweight query to confirm PostgreSQL is reachable.

    Returns False rather than raising so the caller can build a safe,
    generic error response. Any failure (driver errors, network errors,
    or anything else) is caught deliberately broadly here because a
    dependency check must never let an internal exception propagate to
    the client. The full exception is logged server-side only.
    """
    try:
        db.execute(text("SELECT 1"))
        return True
    except Exception:
        logger.exception("Database health check failed")
        return False
