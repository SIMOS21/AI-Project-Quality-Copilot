"""Chat export Markdown rendering regression tests."""

from app.services.chat_export_service import _markdown_to_html, _parse_markdown


def test_numbered_uncited_section_is_rendered_as_heading() -> None:
    blocks = _parse_markdown("1. Contexte et objectifs\nFait établi. [S1]")
    assert blocks[0].kind == "heading"
    assert blocks[0].text == "1. Contexte et objectifs"
    assert blocks[1].kind == "paragraph"


def test_numbered_grounded_fact_remains_list_item() -> None:
    blocks = _parse_markdown("1. Première action documentée. [S1]")
    assert blocks[0].kind == "numbered"


def test_pdf_html_preserves_ordered_and_unordered_lists() -> None:
    markup = _markdown_to_html(
        "- Risque A. [S1]\n- Risque B. [S2]\n\n"
        "1. Action A. [S1]\n2. Action B. [S2]"
    )
    assert "<ul>" in markup and "</ul>" in markup
    assert "<ol>" in markup and "</ol>" in markup
    assert markup.count("<li>") == 4
