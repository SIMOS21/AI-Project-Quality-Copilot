"""Role-based access control dependencies.

Built on top of `get_current_user`, so missing/invalid authentication
always surfaces as 401 before role is ever checked (a request never
reaches the 403 branch without first proving who is making it).
Authorization always uses the current database user's role — the
role is never trusted from anything the client sends.
"""

from collections.abc import Callable

from fastapi import Depends, HTTPException, status

from app.api.dependencies.auth import get_current_user
from app.models.user import User, UserRole


def require_roles(*roles: UserRole) -> Callable[..., User]:
    """Build a dependency that only allows users with one of `roles`.

    Missing or invalid authentication still raises 401 (via
    `get_current_user`); an authenticated user with the wrong role
    raises 403 INSUFFICIENT_PERMISSIONS.
    """

    def _dependency(user: User = Depends(get_current_user)) -> User:
        if user.role not in roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail={
                    "code": "INSUFFICIENT_PERMISSIONS",
                    "message": "You do not have permission to perform this action.",
                },
            )
        return user

    return _dependency


require_administrator = require_roles(UserRole.ADMINISTRATOR)
