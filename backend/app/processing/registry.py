"""Extractor registry keyed by validated raw file extension."""

from app.core.config import Settings
from app.processing.base import DocumentExtractor
from app.processing.errors import UnsupportedExtractorError
from app.processing.extractors.docx import DocxExtractor
from app.processing.extractors.pdf import PdfExtractor
from app.processing.extractors.text import TextExtractor
from app.processing.extractors.xlsx import XlsxExtractor


def get_extractor(extension: str, settings: Settings) -> DocumentExtractor:
    normalized = extension.lower()
    if normalized == ".pdf":
        return PdfExtractor(max_pages=settings.max_pdf_pages)
    if normalized == ".docx":
        return DocxExtractor(max_units=settings.max_docx_units)
    if normalized == ".xlsx":
        return XlsxExtractor(
            max_sheets=settings.max_xlsx_sheets,
            max_rows=settings.max_xlsx_rows,
        )
    if normalized == ".txt":
        return TextExtractor()
    raise UnsupportedExtractorError()
