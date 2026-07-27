"""Idempotent CLI to bootstrap the first administrator account."""

import sys

from pydantic import ValidationError

from app.core.config import get_settings
from app.core.security import hash_password
from app.db.session import SessionLocal
from app.models.user import UserRole
from app.repositories.user_repository import UserRepository
from app.schemas.auth import RegisterRequest


def validate_admin_input(*, full_name: str, email: str, password: str) -> RegisterRequest:
    """Apply the same identity and password policy as public registration."""
    return RegisterRequest.model_validate(
        {"full_name": full_name, "email": email, "password": password}
    )


def main() -> int:
    settings = get_settings()
    full_name = settings.initial_admin_full_name
    email = settings.initial_admin_email
    password = settings.initial_admin_password

    if not full_name or not email or not password:
        print(
            "INITIAL_ADMIN_FULL_NAME, INITIAL_ADMIN_EMAIL, and "
            "INITIAL_ADMIN_PASSWORD must all be set.",
            file=sys.stderr,
        )
        return 1

    try:
        validated = validate_admin_input(full_name=full_name, email=email, password=password)
    except ValidationError:
        print(
            "Initial administrator settings are invalid. Check the name, email, "
            "and password policy.",
            file=sys.stderr,
        )
        return 1

    db = SessionLocal()
    try:
        repo = UserRepository(db)
        existing = repo.get_by_email(str(validated.email))
        if existing is not None:
            if existing.role == UserRole.ADMINISTRATOR:
                print(f"Administrator already exists for {validated.email}. No changes made.")
                return 0
            print(
                f"A non-administrator account already exists for {validated.email}. "
                "Refusing to modify it automatically.",
                file=sys.stderr,
            )
            return 1

        repo.create(
            full_name=validated.full_name,
            email=str(validated.email),
            password_hash=hash_password(validated.password),
            role=UserRole.ADMINISTRATOR,
            is_active=True,
        )
        print(f"Administrator created for {validated.email}.")
        return 0
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())
