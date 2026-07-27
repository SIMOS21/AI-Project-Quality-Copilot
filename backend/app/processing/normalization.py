"""Deterministic text and spreadsheet-value normalization."""

from __future__ import annotations

import math
import re
import unicodedata
from datetime import date, datetime, time
from decimal import Decimal
from typing import Any

_CONTROL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_MULTI_BLANK_RE = re.compile(r"\n{3,}")
_HORIZONTAL_SPACE_RE = re.compile(r" +")


def normalize_text(value: str) -> str:
    """Normalize text while preserving meaningful line and tab boundaries."""
    value = unicodedata.normalize("NFC", value)
    value = value.replace("\r\n", "\n").replace("\r", "\n").replace("\u00a0", " ")
    value = _CONTROL_RE.sub("", value)
    lines = [_HORIZONTAL_SPACE_RE.sub(" ", line).strip() for line in value.split("\n")]
    normalized = "\n".join(lines).strip()
    return _MULTI_BLANK_RE.sub("\n\n", normalized)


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
