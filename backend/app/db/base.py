"""Shared SQLAlchemy declarative base.

All ORM models must inherit from this single `Base` so Alembic and the
application share one source of truth for table metadata.
"""

from datetime import UTC, datetime

from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    """Base class for all ORM models."""


def utcnow() -> datetime:
    """Return the current time as a timezone-aware UTC datetime.

    Shared by every model that needs a Python-side default for a
    timestamp column, so there is exactly one definition to import
    rather than one per model module.
    """
    return datetime.now(UTC)
