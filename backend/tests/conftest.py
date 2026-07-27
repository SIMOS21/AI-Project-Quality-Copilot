"""Shared pytest fixtures for the backend test suite."""

import os

# Must be set before any `app.*` module is imported: Settings() has no
# default for jwt_secret_key by design (the app must refuse to start
# without an explicit secret). This is a test-only placeholder value,
# never used outside the test suite.
os.environ.setdefault("JWT_SECRET_KEY", "test-only-secret-key-do-not-use-in-production-1234567890")

from collections.abc import Callable, Generator  # noqa: E402
from unittest.mock import MagicMock  # noqa: E402

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine  # noqa: E402
from sqlalchemy.orm import Session, sessionmaker  # noqa: E402
from sqlalchemy.pool import StaticPool  # noqa: E402

from app.core.security import hash_password  # noqa: E402
from app.db.base import Base  # noqa: E402
from app.db.session import get_db  # noqa: E402
from app.main import app  # noqa: E402
from app.models.user import User, UserRole  # noqa: E402


@pytest.fixture
def client() -> TestClient:
    """Return a FastAPI TestClient bound to the application."""
    return TestClient(app)


@pytest.fixture
def mock_db_session() -> MagicMock:
    """Return a MagicMock standing in for a SQLAlchemy Session.

    Used by health-check tests, which only need to control whether
    `db.execute(...)` succeeds or raises.
    """
    return MagicMock()


@pytest.fixture
def override_db(mock_db_session: MagicMock) -> Generator[MagicMock, None, None]:
    """Override the get_db dependency with a mocked session for the test."""

    def _get_db() -> Generator[MagicMock, None, None]:
        yield mock_db_session

    app.dependency_overrides[get_db] = _get_db
    yield mock_db_session
    app.dependency_overrides.pop(get_db, None)


@pytest.fixture
def db_session() -> Generator[Session, None, None]:
    """A real, isolated SQLite-backed session with the schema created.

    Overrides `get_db` for the duration of the test so routes exercise
    real repositories, password hashing, and JWT handling against this
    session. No PostgreSQL or Redis server is required. A dedicated
    in-memory database is created per test and torn down afterward, so
    tests never see each other's data.
    """
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
        future=True,
    )
    Base.metadata.create_all(engine)
    testing_session_local = sessionmaker(
        bind=engine, autocommit=False, autoflush=False, future=True
    )

    def _override_get_db() -> Generator[Session, None, None]:
        db = testing_session_local()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = _override_get_db

    session = testing_session_local()
    try:
        yield session
    finally:
        session.close()
        app.dependency_overrides.pop(get_db, None)
        Base.metadata.drop_all(engine)
        engine.dispose()


@pytest.fixture
def make_user(db_session: Session) -> Callable[..., tuple[User, str]]:
    """Factory fixture: create a user directly in the test database.

    Returns (user, plaintext_password) so callers can immediately log
    in as the created user. Bypasses the API so tests can set up
    fixtures (e.g. a pre-existing administrator) without depending on
    the registration endpoint, which always forces role=project_member.
    """

    def _make_user(
        *,
        email: str = "user@example.com",
        password: str = "StrongPassword123",
        full_name: str = "Test User",
        role: UserRole = UserRole.PROJECT_MEMBER,
        is_active: bool = True,
    ) -> tuple[User, str]:
        user = User(
            full_name=full_name,
            email=email.strip().lower(),
            password_hash=hash_password(password),
            role=role,
            is_active=is_active,
        )
        db_session.add(user)
        db_session.commit()
        db_session.refresh(user)
        return user, password

    return _make_user
