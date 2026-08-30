"""Project management business logic.

Transaction handling: the service controls every commit and rollback.
`ProjectRepository` methods only ever `flush()` (never commit
independently), so a service function that touches the repository more
than once still runs as a single atomic transaction. Every mutating
function wraps its work in `try/except Exception: db.rollback(); raise`
so a failure midway (e.g. a constraint violation) never leaves a
partial change committed.

Lost-update prevention: `update_project` and `archive_project` load
the target row through `ProjectRepository.get_by_id_for_update`, which
issues `SELECT ... FOR UPDATE` on PostgreSQL. A second concurrent
request touching the same project blocks until the first transaction
finishes, then reads the fresh post-update state — so two concurrent
PATCH (or PATCH + archive) requests against the same project cannot
silently overwrite one another. `create_project` and `list_projects`
never need this: creation only ever inserts a brand-new row, and a
list read has nothing to lose an update against.
"""

import uuid

from sqlalchemy.orm import Session

from app.models.project import Project, ProjectStatus
from app.models.user import User, UserRole
from app.repositories.project_repository import ProjectRepository


class ProjectNotFoundError(Exception):
    """Raised when a project does not exist, or is not visible to the actor.

    Deliberately the same exception either way — the route always
    maps this to 404, never revealing whether an inaccessible id
    belongs to someone else's project or doesn't exist at all.
    """


class ProjectArchivedError(Exception):
    """Raised when attempting to update an archived project."""


def _can_access(actor: User, project: Project) -> bool:
    """An administrator can access any project; anyone else only their own."""
    return actor.role == UserRole.ADMINISTRATOR or project.owner_id == actor.id


def create_project(
    db: Session,
    *,
    actor: User,
    name: str,
    description: str | None,
    status: ProjectStatus,
) -> Project:
    """Create a project owned by `actor`.

    The route-level RBAC dependency already restricts this to
    administrators and project managers; `owner_id` always comes from
    the authenticated actor and can never be supplied by the caller
    (the request schema has no such field).
    """
    try:
        repo = ProjectRepository(db)
        project = repo.create(name=name, description=description, status=status, owner_id=actor.id)
        db.commit()
        db.refresh(project)
        return project
    except Exception:
        db.rollback()
        raise


def list_projects(
    db: Session,
    *,
    actor: User,
    page: int,
    page_size: int,
    status: ProjectStatus | None,
    search: str | None,
) -> tuple[list[Project], int]:
    """List projects visible to `actor`.

    Administrators see every project; project managers see only
    projects they own; every other role sees an empty list. Returning
    an empty list (HTTP 200) rather than a 403 is deliberate: this
    endpoint is open to any authenticated user, and "you have no
    accessible projects" is not an authorization failure.
    """
    if actor.role == UserRole.ADMINISTRATOR:
        owner_filter = None
    elif actor.role == UserRole.PROJECT_MANAGER:
        owner_filter = actor.id
    else:
        return [], 0

    repo = ProjectRepository(db)
    return repo.list_projects(
        page=page, page_size=page_size, owner_id=owner_filter, status=status, search=search
    )


def get_project(db: Session, *, actor: User, project_id: uuid.UUID) -> Project:
    """Fetch a single project, raising ProjectNotFoundError if inaccessible."""
    repo = ProjectRepository(db)
    project = repo.get_by_id(project_id)
    if project is None or not _can_access(actor, project):
        raise ProjectNotFoundError()
    return project


def update_project(
    db: Session,
    *,
    actor: User,
    project_id: uuid.UUID,
    name: str | None,
    description: str | None,
    status: ProjectStatus | None,
    fields_provided: set[str],
) -> Project:
    """Update a project's name, description, and/or status.

    `fields_provided` (the request schema's `model_fields_set`) is
    what lets an explicit `description: null` clear the description
    while an omitted `name` is left untouched. `owner_id` and
    `knowledge_base_version` are never touched here — the update
    schema has no such fields.
    """
    try:
        repo = ProjectRepository(db)
        project = repo.get_by_id_for_update(project_id)
        if project is None or not _can_access(actor, project):
            raise ProjectNotFoundError()
        if project.status == ProjectStatus.ARCHIVED:
            raise ProjectArchivedError()

        if "name" in fields_provided and name is not None:
            project.name = name
        if "description" in fields_provided:
            project.description = description
        if "status" in fields_provided and status is not None:
            project.status = status

        repo.flush(project)
        db.commit()
        db.refresh(project)
        return project
    except Exception:
        db.rollback()
        raise


def archive_project(db: Session, *, actor: User, project_id: uuid.UUID) -> Project:
    """Archive (soft-delete) a project. Idempotent; the row is never deleted.

    Archiving an already-archived project is a no-op beyond the
    accessibility check — `updated_at` is only bumped on an actual
    draft/active -> archived transition, not on every repeated call.
    """
    try:
        repo = ProjectRepository(db)
        project = repo.get_by_id_for_update(project_id)
        if project is None or not _can_access(actor, project):
            raise ProjectNotFoundError()

        if project.status != ProjectStatus.ARCHIVED:
            project.status = ProjectStatus.ARCHIVED
            repo.flush(project)

        db.commit()
        db.refresh(project)
        return project
    except Exception:
        db.rollback()
        raise
