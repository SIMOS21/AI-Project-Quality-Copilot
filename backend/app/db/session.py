"""SQLAlchemy engine and session factory.

This module only prepares the database access foundation for future
tasks (project/document models, repositories). Engine creation is lazy:
`create_engine` does not open a connection until it is actually used, so
importing this module does not require a live database.
"""

from collections.abc import Generator

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings

settings = get_settings()

engine = create_engine(settings.database_url, pool_pre_ping=True, future=True)

SessionLocal = sessionmaker(bind=engine, autocommit=False, autoflush=False, future=True)


def get_db() -> Generator[Session, None, None]:
    """FastAPI dependency yielding a database session.

    Not used by any route in Task 001. Provided so later tasks (project
    and document management) can depend on it without redesigning the
    database layer.
    """
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
