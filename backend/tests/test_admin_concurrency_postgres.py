"""Optional PostgreSQL integration test for concurrent admin mutations.

Set TEST_POSTGRES_DATABASE_URL to a dedicated disposable PostgreSQL database.
The test recreates the users table and must never target shared data.
"""

import os
import threading
import uuid

import pytest
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session, sessionmaker

from app.core.security import hash_password
from app.db.base import Base
from app.models.user import User, UserRole
from app.services.user_service import (
    AdministratorAuthorizationChangedError,
    LastActiveAdministratorError,
    change_role,
)

pytestmark = pytest.mark.postgres_integration


def test_concurrent_admin_demotions_keep_one_active_administrator() -> None:
    url = os.getenv("TEST_POSTGRES_DATABASE_URL")
    if not url:
        pytest.skip("TEST_POSTGRES_DATABASE_URL is not configured")

    engine = create_engine(url, pool_pre_ping=True, future=True)
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    session_factory = sessionmaker(bind=engine, expire_on_commit=False, future=True)

    with session_factory() as db:
        admin_a = User(
            full_name="Admin A",
            email="concurrent-a@example.com",
            password_hash=hash_password("StrongPassword123"),
            role=UserRole.ADMINISTRATOR,
            is_active=True,
        )
        admin_b = User(
            full_name="Admin B",
            email="concurrent-b@example.com",
            password_hash=hash_password("StrongPassword123"),
            role=UserRole.ADMINISTRATOR,
            is_active=True,
        )
        db.add_all([admin_a, admin_b])
        db.commit()
        ids = (admin_a.id, admin_b.id)

    barrier = threading.Barrier(2)
    outcomes: list[str] = []

    def demote(actor_id: uuid.UUID, target_id: uuid.UUID) -> None:
        with session_factory() as db:
            actor = db.get(User, actor_id)
            assert actor is not None
            barrier.wait()
            try:
                change_role(
                    db,
                    actor=actor,
                    target_user_id=target_id,
                    new_role=UserRole.PROJECT_MEMBER,
                )
                outcomes.append("success")
            except (AdministratorAuthorizationChangedError, LastActiveAdministratorError):
                outcomes.append("blocked")

    threads = [
        threading.Thread(target=demote, args=(ids[0], ids[1])),
        threading.Thread(target=demote, args=(ids[1], ids[0])),
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=15)

    with Session(engine) as db:
        active_admins = db.execute(
            select(func.count())
            .select_from(User)
            .where(User.role == UserRole.ADMINISTRATOR, User.is_active.is_(True))
        ).scalar_one()

    assert sorted(outcomes) == ["blocked", "success"]
    assert active_admins == 1
    Base.metadata.drop_all(engine)
    engine.dispose()
