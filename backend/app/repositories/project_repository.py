"""Data access layer for the ``projects`` table."""

import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.project import Project, ProjectStatus


class ProjectRepository:
    """Encapsulates SQLAlchemy access to ``Project`` rows."""

    def __init__(self, db: Session) -> None:
        self._db = db

    def get_by_id(self, project_id: uuid.UUID) -> Project | None:
        return self._db.get(Project, project_id)

    def get_by_id_for_update(self, project_id: uuid.UUID) -> Project | None:
        """Load a project with a row lock on PostgreSQL.

        Mirrors `UserRepository.get_by_id_for_update`: `SELECT ... FOR
        UPDATE` on PostgreSQL blocks a second concurrent update/archive
        of the *same* project until the first transaction commits or
        rolls back, preventing a lost update. SQLite (used in isolated
        unit tests) does not support `FOR UPDATE` in the same way, so
        this is a plain read there — acceptable because SQLite tests
        never run concurrent transactions against the same row.
        """
        stmt = (
            select(Project)
            .where(Project.id == project_id)
            .execution_options(populate_existing=True)
        )
        if self._db.get_bind().dialect.name == "postgresql":
            stmt = stmt.with_for_update()
        return self._db.execute(stmt).scalar_one_or_none()

    def create(
        self,
        *,
        name: str,
        description: str | None,
        status: ProjectStatus,
        owner_id: uuid.UUID,
    ) -> Project:
        project = Project(
            name=name,
            description=description,
            status=status,
            owner_id=owner_id,
            knowledge_base_version=1,
        )
        self._db.add(project)
        self._db.flush()
        return project

    def flush(self, project: Project) -> Project:
        self._db.add(project)
        self._db.flush()
        return project

    def list_projects(
        self,
        *,
        page: int,
        page_size: int,
        owner_id: uuid.UUID | None,
        status: ProjectStatus | None,
        search: str | None,
    ) -> tuple[list[Project], int]:
        """Return a page of projects plus the total matching count.

        `owner_id=None` means "no owner restriction" (administrator
        view); callers needing a project-manager-scoped view pass
        their own id. `search` matches (case-insensitively) against
        name and description.
        """
        filters = []
        if owner_id is not None:
            filters.append(Project.owner_id == owner_id)
        if status is not None:
            filters.append(Project.status == status)
        if search:
            pattern = f"%{search.strip().lower()}%"
            filters.append(
                (func.lower(Project.name).like(pattern))
                | (func.lower(func.coalesce(Project.description, "")).like(pattern))
            )

        count_stmt = select(func.count()).select_from(Project)
        list_stmt = select(Project)
        for condition in filters:
            count_stmt = count_stmt.where(condition)
            list_stmt = list_stmt.where(condition)

        total = self._db.execute(count_stmt).scalar_one()
        list_stmt = (
            list_stmt.order_by(Project.created_at.desc(), Project.id.asc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        return list(self._db.execute(list_stmt).scalars().all()), total
