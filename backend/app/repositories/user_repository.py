"""Data access layer for the ``users`` table."""

import uuid

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.models.user import User, UserRole

# Shared by every administrator role/status mutation. PostgreSQL advisory
# transaction locks serialize these operations across all application instances.
_ADMIN_MUTATION_LOCK_ID = 7_204_661_318_247_001


class UserRepository:
    """Encapsulates SQLAlchemy access to ``User`` rows."""

    def __init__(self, db: Session) -> None:
        self._db = db

    def get_by_id(self, user_id: uuid.UUID) -> User | None:
        return self._db.get(User, user_id)

    def get_by_id_for_update(self, user_id: uuid.UUID) -> User | None:
        stmt = select(User).where(User.id == user_id).execution_options(populate_existing=True)
        if self._db.get_bind().dialect.name == "postgresql":
            stmt = stmt.with_for_update()
        return self._db.execute(stmt).scalar_one_or_none()

    def acquire_administrator_mutation_lock(self) -> None:
        """Serialize administrator role/status changes in PostgreSQL.

        SQLite unit tests intentionally use a no-op because SQLite does not
        implement PostgreSQL advisory locks. PostgreSQL behavior is covered by
        an optional integration test.
        """
        if self._db.get_bind().dialect.name == "postgresql":
            self._db.execute(
                text("SELECT pg_advisory_xact_lock(:lock_id)"),
                {"lock_id": _ADMIN_MUTATION_LOCK_ID},
            )

    def get_by_email(self, email: str) -> User | None:
        stmt = select(User).where(User.email == email)
        return self._db.execute(stmt).scalar_one_or_none()

    def create(
        self,
        *,
        full_name: str,
        email: str,
        password_hash: str,
        role: UserRole,
        is_active: bool = True,
    ) -> User:
        user = User(
            full_name=full_name,
            email=email,
            password_hash=password_hash,
            role=role,
            is_active=is_active,
        )
        self._db.add(user)
        self._db.commit()
        self._db.refresh(user)
        return user

    def flush(self, user: User) -> User:
        self._db.add(user)
        self._db.flush()
        return user

    def list_users(
        self,
        *,
        page: int,
        page_size: int,
        role: UserRole | None = None,
        is_active: bool | None = None,
        search: str | None = None,
    ) -> tuple[list[User], int]:
        filters = []
        if role is not None:
            filters.append(User.role == role)
        if is_active is not None:
            filters.append(User.is_active.is_(is_active))
        if search:
            pattern = f"%{search.strip().lower()}%"
            filters.append(
                (func.lower(User.email).like(pattern)) | (func.lower(User.full_name).like(pattern))
            )

        count_stmt = select(func.count()).select_from(User)
        list_stmt = select(User)
        for condition in filters:
            count_stmt = count_stmt.where(condition)
            list_stmt = list_stmt.where(condition)

        total = self._db.execute(count_stmt).scalar_one()
        list_stmt = (
            list_stmt.order_by(User.created_at.asc(), User.id.asc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        return list(self._db.execute(list_stmt).scalars().all()), total

    def count_active_administrators(self) -> int:
        stmt = (
            select(func.count())
            .select_from(User)
            .where(User.role == UserRole.ADMINISTRATOR, User.is_active.is_(True))
        )
        return self._db.execute(stmt).scalar_one()
