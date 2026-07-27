"""Authentication routes: register, login, current user.

Kept thin: all business logic lives in `app.services.auth_service`.
"""

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.dependencies.auth import get_current_user
from app.db.session import get_db
from app.models.user import User
from app.schemas.auth import AuthenticatedUser, LoginData, LoginRequest, RegisterRequest
from app.schemas.common import ResponseEnvelope
from app.schemas.user import UserPublic
from app.services.auth_service import (
    EmailAlreadyExistsError,
    InvalidCredentialsError,
    authenticate_user,
    issue_access_token,
    register_user,
)

router = APIRouter()


@router.post(
    "/auth/register",
    status_code=status.HTTP_201_CREATED,
    response_model_exclude_none=True,
)
def register(
    payload: RegisterRequest, db: Session = Depends(get_db)
) -> ResponseEnvelope[UserPublic]:
    """Register a new account.

    Always creates role=project_member, is_active=true. Any `role`
    field in the request body is rejected at the schema level before
    this function ever runs.
    """
    try:
        user = register_user(
            db,
            full_name=payload.full_name,
            email=payload.email,
            password=payload.password,
        )
    except EmailAlreadyExistsError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "code": "EMAIL_ALREADY_EXISTS",
                "message": "An account with this email already exists.",
            },
        ) from exc

    return ResponseEnvelope(data=UserPublic.model_validate(user))


@router.post("/auth/login", response_model_exclude_none=True)
def login(payload: LoginRequest, db: Session = Depends(get_db)) -> ResponseEnvelope[LoginData]:
    """Exchange credentials for a JWT access token.

    Returns the same generic 401 for an unknown email, a wrong
    password, and an inactive account, so the response never reveals
    which case occurred.
    """
    try:
        user = authenticate_user(db, email=payload.email, password=payload.password)
    except InvalidCredentialsError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"code": "INVALID_CREDENTIALS", "message": "Invalid email or password."},
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc

    token, expires_in = issue_access_token(user)
    data = LoginData(
        access_token=token,
        expires_in=expires_in,
        user=AuthenticatedUser.model_validate(user),
    )
    return ResponseEnvelope(data=data)


@router.get("/auth/me", response_model_exclude_none=True)
def get_me(user: User = Depends(get_current_user)) -> ResponseEnvelope[AuthenticatedUser]:
    """Return the currently authenticated user."""
    return ResponseEnvelope(data=AuthenticatedUser.model_validate(user))
