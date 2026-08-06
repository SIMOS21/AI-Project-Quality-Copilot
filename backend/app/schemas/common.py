"""Shared response envelope used by every API endpoint.

Coding rules require a standard response envelope. All Task 001+
endpoints should return `ResponseEnvelope[T]` so the frontend API client
can rely on a single, predictable shape.
"""

from __future__ import annotations

from typing import Any, Generic, TypeVar

from pydantic import BaseModel, Field

T = TypeVar("T")


class ResponseEnvelope(BaseModel, Generic[T]):
    """Standard envelope wrapping every successful API response."""

    success: bool = True
    data: T
    message: str | None = None
    meta: dict[str, Any] = Field(default_factory=dict)


class ErrorDetail(BaseModel):
    """A single error entry inside an error envelope."""

    code: str
    message: str
    details: dict[str, Any] = Field(default_factory=dict)


class ErrorEnvelope(BaseModel):
    """Standard envelope wrapping every failed API response."""

    success: bool = False
    error: ErrorDetail
