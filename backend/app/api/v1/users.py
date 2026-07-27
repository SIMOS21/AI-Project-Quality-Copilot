"""Administrator-only user management routes.

Kept thin: all business logic lives in `app.services.user_service`.
"""

import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.api.dependencies.permissions import require_administrator
from app.db.session import get_db
from app.models.user import User, UserRole
from app.schemas.common import ResponseEnvelope
from app.schemas.user import RoleUpdateRequest, StatusUpdateRequest, UserPublic
from app.services.user_service import (
    AdministratorAuthorizationChangedError,
    CannotModifySelfError,
    LastActiveAdministratorError,
    UserNotFoundError,
    change_role,
    change_status,
    get_user,
    list_users,
)

router = APIRouter()

_DEFAULT_PAGE_SIZE = 20
_MAX_PAGE_SIZE = 100


def _user_not_found() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail={"code": "USER_NOT_FOUND", "message": "User not found."},
    )


def _last_active_administrator() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_409_CONFLICT,
        detail={
            "code": "LAST_ACTIVE_ADMINISTRATOR",
            "message": "This action would leave the system without an active administrator.",
        },
    )


@router.get("/users", response_model_exclude_none=True)
def list_all_users(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=_DEFAULT_PAGE_SIZE, ge=1, le=_MAX_PAGE_SIZE),
    role: UserRole | None = Query(default=None),
    is_active: bool | None = Query(default=None),
    search: str | None = Query(default=None, max_length=255),
    db: Session = Depends(get_db),
    _actor: User = Depends(require_administrator),
) -> ResponseEnvelope[list[UserPublic]]:
    """List users with pagination, filtering, and search. Administrator only."""
    users, total = list_users(
        db, page=page, page_size=page_size, role=role, is_active=is_active, search=search
    )
    pages = (total + page_size - 1) // page_size if total else 0
    meta = {"page": page, "page_size": page_size, "total": total, "pages": pages}
    data = [UserPublic.model_validate(user) for user in users]
    return ResponseEnvelope(data=data, meta=meta)


@router.get("/users/{user_id}", response_model_exclude_none=True)
def get_single_user(
    user_id: uuid.UUID,
    db: Session = Depends(get_db),
    _actor: User = Depends(require_administrator),
) -> ResponseEnvelope[UserPublic]:
    """Fetch a single user by id. Administrator only."""
    try:
        user = get_user(db, user_id)
    except UserNotFoundError as exc:
        raise _user_not_found() from exc

    return ResponseEnvelope(data=UserPublic.model_validate(user))


@router.patch("/users/{user_id}/role", response_model_exclude_none=True)
def update_user_role(
    user_id: uuid.UUID,
    payload: RoleUpdateRequest,
    db: Session = Depends(get_db),
    actor: User = Depends(require_administrator),
) -> ResponseEnvelope[UserPublic]:
    """Change a user's role. Administrator only.

    An administrator cannot change their own role through this
    endpoint, and no change may leave the system without an active
    administrator.
    """
    try:
        user = change_role(db, actor=actor, target_user_id=user_id, new_role=payload.role)
    except AdministratorAuthorizationChangedError as exc:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={
                "code": "INSUFFICIENT_PERMISSIONS",
                "message": "Administrator permissions are no longer valid.",
            },
        ) from exc
    except CannotModifySelfError as exc:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={
                "code": "CANNOT_MODIFY_SELF",
                "message": "Administrators cannot change their own role through this endpoint.",
            },
        ) from exc
    except UserNotFoundError as exc:
        raise _user_not_found() from exc
    except LastActiveAdministratorError as exc:
        raise _last_active_administrator() from exc

    return ResponseEnvelope(data=UserPublic.model_validate(user))


@router.patch("/users/{user_id}/status", response_model_exclude_none=True)
def update_user_status(
    user_id: uuid.UUID,
    payload: StatusUpdateRequest,
    db: Session = Depends(get_db),
    actor: User = Depends(require_administrator),
) -> ResponseEnvelope[UserPublic]:
    """Change a user's active status. Administrator only.

    An administrator cannot deactivate their own account, and no
    deactivation may leave the system without an active administrator.
    """
    try:
        user = change_status(db, actor=actor, target_user_id=user_id, is_active=payload.is_active)
    except AdministratorAuthorizationChangedError as exc:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={
                "code": "INSUFFICIENT_PERMISSIONS",
                "message": "Administrator permissions are no longer valid.",
            },
        ) from exc
    except CannotModifySelfError as exc:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={
                "code": "CANNOT_MODIFY_SELF",
                "message": "Administrators cannot deactivate their own account.",
            },
        ) from exc
    except UserNotFoundError as exc:
        raise _user_not_found() from exc
    except LastActiveAdministratorError as exc:
        raise _last_active_administrator() from exc

    return ResponseEnvelope(data=UserPublic.model_validate(user))
