"""UTF-8 plain-text extraction."""

from pathlib import Path

from app.processing.base import ExtractedUnit, ExtractionResult
from app.processing.errors import NoExtractableContentError
from app.processing.normalization import normalize_text


class TextExtractor:
    name = "utf8-text"
    version = "1"

    def extract(self, path: Path) -> ExtractionResult:
        try:
            raw = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            raise NoExtractableContentError() from exc
        text = normalize_text(raw)
        if not text:
            raise NoExtractableContentError()
        return ExtractionResult(
            units=[ExtractedUnit(text=text, source_kind="text")],
            metadata={"format": "txt", "line_count": text.count("\n") + 1},
        )
