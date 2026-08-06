"""Layout-aware PDF extraction with page, block, table, and heading provenance."""

from __future__ import annotations

from pathlib import Path
from statistics import median
from typing import Any

import fitz

from app.processing.base import ExtractedUnit, ExtractionResult
from app.processing.errors import NoExtractableContentError, ProcessingLimitExceededError
from app.processing.normalization import normalize_text, reflow_extracted_text


def _rect_tuple(value: Any) -> tuple[float, float, float, float]:
    rect = fitz.Rect(value)
    return tuple(round(float(item), 2) for item in (rect.x0, rect.y0, rect.x1, rect.y1))


def _overlap_ratio(block_rect: fitz.Rect, table_rect: fitz.Rect) -> float:
    intersection = block_rect & table_rect
    if intersection.is_empty or block_rect.get_area() <= 0:
        return 0.0
    return intersection.get_area() / block_rect.get_area()


def _markdown_table(rows: list[list[Any]]) -> str:
    cleaned: list[list[str]] = []
    width = 0
    for row in rows:
        values = [
            normalize_text(str(value or "")).replace("|", "\\|").replace("\n", " ")
            for value in row
        ]
        while values and not values[-1]:
            values.pop()
        if any(values):
            cleaned.append(values)
            width = max(width, len(values))
    if not cleaned or width == 0:
        return ""

    normalized_rows = [row + [""] * (width - len(row)) for row in cleaned]
    header = normalized_rows[0]
    lines = [
        "| " + " | ".join(header) + " |",
        "| " + " | ".join("---" for _ in range(width)) + " |",
    ]
    lines.extend("| " + " | ".join(row) + " |" for row in normalized_rows[1:])
    return "\n".join(lines)


def _text_blocks(page: fitz.Page) -> tuple[list[dict[str, Any]], float]:
    payload = page.get_text("dict", sort=True)
    blocks: list[dict[str, Any]] = []
    all_sizes: list[float] = []

    for block in payload.get("blocks", []):
        if block.get("type") != 0:
            continue
        lines: list[str] = []
        sizes: list[float] = []
        for line in block.get("lines", []):
            spans = line.get("spans", [])
            text = "".join(str(span.get("text", "")) for span in spans).strip()
            if text:
                lines.append(text)
            for span in spans:
                size = span.get("size")
                if isinstance(size, (int, float)) and size > 0:
                    sizes.append(float(size))
                    all_sizes.append(float(size))
        text = reflow_extracted_text("\n".join(lines))
        if not text:
            continue
        blocks.append(
            {
                "text": text,
                "bbox": fitz.Rect(block.get("bbox", (0, 0, 0, 0))),
                "font_size_max": max(sizes) if sizes else None,
            }
        )

    body_size = median(all_sizes) if all_sizes else 0.0
    return blocks, float(body_size)


def _is_heading(text: str, *, font_size: float | None, body_size: float) -> bool:
    first_line = text.splitlines()[0].strip()
    if not first_line or len(first_line) > 180 or len(first_line.split()) > 20:
        return False
    if font_size and body_size and font_size >= body_size * 1.22:
        return True
    letters = [character for character in first_line if character.isalpha()]
    return bool(letters) and len(first_line) <= 100 and all(
        not character.islower() for character in letters
    )


def _is_running_header_or_footer(
    text: str, *, bbox: fitz.Rect, page_rect: fitz.Rect
) -> bool:
    normalized = " ".join(text.lower().split())
    near_edge = bbox.y0 <= page_rect.height * 0.07 or bbox.y1 >= page_rect.height * 0.93
    if not near_edge:
        return False
    markers = (
        "confidentiel",
        "dossier projet - version",
        "page ",
        "atlas distribution services",
    )
    return any(marker in normalized for marker in markers)


class PdfExtractor:
    name = "pymupdf-layout"
    version = f"{fitz.VersionBind}:2"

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
            text_block_count = 0
            table_count = 0
            skipped_running_text_count = 0
            warnings: list[str] = []
            current_heading: str | None = None

            for index in range(document.page_count):
                page = document.load_page(index)
                page_number = index + 1
                page_units_before = len(units)
                elements: list[dict[str, Any]] = []
                table_rects: list[fitz.Rect] = []

                try:
                    finder = page.find_tables()
                    for table_index, table in enumerate(finder.tables, start=1):
                        rows = table.extract()
                        table_text = _markdown_table(rows)
                        if not table_text:
                            continue
                        table_rect = fitz.Rect(table.bbox)
                        table_rects.append(table_rect)
                        elements.append(
                            {
                                "kind": "table",
                                "text": table_text,
                                "bbox": table_rect,
                                "table_index": table_index,
                                "row_count": max(0, len(rows) - 1),
                            }
                        )
                except Exception:
                    warnings.append(
                        "Table detection was unavailable on page "
                        f"{page_number}; text extraction continued."
                    )

                blocks, body_size = _text_blocks(page)
                for block_index, block in enumerate(blocks, start=1):
                    block_rect = block["bbox"]
                    if any(
                        _overlap_ratio(block_rect, table_rect) >= 0.55
                        for table_rect in table_rects
                    ):
                        continue
                    elements.append(
                        {
                            "kind": "text",
                            "text": str(block["text"]),
                            "bbox": block_rect,
                            "font_size_max": block["font_size_max"],
                            "block_index": block_index,
                        }
                    )

                elements.sort(key=lambda item: (item["bbox"].y0, item["bbox"].x0))

                for element in elements:
                    bbox = element["bbox"]
                    text = str(element["text"])
                    if element["kind"] == "text":
                        if _is_running_header_or_footer(text, bbox=bbox, page_rect=page.rect):
                            skipped_running_text_count += 1
                            continue
                        font_size = element["font_size_max"]
                        if _is_heading(text, font_size=font_size, body_size=body_size):
                            current_heading = text.split("\n\n", 1)[0][:250]
                        text_block_count += 1
                        units.append(
                            ExtractedUnit(
                                text=text,
                                source_kind="page",
                                page_number=page_number,
                                section_title=current_heading,
                                metadata={
                                    "block_index_on_page": element["block_index"],
                                    "bbox": _rect_tuple(bbox),
                                    "font_size_max": round(float(font_size), 2)
                                    if font_size
                                    else None,
                                    "body_font_size": round(body_size, 2) if body_size else None,
                                    "layout_mode": "text-block-reflow-v2",
                                },
                            )
                        )
                        continue

                    table_count += 1
                    units.append(
                        ExtractedUnit(
                            text=text,
                            source_kind="table",
                            page_number=page_number,
                            section_title=current_heading,
                            metadata={
                                "table_index_on_page": element["table_index"],
                                "bbox": _rect_tuple(bbox),
                                "row_count": element["row_count"],
                                "layout_mode": "table-markdown-v1",
                            },
                        )
                    )

                if len(units) == page_units_before:
                    empty_pages += 1

            if not units:
                raise NoExtractableContentError()
            if empty_pages:
                warnings.append(f"{empty_pages} page(s) contained no extractable text.")

            return ExtractionResult(
                units=units,
                metadata={
                    "format": "pdf",
                    "page_count": document.page_count,
                    "empty_page_count": empty_pages,
                    "text_block_count": text_block_count,
                    "table_count": table_count,
                    "skipped_running_text_count": skipped_running_text_count,
                    "layout_aware": True,
                    "pipeline_version": "document-intelligence-v2",
                },
                warnings=warnings,
            )
        finally:
            document.close()
