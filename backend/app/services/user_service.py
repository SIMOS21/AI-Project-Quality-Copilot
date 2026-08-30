"""Administrator user-management business logic."""

import uuid

from sqlalchemy.orm import Session

from app.models.user import User, UserRole
from app.repositories.user_repository import UserRepository


class UserNotFoundError(Exception):
    """Raised when a target user id does not exist."""


class CannotModifySelfError(Exception):
    """Raised for prohibited administrator self-modification."""


class LastActiveAdministratorError(Exception):
    """Raised when an action would remove the final active administrator."""


class AdministratorAuthorizationChangedError(Exception):
    """Raised when the acting user lost administrator access mid-request."""


def list_users(
    db: Session,
    *,
    page: int,
    page_size: int,
    role: UserRole | None,
    is_active: bool | None,
    search: str | None,
) -> tuple[list[User], int]:
    return UserRepository(db).list_users(
        page=page, page_size=page_size, role=role, is_active=is_active, search=search
    )


def get_user(db: Session, user_id: uuid.UUID) -> User:
    user = UserRepository(db).get_by_id(user_id)
    if user is None:
        raise UserNotFoundError()
    return user


def _load_locked_users(
    db: Session, *, actor_id: uuid.UUID, target_user_id: uuid.UUID
) -> tuple[UserRepository, User, User]:
    repo = UserRepository(db)
    repo.acquire_administrator_mutation_lock()

    current_actor = repo.get_by_id_for_update(actor_id)
    if (
        current_actor is None
        or not current_actor.is_active
        or current_actor.role != UserRole.ADMINISTRATOR
    ):
        raise AdministratorAuthorizationChangedError()

    if actor_id == target_user_id:
        raise CannotModifySelfError()

    target = repo.get_by_id_for_update(target_user_id)
    if target is None:
        raise UserNotFoundError()

    return repo, current_actor, target


def change_role(db: Session, *, actor: User, target_user_id: uuid.UUID, new_role: UserRole) -> User:
    """Change a role atomically while preserving an active administrator."""
    try:
        repo, _current_actor, target = _load_locked_users(
            db, actor_id=actor.id, target_user_id=target_user_id
        )
        if (
            target.role == UserRole.ADMINISTRATOR
            and target.is_active
            and new_role != UserRole.ADMINISTRATOR
            and repo.count_active_administrators() <= 1
        ):
            raise LastActiveAdministratorError()

        target.role = new_role
        repo.flush(target)
        db.commit()
        db.refresh(target)
        return target
    except Exception:
        db.rollback()
        raise


def change_status(db: Session, *, actor: User, target_user_id: uuid.UUID, is_active: bool) -> User:
    """Change active status atomically while preserving an active administrator."""
    try:
        repo, _current_actor, target = _load_locked_users(
            db, actor_id=actor.id, target_user_id=target_user_id
        )
        if (
            not is_active
            and target.role == UserRole.ADMINISTRATOR
            and target.is_active
            and repo.count_active_administrators() <= 1
        ):
            raise LastActiveAdministratorError()

        target.is_active = is_active
        repo.flush(target)
        db.commit()
        db.refresh(target)
        return target
    except Exception:
        db.rollback()
        raise
