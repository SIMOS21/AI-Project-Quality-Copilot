"""Authentication request/response schemas."""

import re
import uuid

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

from app.core.config import get_settings
from app.models.user import UserRole


def _validate_password_complexity(password: str) -> str:
    settings = get_settings()

    if len(password) < settings.password_min_length:
        raise ValueError(
            f"Password must be at least {settings.password_min_length} characters long."
        )
    if not re.search(r"[A-Z]", password):
        raise ValueError("Password must contain at least one uppercase letter.")
    if not re.search(r"[a-z]", password):
        raise ValueError("Password must contain at least one lowercase letter.")
    if not re.search(r"\d", password):
        raise ValueError("Password must contain at least one digit.")
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in password):
        raise ValueError("Password must not contain control characters.")
    return password


class RegisterRequest(BaseModel):
    """Public registration payload.

    `extra="forbid"` rejects any unexpected field — including `role`
    — as a 422 validation error rather than silently ignoring it.
    Public registration must never be able to choose a privileged
    role.
    """

    model_config = ConfigDict(extra="forbid")

    full_name: str = Field(min_length=2, max_length=150)
    email: EmailStr = Field(max_length=255)
    password: str = Field(max_length=128)

    @field_validator("full_name")
    @classmethod
    def _trim_full_name(cls, value: str) -> str:
        trimmed = value.strip()
        if not (2 <= len(trimmed) <= 150):
            raise ValueError("full_name must be between 2 and 150 characters after trimming.")
        return trimmed

    @field_validator("email")
    @classmethod
    def _normalize_email(cls, value: str) -> str:
        return value.strip().lower()

    @field_validator("password")
    @classmethod
    def _check_password(cls, value: str) -> str:
        return _validate_password_complexity(value)


class LoginRequest(BaseModel):
    """Login payload. Uses the standard JSON API contract, not OAuth form input."""

    model_config = ConfigDict(extra="forbid")

    email: EmailStr = Field(max_length=255)
    password: str = Field(min_length=1, max_length=128)

    @field_validator("email")
    @classmethod
    def _normalize_email(cls, value: str) -> str:
        return value.strip().lower()

    @field_validator("password")
    @classmethod
    def _reject_control_characters(cls, value: str) -> str:
        if any(ord(ch) < 32 or ord(ch) == 127 for ch in value):
            raise ValueError("Password must not contain control characters.")
        return value


class AuthenticatedUser(BaseModel):
    """Safe user representation for auth responses. Never includes password_hash."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    full_name: str
    email: str
    role: UserRole
    is_active: bool


class LoginData(BaseModel):
    """Payload returned inside the login response envelope."""

    access_token: str
    token_type: str = "bearer"
    expires_in: int
    user: AuthenticatedUser
