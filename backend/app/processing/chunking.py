"""Deterministic source-aware character chunking."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from app.processing.base import ExtractedUnit
from app.processing.normalization import normalize_text


@dataclass(frozen=True)
class CuratedChunk:
    content: str
    source_kind: str
    page_number: int | None
    sheet_name: str | None
    section_title: str | None
    character_count: int
    token_estimate: int
    metadata: dict[str, Any]


def _split_large(text: str, *, size: int, overlap: int) -> list[str]:
    if len(text) <= size:
        return [text]
    parts: list[str] = []
    start = 0
    while start < len(text):
        end = min(start + size, len(text))
        if end < len(text):
            boundary = max(text.rfind("\n", start, end), text.rfind(" ", start, end))
            if boundary > start + size // 2:
                end = boundary
        part = text[start:end].strip()
        if part:
            parts.append(part)
        if end >= len(text):
            break
        start = max(end - overlap, start + 1)
    return parts


def build_chunks(
    units: list[ExtractedUnit], *, max_chars: int, overlap_chars: int
) -> list[CuratedChunk]:
    """Create deterministic chunks without mixing page/sheet provenance."""
    chunks: list[CuratedChunk] = []
    for unit in units:
        normalized = normalize_text(unit.text)
        if not normalized:
            continue
        parts = _split_large(normalized, size=max_chars, overlap=overlap_chars)
        for part_number, part in enumerate(parts, start=1):
            metadata = dict(unit.metadata)
            metadata["part_number"] = part_number
            metadata["part_count"] = len(parts)
            chunks.append(
                CuratedChunk(
                    content=part,
                    source_kind=unit.source_kind,
                    page_number=unit.page_number,
                    sheet_name=unit.sheet_name,
                    section_title=unit.section_title,
                    character_count=len(part),
                    token_estimate=max(1, (len(part) + 3) // 4),
                    metadata=metadata,
                )
            )
    return chunks
