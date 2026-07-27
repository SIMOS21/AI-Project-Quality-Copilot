"""Shared extraction types and extractor protocol."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol


@dataclass(frozen=True)
class ExtractedUnit:
    """A source-located unit before chunking."""

    text: str
    source_kind: str
    page_number: int | None = None
    sheet_name: str | None = None
    section_title: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class ExtractionResult:
    """Normalized extractor output ready for curated persistence."""

    units: list[ExtractedUnit]
    metadata: dict[str, Any]
    warnings: list[str] = field(default_factory=list)


class DocumentExtractor(Protocol):
    """Protocol implemented by every supported format extractor."""

    name: str
    version: str

    def extract(self, path: Path) -> ExtractionResult:
        """Extract source-located content from a validated raw file."""
