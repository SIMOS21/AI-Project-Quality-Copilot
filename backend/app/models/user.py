"""User model and role enum.

Design notes:

- `id`, `created_at`, and `updated_at` all use Python-side defaults
  (`uuid.uuid4`, `datetime.now(timezone.utc)`) rather than
  database-generated values. This keeps behavior identical across
  PostgreSQL and the SQLite database used in isolated unit tests,
  satisfying the requirement that model types must not prevent
  SQLite-based testing.
- `role` is stored as a plain `String` with an explicit `CheckConstraint`
  (see the Alembic migration) rather than a native PostgreSQL ENUM
  type, for the same cross-database reason and to keep the downgrade
  migration simple (dropping the table is enough; there is no separate
  ENUM type to drop).
"""

import enum
import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, String
from sqlalchemy import Enum as SAEnum
from sqlalchemy import Uuid as SAUuid
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, utcnow


class UserRole(enum.StrEnum):
    """Supported user roles."""

    ADMINISTRATOR = "administrator"
    PROJECT_MANAGER = "project_manager"
    QUALITY_MANAGER = "quality_manager"
    PROJECT_MEMBER = "project_member"


class User(Base):
    """A registered platform user."""

    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(
        SAUuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    full_name: Mapped[str] = mapped_column(String(150), nullable=False)
    email: Mapped[str] = mapped_column(String(255), nullable=False, unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[UserRole] = mapped_column(
        SAEnum(
            UserRole,
            name="user_role",
            native_enum=False,
            length=30,
            validate_strings=True,
            # Without this, SQLAlchemy stores each enum member's NAME
            # ("ADMINISTRATOR") rather than its VALUE ("administrator"),
            # which would silently disagree with the lowercase values
            # in the Alembic migration's hand-written CHECK constraint.
            values_callable=lambda enum_cls: [member.value for member in enum_cls],
        ),
        nullable=False,
        default=UserRole.PROJECT_MEMBER,
    )
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utcnow,
        onupdate=utcnow,
    )

    def __repr__(self) -> str:  # pragma: no cover - debugging aid only
        return f"User(id={self.id!r}, email={self.email!r}, role={self.role!r})"
