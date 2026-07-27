"""Authentication business logic: registration, login, token issuance."""

import uuid

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.security import create_access_token, hash_password, verify_password
from app.models.user import User, UserRole
from app.repositories.user_repository import UserRepository

# A pre-computed Argon2 hash of a password nobody uses. Verifying
# against it when the email is unknown keeps a failed login's timing
# comparable to one where the email exists but the password is wrong,
# reducing simple user-enumeration timing differences.
_DUMMY_PASSWORD_HASH = hash_password("dummy-password-for-timing-mitigation-only")


class EmailAlreadyExistsError(Exception):
    """Raised when registration targets an email that is already taken."""


class InvalidCredentialsError(Exception):
    """Raised for any login failure that must return a generic 401.

    Covers unknown email, wrong password, and inactive account alike;
    callers must never be able to distinguish these cases from the
    exception itself.
    """


def register_user(db: Session, *, full_name: str, email: str, password: str) -> User:
    """Create a new user.

    Public registration always creates role=project_member,
    is_active=True, regardless of any other input the caller may have
    tried to supply.
    """
    repo = UserRepository(db)

    if repo.get_by_email(email) is not None:
        raise EmailAlreadyExistsError()

    password_hash = hash_password(password)

    try:
        return repo.create(
            full_name=full_name,
            email=email,
            password_hash=password_hash,
            role=UserRole.PROJECT_MEMBER,
            is_active=True,
        )
    except IntegrityError as exc:
        # A concurrent request won the race between our lookup and
        # insert. Roll back and surface the same safe error rather
        # than relying solely on the pre-insert check above.
        db.rollback()
        raise EmailAlreadyExistsError() from exc


def authenticate_user(db: Session, *, email: str, password: str) -> User:
    """Validate credentials and return the user.

    Raises InvalidCredentialsError for unknown email, wrong password,
    or an inactive account — always the same exception, so the caller
    cannot reveal which case occurred.
    """
    repo = UserRepository(db)
    user = repo.get_by_email(email)

    if user is None:
        verify_password(password, _DUMMY_PASSWORD_HASH)
        raise InvalidCredentialsError()

    if not verify_password(password, user.password_hash):
        raise InvalidCredentialsError()

    if not user.is_active:
        raise InvalidCredentialsError()

    return user


def issue_access_token(user: User) -> tuple[str, int]:
    """Issue a JWT access token for an authenticated user."""
    return create_access_token(user.id)


def get_user_from_token_subject(db: Session, user_id: uuid.UUID) -> User | None:
    """Load the user identified by a validated token subject."""
    repo = UserRepository(db)
    return repo.get_by_id(user_id)
