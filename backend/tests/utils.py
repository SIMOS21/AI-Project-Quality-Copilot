"""Shared test helper functions."""


def auth_headers(token: str) -> dict[str, str]:
    """Build an Authorization header carrying a bearer token."""
    return {"Authorization": f"Bearer {token}"}
