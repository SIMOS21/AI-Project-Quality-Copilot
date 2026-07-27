"""PDF text extraction with page provenance."""

from pathlib import Path

import fitz

from app.processing.base import ExtractedUnit, ExtractionResult
from app.processing.errors import NoExtractableContentError, ProcessingLimitExceededError
from app.processing.normalization import normalize_text


class PdfExtractor:
    name = "pymupdf"
    version = fitz.VersionBind

    def __init__(self, *, max_pages: int) -> None:
        self.max_pages = max_pages

    def extract(self, path: Path) -> ExtractionResult:
        try:
            document = fitz.open(path)
        except Exception as exc:
            raise NoExtractableContentError() from exc
        try:
            if document.page_count > self.max_pages:
                raise ProcessingLimitExceededError()
            units: list[ExtractedUnit] = []
            empty_pages = 0
            for index in range(document.page_count):
                page = document.load_page(index)
                text = normalize_text(page.get_text("text"))
                if not text:
                    empty_pages += 1
                    continue
                units.append(
                    ExtractedUnit(
                        text=text,
                        source_kind="page",
                        page_number=index + 1,
                        metadata={"page_width": page.rect.width, "page_height": page.rect.height},
                    )
                )
            if not units:
                raise NoExtractableContentError()
            warnings = []
            if empty_pages:
                warnings.append(f"{empty_pages} page(s) contained no extractable text.")
            return ExtractionResult(
                units=units,
                metadata={
                    "format": "pdf",
                    "page_count": document.page_count,
                    "empty_page_count": empty_pages,
                },
                warnings=warnings,
            )
        finally:
            document.close()
