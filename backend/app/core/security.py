"""Password hashing and JWT access-token utilities.

Never log the JWT secret, a token, or a plaintext password anywhere in
this module.
"""

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import jwt
from pwdlib import PasswordHash

from app.core.config import get_settings

_password_hasher = PasswordHash.recommended()


def hash_password(password: str) -> str:
    """Hash a plaintext password using Argon2."""
    return _password_hasher.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    """Verify a plaintext password against a stored Argon2 hash.

    Returns False for any malformed hash or mismatch rather than
    raising, so callers never need to special-case verification
    failures.
    """
    try:
        return _password_hasher.verify(password, password_hash)
    except Exception:
        return False


class TokenError(Exception):
    """Raised for any structurally invalid, expired, or malformed token.

    Deliberately a single exception type: callers must treat every
    failure mode (expired, bad signature, malformed, missing subject,
    invalid subject) the same way — as "not authenticated" — without
    branching on, or exposing, the underlying cause.
    """


def create_access_token(subject: uuid.UUID) -> tuple[str, int]:
    """Create a signed JWT access token for the given user id.

    Returns a tuple of (encoded token, expiry in seconds from now).
    """
    settings = get_settings()
    now = datetime.now(UTC)
    expires_delta = timedelta(minutes=settings.access_token_expire_minutes)
    expire = now + expires_delta

    payload: dict[str, Any] = {
        "sub": str(subject),
        "iat": int(now.timestamp()),
        "exp": int(expire.timestamp()),
        "jti": str(uuid.uuid4()),
    }
    token = jwt.encode(payload, settings.jwt_secret_key, algorithm=settings.jwt_algorithm)
    return token, int(expires_delta.total_seconds())


def decode_access_token(token: str) -> uuid.UUID:
    """Decode and validate a JWT, returning the subject user id.

    Raises `TokenError` for an expired token, an invalid signature, a
    malformed token, a missing subject, or a subject that is not a
    valid UUID.
    """
    settings = get_settings()

    try:
        payload = jwt.decode(
            token,
            settings.jwt_secret_key,
            algorithms=[settings.jwt_algorithm],
        )
    except jwt.PyJWTError as exc:
        raise TokenError("Invalid or expired token.") from exc

    subject = payload.get("sub")
    if not subject:
        raise TokenError("Token is missing a subject.")

    try:
        return uuid.UUID(str(subject))
    except ValueError as exc:
        raise TokenError("Token subject is not a valid identifier.") from exc
