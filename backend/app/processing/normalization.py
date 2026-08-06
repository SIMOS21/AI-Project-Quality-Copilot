"""Deterministic text, layout, and spreadsheet-value normalization."""

from __future__ import annotations

import math
import re
import unicodedata
from datetime import date, datetime, time
from decimal import Decimal
from typing import Any

_CONTROL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_MULTI_BLANK_RE = re.compile(r"\n{3,}")
_HORIZONTAL_SPACE_RE = re.compile(r"[ \t]+")
_BULLET_RE = re.compile(
    r"^(?:[-*•▪◦‣]|(?:\d+|[A-Za-z])[.)]|(?:R|I|CR)-\d+)\s+",
    flags=re.IGNORECASE,
)
_SENTENCE_END_RE = re.compile(r"[.!?…:;][\"'”’)]?$", flags=re.UNICODE)


def _clean_lines(value: str) -> list[str]:
    value = unicodedata.normalize("NFC", value)
    value = value.replace("\r\n", "\n").replace("\r", "\n").replace("\u00a0", " ")
    value = _CONTROL_RE.sub("", value)
    return [_HORIZONTAL_SPACE_RE.sub(" ", line).strip() for line in value.split("\n")]


def normalize_text(value: str) -> str:
    """Normalize text while preserving meaningful line and paragraph boundaries."""
    normalized = "\n".join(_clean_lines(value)).strip()
    return _MULTI_BLANK_RE.sub("\n\n", normalized)


def _looks_like_heading(line: str) -> bool:
    """Return whether a short extracted line is likely to be a standalone heading."""
    if not line or len(line) > 160:
        return False
    words = line.split()
    if len(words) > 18:
        return False
    letters = [character for character in line if character.isalpha()]
    if letters and sum(character.isupper() for character in letters) / len(letters) >= 0.8:
        return True
    if re.match(r"^\d+(?:\.\d+)*[.)]?\s+\S", line):
        return True
    return line.endswith(":") and len(words) <= 12


def reflow_extracted_text(value: str) -> str:
    """Reconstruct readable paragraphs from PDF-style visual line breaks.

    The function joins wrapped visual lines, preserves blank paragraphs, list items,
    headings, and removes discretionary hyphenation only when the continuation starts
    with a lowercase letter. It never changes the order of extracted content.
    """

    lines = _clean_lines(value)
    paragraphs: list[str] = []
    buffer = ""

    def flush() -> None:
        nonlocal buffer
        if buffer:
            paragraphs.append(buffer.strip())
            buffer = ""

    for line in lines:
        if not line:
            flush()
            continue

        if _BULLET_RE.match(line) or _looks_like_heading(line):
            flush()
            paragraphs.append(line)
            continue

        if not buffer:
            buffer = line
            continue

        if buffer.endswith("-") and line[:1].islower():
            buffer = f"{buffer[:-1]}{line}"
            continue

        # Preserve clear sentence boundaries while still joining visual wraps.
        separator = " "
        if _SENTENCE_END_RE.search(buffer) and len(buffer) < 50 and len(line) < 120:
            flush()
            buffer = line
        else:
            buffer = f"{buffer}{separator}{line}"

    flush()
    return "\n\n".join(paragraphs).strip()


def normalize_cell_value(value: Any) -> str:
    """Convert an Excel value into deterministic, human-readable text."""
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, datetime):
        return value.isoformat(timespec="seconds")
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, time):
        return value.isoformat(timespec="seconds")
    if isinstance(value, Decimal):
        return format(value, "f")
    if isinstance(value, float):
        if not math.isfinite(value):
            return ""
        if value.is_integer():
            return str(int(value))
        return format(value, ".15g")
    return normalize_text(str(value))
