"""Authentication dependency.

`get_current_user` is the single source of truth for "who is making
this request." It always loads the user from the database, so a
deleted, missing, or deactivated user can never remain authorized
through an old token — even if the token itself is still validly
signed and unexpired.
"""

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.security import TokenError, decode_access_token
from app.db.session import get_db
from app.models.user import User
from app.services.auth_service import get_user_from_token_subject

_bearer_scheme = HTTPBearer(auto_error=False)


def _not_authenticated() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail={"code": "NOT_AUTHENTICATED", "message": "Authentication required."},
        headers={"WWW-Authenticate": "Bearer"},
    )


def _invalid_token() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail={"code": "INVALID_TOKEN", "message": "The provided token is invalid or expired."},
        headers={"WWW-Authenticate": "Bearer"},
    )


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
    db: Session = Depends(get_db),
) -> User:
    """Resolve and return the authenticated, active user for this request.

    Raises 401 NOT_AUTHENTICATED when no bearer token is supplied, and
    401 INVALID_TOKEN for an expired, malformed, invalid-signature,
    missing-subject, unknown-user, or inactive-user token — all
    treated identically so no internal detail leaks through the error
    code.
    """
    if credentials is None:
        raise _not_authenticated()

    try:
        user_id = decode_access_token(credentials.credentials)
    except TokenError as exc:
        raise _invalid_token() from exc

    user = get_user_from_token_subject(db, user_id)
    if user is None or not user.is_active:
        raise _invalid_token()

    return user
