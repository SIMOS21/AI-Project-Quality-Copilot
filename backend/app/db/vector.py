"""Cross-database SQLAlchemy type for PostgreSQL pgvector values.

PostgreSQL uses a real ``vector(N)`` column. SQLite-backed unit tests use
JSON so the same ORM metadata can be created without requiring PostgreSQL.
The public application never exposes raw vectors.
"""

from __future__ import annotations

import math
from typing import Any

from sqlalchemy import JSON, cast
from sqlalchemy.engine import Dialect
from sqlalchemy.types import TypeDecorator, UserDefinedType


class _PostgresVector(UserDefinedType):
    """Minimal PostgreSQL ``vector`` type declaration.

    We intentionally keep this small instead of coupling the whole project to
    a specific pgvector Python adapter. PostgreSQL accepts the canonical text
    representation (``[0.1,0.2,...]``) used by :class:`VectorType`.
    """

    cache_ok = True

    def __init__(self, dimensions: int) -> None:
        self.dimensions = dimensions

    def get_col_spec(self, **_: Any) -> str:
        return f"vector({self.dimensions})"

    def bind_expression(self, bindvalue):  # type: ignore[no-untyped-def]
        # Make the PostgreSQL cast explicit so psycopg does not need a custom
        # pgvector adapter merely to insert the canonical text representation.
        return cast(bindvalue, self)


class VectorType(TypeDecorator[list[float]]):
    """Store a fixed-size vector in pgvector or JSON depending on the dialect."""

    impl = JSON
    cache_ok = True

    def __init__(self, dimensions: int) -> None:
        if dimensions <= 0:
            raise ValueError("Vector dimensions must be positive.")
        self.dimensions = dimensions
        super().__init__()

    def load_dialect_impl(self, dialect: Dialect):  # type: ignore[no-untyped-def]
        if dialect.name == "postgresql":
            return dialect.type_descriptor(_PostgresVector(self.dimensions))
        return dialect.type_descriptor(JSON())

    def process_bind_param(
        self, value: list[float] | tuple[float, ...] | None, dialect: Dialect
    ) -> list[float] | str | None:
        if value is None:
            return None
        normalized = [float(item) for item in value]
        # PostgreSQL/pgvector enforces the release schema dimension exactly.
        # SQLite uses JSON only for isolated development/tests, where the
        # provider dimension is intentionally configurable (for example the
        # deterministic 1024-D local_hash fixtures).
        if dialect.name == "postgresql" and len(normalized) != self.dimensions:
            raise ValueError(
                f"Expected vector with {self.dimensions} dimensions, got {len(normalized)}."
            )
        if not normalized:
            raise ValueError("Vector values must not be empty.")
        if not all(math.isfinite(item) for item in normalized):
            raise ValueError("Vector values must be finite numbers.")
        if dialect.name == "postgresql":
            return "[" + ",".join(format(item, ".12g") for item in normalized) + "]"
        return normalized

    def process_result_value(self, value: Any, _: Dialect) -> list[float] | None:
        if value is None:
            return None
        if isinstance(value, str):
            stripped = value.strip().removeprefix("[").removesuffix("]")
            if not stripped:
                return []
            return [float(item) for item in stripped.split(",")]
        return [float(item) for item in value]
