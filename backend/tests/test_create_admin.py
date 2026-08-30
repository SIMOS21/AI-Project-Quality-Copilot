"""Tests for administrator bootstrap input validation."""

from types import SimpleNamespace

import pytest
from pydantic import ValidationError

import app.cli.create_admin as create_admin


def test_validate_admin_input_normalizes_values() -> None:
    validated = create_admin.validate_admin_input(
        full_name="  Initial Admin  ",
        email="ADMIN@EXAMPLE.COM",
        password="StrongPassword123",
    )
    assert validated.full_name == "Initial Admin"
    assert str(validated.email) == "admin@example.com"


@pytest.mark.parametrize(
    ("full_name", "email", "password"),
    [
        ("A", "admin@example.com", "StrongPassword123"),
        ("Initial Admin", "not-an-email", "StrongPassword123"),
        ("Initial Admin", "admin@example.com", "weak"),
        ("Initial Admin", "admin@example.com", "StrongPassword123\n"),
    ],
)
def test_validate_admin_input_rejects_invalid_values(
    full_name: str, email: str, password: str
) -> None:
    with pytest.raises(ValidationError):
        create_admin.validate_admin_input(
            full_name=full_name,
            email=email,
            password=password,
        )


def test_main_invalid_input_does_not_echo_password(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    password = "weak-secret-value"
    monkeypatch.setattr(
        create_admin,
        "get_settings",
        lambda: SimpleNamespace(
            initial_admin_full_name="Initial Admin",
            initial_admin_email="admin@example.com",
            initial_admin_password=password,
        ),
    )
    assert create_admin.main() == 1
    captured = capsys.readouterr()
    assert password not in captured.out
    assert password not in captured.err
