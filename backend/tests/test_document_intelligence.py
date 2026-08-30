"""Task 006E document-intelligence extraction and chunking tests."""

from __future__ import annotations

from pathlib import Path

import fitz

from app.processing.base import ExtractedUnit
from app.processing.chunking import build_chunks
from app.processing.extractors.pdf import PdfExtractor
from app.processing.normalization import reflow_extracted_text


def test_pdf_line_reflow_preserves_lists_and_repairs_hyphenation() -> None:
    raw = (
        "The migration plan contains a techni-\n"
        "cal validation phase before deployment.\n"
        "It remains under review.\n\n"
        "- First risk\n"
        "- Second risk"
    )

    result = reflow_extracted_text(raw)

    assert "technical validation phase" in result
    assert "before deployment. It remains under review." in result
    assert "\n\n- First risk\n\n- Second risk" in result


def test_semantic_chunking_uses_complete_segments_and_overlap() -> None:
    unit = ExtractedUnit(
        text=(
            "Project governance names accountable owners.\n\n"
            "Delivery approval requires completed evidence.\n\n"
            "Migration risk has an assigned mitigation owner."
        ),
        source_kind="page",
        page_number=3,
    )

    chunks = build_chunks([unit], max_chars=105, overlap_chars=55)

    assert len(chunks) == 2
    assert all(chunk.page_number == 3 for chunk in chunks)
    assert all(chunk.metadata["chunking_strategy"] == "semantic-v2" for chunk in chunks)
    assert chunks[1].content.startswith("Delivery approval")
    assert chunks[1].metadata["overlap_segment_count"] == 1


def test_layout_aware_pdf_extraction_reflows_visual_lines(tmp_path: Path) -> None:
    path = tmp_path / "layout.pdf"
    document = fitz.open()
    try:
        page = document.new_page()
        page.insert_textbox(
            fitz.Rect(72, 72, 360, 180),
            "Project delivery status\nThe production release is planned\nfor 16 November 2026.",
            fontsize=11,
        )
        document.save(path)
    finally:
        document.close()

    result = PdfExtractor(max_pages=10).extract(path)

    assert result.metadata["layout_aware"] is True
    assert result.metadata["text_block_count"] >= 1
    combined = "\n\n".join(unit.text for unit in result.units)
    assert "The production release is planned for 16 November 2026." in combined
    assert all(unit.page_number == 1 for unit in result.units)
