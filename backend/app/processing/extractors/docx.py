"""DOCX paragraph and table extraction in original document order."""

from collections.abc import Iterator
from pathlib import Path
from docx import Document as WordDocument
from docx.document import Document as DocumentObject
from docx.oxml.table import CT_Tbl
from docx.oxml.text.paragraph import CT_P
from docx.table import Table, _Cell
from docx.text.paragraph import Paragraph

from app.processing.base import ExtractedUnit, ExtractionResult
from app.processing.errors import NoExtractableContentError, ProcessingLimitExceededError
from app.processing.normalization import normalize_text

BlockItem = Paragraph | Table


def _iter_blocks(parent: DocumentObject | _Cell) -> Iterator[BlockItem]:
    """Yield paragraphs and tables in the order stored by Word."""
    parent_element = parent.element.body if isinstance(parent, DocumentObject) else parent._tc
    for child in parent_element.iterchildren():
        if isinstance(child, CT_P):
            yield Paragraph(child, parent)
        elif isinstance(child, CT_Tbl):
            yield Table(child, parent)


class DocxExtractor:
    name = "python-docx"
    version = "1"

    def __init__(self, *, max_units: int) -> None:
        self.max_units = max_units

    def extract(self, path: Path) -> ExtractionResult:
        try:
            document = WordDocument(path)
        except Exception as exc:
            raise NoExtractableContentError() from exc

        units: list[ExtractedUnit] = []
        current_heading: str | None = None
        paragraph_count = 0
        table_count = 0
        block_count = 0

        for block in _iter_blocks(document):
            block_count += 1
            if block_count > self.max_units:
                raise ProcessingLimitExceededError()

            if isinstance(block, Paragraph):
                paragraph_count += 1
                text = normalize_text(block.text)
                style_name = block.style.name if block.style is not None else ""
                if text and style_name.lower().startswith("heading"):
                    current_heading = text
                if text:
                    units.append(
                        ExtractedUnit(
                            text=text,
                            source_kind="paragraph",
                            section_title=current_heading,
                            metadata={
                                "paragraph_index": paragraph_count,
                                "block_index": block_count,
                                "style": style_name,
                            },
                        )
                    )
                continue

            table_count += 1
            rows: list[str] = []
            for row in block.rows:
                values = [normalize_text(cell.text) for cell in row.cells]
                if any(values):
                    rows.append("\t".join(values))
            table_text = normalize_text("\n".join(rows))
            if table_text:
                units.append(
                    ExtractedUnit(
                        text=table_text,
                        source_kind="table",
                        section_title=current_heading,
                        metadata={
                            "table_index": table_count,
                            "block_index": block_count,
                            "row_count": len(rows),
                        },
                    )
                )

        if not units:
            raise NoExtractableContentError()
        return ExtractionResult(
            units=units,
            metadata={
                "format": "docx",
                "paragraph_count": paragraph_count,
                "table_count": table_count,
                "block_count": block_count,
            },
        )
