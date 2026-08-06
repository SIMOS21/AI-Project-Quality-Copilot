"""Reusable ingestion connector contract."""

from pathlib import Path
from typing import Protocol

from app.ingestion.validation import ValidatedUpload


class IngestionConnector(Protocol):
    """Protocol implemented by every future ingestion connector."""

    def ingest(self, *, filename: str, source_file: object) -> ValidatedUpload:
        """Materialize and validate source content into a temporary raw file."""

    def cleanup(self, temporary_path: Path) -> None:
        """Remove connector-owned temporary material when no longer needed."""
