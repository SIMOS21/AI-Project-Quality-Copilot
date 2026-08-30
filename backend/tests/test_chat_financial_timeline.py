from types import SimpleNamespace

from app.services.chat_service import (
    _deterministic_disbursement_timeline,
    _parse_disbursement_numeric_row,
    _question_is_disbursement_timeline,
    _strip_generated_sources_section,
)


def _result(year: int, filename: str, content: str):
    return SimpleNamespace(
        document_year=year,
        context=SimpleNamespace(
            chunk=SimpleNamespace(content=content),
            document=SimpleNamespace(original_filename=filename),
        ),
    )


def test_parse_world_bank_disbursement_row_preserves_amount_vs_percent() -> None:
    parsed = _parse_disbursement_numeric_row(
        "P172926 IBRD-93860 Effective USD 350.00 350.00 0.00 81.46 261.63 24%"
    )
    assert parsed == (350.0, 350.0, 0.0, 81.46, 261.63, 24.0)


def test_disbursement_timeline_question_detection() -> None:
    assert _question_is_disbursement_timeline(
        "Compare l’évolution des décaissements et des montants non décaissés entre 2022, 2023, 2024 et 2025."
    )
    assert not _question_is_disbursement_timeline(
        "Quels sont les risques documentés entre 2022 et 2025 ?"
    )


def test_deterministic_financial_timeline_never_converts_amount_to_percent() -> None:
    results = [
        _result(2022, "01_ISR_2022-09-20.pdf", "P172926 IBRD-93860 Effective USD 350.00 350.00 0.00 81.46 261.63 24%"),
        _result(2023, "03_ISR_2023-10-12.pdf", "P172926 IBRD-93860 Effective USD 350.00 350.00 0.00 97.71 245.17 28%"),
        _result(2024, "05_ISR_2024-11-15.pdf", "IBRD-93860 Effective 350.00 350.00 0.00 106.40 236.23 31.05%"),
        _result(2025, "07_ISR_2025-07-06.pdf", "IBRD-93860 Effective 350.00 350.00 0.00 106.40 236.23 31.05%"),
    ]
    generated = _deterministic_disbursement_timeline(
        question="Compare l’évolution des décaissements et des montants non décaissés entre 2022, 2023, 2024 et 2025.",
        included_results=results,
    )
    assert generated is not None
    answer, ranks = generated
    assert ranks == [1, 2, 3, 4]
    assert "| 2022 | 81,46 [S1] | 261,63 [S1] | 24 % [S1] |" in answer
    assert "| 2023 | 97,71 [S2] | 245,17 [S2] | 28 % [S2] |" in answer
    assert "| 2024 | 106,40 [S3] | 236,23 [S3] | 31,05 % [S3] |" in answer
    assert "| 2025 | 106,40 [S4] | 236,23 [S4] | 31,05 % [S4] |" in answer
    assert "81,46 %" not in answer
    assert "97,71 %" not in answer


def test_plain_sources_used_suffix_is_removed() -> None:
    answer, changed = _strip_generated_sources_section(
        "Quels sont les risques ?",
        "## Conclusion\nLes risques sont suivis. [S1]\n\nSources used: [S1], [S2]",
    )
    assert changed is True
    assert "Sources used" not in answer
    assert answer.endswith("[S1]")
