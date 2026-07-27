"""Project model and status enum.

Design notes (mirrors `app.models.user` for consistency):

- `id` and `created_at`/`updated_at` use Python-side defaults
  (`uuid.uuid4`, the shared `utcnow()`) rather than database-generated
  values, so behavior is identical on PostgreSQL and the SQLite
  database used in isolated unit tests.
- `status` is stored as a plain `String` with an explicit
  `CheckConstraint` (see the Alembic migration) rather than a native
  PostgreSQL ENUM type, for the same cross-database reason and to keep
  the downgrade migration simple.
"""

import enum
import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy import Enum as SAEnum
from sqlalchemy import Uuid as SAUuid
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, utcnow


class ProjectStatus(enum.StrEnum):
    """Supported project statuses."""

    DRAFT = "draft"
    ACTIVE = "active"
    ARCHIVED = "archived"


class Project(Base):
    """A project whose documentation is evaluated for quality compliance."""

    __tablename__ = "projects"
    __table_args__ = (
        CheckConstraint("knowledge_base_version >= 1", name="ck_projects_kb_version_positive"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        SAUuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[ProjectStatus] = mapped_column(
        SAEnum(
            ProjectStatus,
            name="project_status",
            native_enum=False,
            length=20,
            validate_strings=True,
            # See app.models.user.User.role for why this is required:
            # without it, SQLAlchemy stores the enum member's NAME
            # rather than its VALUE, which would disagree with the
            # lowercase values in the Alembic migration's CHECK
            # constraint.
            values_callable=lambda enum_cls: [member.value for member in enum_cls],
        ),
        nullable=False,
        default=ProjectStatus.DRAFT,
        index=True,
    )
    owner_id: Mapped[uuid.UUID] = mapped_column(
        SAUuid(as_uuid=True),
        ForeignKey("users.id", name="fk_projects_owner_id_users"),
        nullable=False,
        index=True,
    )
    knowledge_base_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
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
        return f"Project(id={self.id!r}, name={self.name!r}, status={self.status!r})"
