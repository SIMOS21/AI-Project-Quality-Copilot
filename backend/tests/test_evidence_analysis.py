"""Deterministic evidence enrichment tests for Task 007H."""

from types import SimpleNamespace

from app.models.document import ChunkSourceKind
from app.retrieval.evidence_analysis import (
    analyze_evidence,
    estimate_noise,
    infer_document_year,
)


def _context(*, filename: str, content: str, page: int = 14):
    return SimpleNamespace(
        document=SimpleNamespace(original_filename=filename),
        version=SimpleNamespace(extraction_metadata={"format": "pdf"}),
        chunk=SimpleNamespace(
            content=content,
            source_kind=ChunkSourceKind.PAGE,
            page_number=page,
            sheet_name=None,
            section_title="Plan d'action",
            chunk_index=3,
        ),
    )


def test_filename_year_has_priority_over_historical_dates_in_body() -> None:
    context = _context(
        filename="07_Aide_Memoire_Mai_2025_FR.pdf",
        content="Une action lancée en 2019 reste en cours.",
    )

    assert infer_document_year(context) == 2025


def test_evidence_analysis_produces_extractive_business_metadata() -> None:
    context = _context(
        filename="rapport-2026.pdf",
        content=(
            "Le module de passation des marchés reste incomplet et retardé. "
            "La gestion des contrats doit être accélérée avant la clôture."
        ),
    )

    result = analyze_evidence(
        query="Quels modules de passation des marchés restent incomplets ?",
        context=context,
        fusion_score=0.45,
        rerank_score=None,
    )

    assert result.category == "procurement"
    assert result.document_year == 2026
    assert {"ongoing", "delayed"} & set(result.status_signals)
    assert result.matched_terms
    assert result.summary.startswith("Le module")
    assert result.business_relevance > 0.3


def test_noise_estimator_penalizes_corrupted_non_table_fragments() -> None:
    noisy = "||||| ---- ===== \ufffd\ufffd 123 456 |||||| -----"
    clean = "Le registre des risques contient un responsable et une échéance."

    assert estimate_noise(noisy, source_kind=ChunkSourceKind.PAGE) > 0.7
    assert estimate_noise(clean, source_kind=ChunkSourceKind.PAGE) < 0.2
