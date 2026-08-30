"""Deterministic source-aware semantic chunking."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from app.processing.base import ExtractedUnit
from app.processing.normalization import normalize_text

_SENTENCE_SPLIT_RE = re.compile(
    r"(?<=[.!?…])\s+(?=(?:[A-ZÀ-ÖØ-Þ0-9]|[-*•▪◦]))",
    flags=re.UNICODE,
)
_PARAGRAPH_SPLIT_RE = re.compile(r"\n{2,}")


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


def _split_words(text: str, *, max_chars: int) -> list[str]:
    """Split a long segment on whitespace without starting inside a normal word."""
    words = text.split()
    if not words:
        return []

    parts: list[str] = []
    current: list[str] = []
    current_length = 0

    for word in words:
        additional = len(word) + (1 if current else 0)
        if current and current_length + additional > max_chars:
            parts.append(" ".join(current))
            current = []
            current_length = 0

        if len(word) > max_chars:
            if current:
                parts.append(" ".join(current))
                current = []
                current_length = 0
            # An unbroken token cannot be split semantically; keep deterministic slices.
            parts.extend(
                word[index : index + max_chars]
                for index in range(0, len(word), max_chars)
            )
            continue

        current.append(word)
        current_length += additional

    if current:
        parts.append(" ".join(current))
    return parts


def _split_segment(text: str, *, max_chars: int) -> list[str]:
    if len(text) <= max_chars:
        return [text]

    sentences = [item.strip() for item in _SENTENCE_SPLIT_RE.split(text) if item.strip()]
    if len(sentences) <= 1:
        return _split_words(text, max_chars=max_chars)

    parts: list[str] = []
    current: list[str] = []
    current_length = 0

    for sentence in sentences:
        if len(sentence) > max_chars:
            if current:
                parts.append(" ".join(current))
                current = []
                current_length = 0
            parts.extend(_split_words(sentence, max_chars=max_chars))
            continue

        additional = len(sentence) + (1 if current else 0)
        if current and current_length + additional > max_chars:
            parts.append(" ".join(current))
            current = []
            current_length = 0
        current.append(sentence)
        current_length += additional

    if current:
        parts.append(" ".join(current))
    return parts


def _semantic_segments(
    text: str, *, max_chars: int, preserve_lines: bool
) -> list[str]:
    raw_segments: list[str]
    if preserve_lines:
        raw_segments = [line.strip() for line in text.splitlines() if line.strip()]
    else:
        raw_segments = [
            paragraph.strip()
            for paragraph in _PARAGRAPH_SPLIT_RE.split(text)
            if paragraph.strip()
        ]

    segments: list[str] = []
    for segment in raw_segments:
        segments.extend(_split_segment(segment, max_chars=max_chars))
    return segments


def _pack_segments(
    segments: list[str], *, max_chars: int, overlap_chars: int
) -> list[tuple[str, int]]:
    """Pack complete segments and return each chunk plus overlap segment count."""
    if not segments:
        return []

    packed: list[tuple[str, int]] = []
    cursor = 0
    previous_end = 0

    while cursor < len(segments):
        start = cursor
        chunk_segments: list[str] = []
        chunk_length = 0

        while cursor < len(segments):
            segment = segments[cursor]
            separator_length = 2 if chunk_segments else 0
            if chunk_segments and chunk_length + separator_length + len(segment) > max_chars:
                break
            chunk_segments.append(segment)
            chunk_length += separator_length + len(segment)
            cursor += 1

        if not chunk_segments:
            # Defensive fallback; segments are normally pre-bounded by max_chars.
            chunk_segments.append(segments[cursor][:max_chars])
            cursor += 1

        overlap_count = max(0, previous_end - start)
        packed.append(("\n\n".join(chunk_segments), overlap_count))
        previous_end = cursor

        if cursor >= len(segments) or overlap_chars <= 0:
            continue

        overlap_start = cursor
        overlap_length = 0
        while overlap_start > start:
            candidate = segments[overlap_start - 1]
            additional = len(candidate) + (2 if overlap_length else 0)
            if overlap_length + additional > overlap_chars:
                break
            overlap_start -= 1
            overlap_length += additional

        # At least one fresh segment must be consumed on every iteration.
        cursor = max(overlap_start, start + 1) if overlap_start < cursor else cursor

    return packed


def build_chunks(
    units: list[ExtractedUnit], *, max_chars: int, overlap_chars: int
) -> list[CuratedChunk]:
    """Create readable chunks without mixing page/sheet provenance.

    Task 006E uses paragraph/sentence-aware boundaries and overlap made of complete
    semantic segments. Table and spreadsheet rows remain line-oriented.
    """
    chunks: list[CuratedChunk] = []
    for unit in units:
        normalized = (
            unit.text.strip()
            if unit.source_kind == "sheet"
            else normalize_text(unit.text)
        )
        if not normalized:
            continue

        preserve_lines = unit.source_kind in {"table", "sheet"}
        segments = _semantic_segments(
            normalized,
            max_chars=max_chars,
            preserve_lines=preserve_lines,
        )
        parts = _pack_segments(
            segments,
            max_chars=max_chars,
            overlap_chars=overlap_chars,
        )

        for part_number, (part, overlap_segment_count) in enumerate(parts, start=1):
            metadata = dict(unit.metadata)
            metadata.update(
                {
                    "part_number": part_number,
                    "part_count": len(parts),
                    "chunking_strategy": "semantic-v2",
                    "segment_count": len(
                        [segment for segment in part.split("\n\n") if segment]
                    ),
                    "overlap_segment_count": overlap_segment_count,
                }
            )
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
