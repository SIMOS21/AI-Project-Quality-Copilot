"""Task 007K.1 scientific benchmark regression tests."""

from __future__ import annotations

import json
import uuid
from pathlib import Path
from types import SimpleNamespace

from app.schemas.evaluation import EvaluationCaseRequest
from app.services.evaluation_service import _apply_strategy_recommendation, _case_metrics


def _result(*, chunk_id: uuid.UUID, document_id: uuid.UUID):
    return SimpleNamespace(
        context=SimpleNamespace(
            chunk=SimpleNamespace(id=chunk_id),
            document=SimpleNamespace(id=document_id),
        )
    )


def test_chunk_gold_uses_chunk_as_single_relevance_unit() -> None:
    gold_chunk = uuid.uuid4()
    gold_doc = uuid.uuid4()
    same_doc_other_chunk = uuid.uuid4()
    case = EvaluationCaseRequest(
        id="chunk-gold",
        query="Find the exact evidence",
        relevant_chunk_ids=[gold_chunk],
        relevant_document_ids=[gold_doc],
    )
    metrics = _case_metrics(
        [
            _result(chunk_id=same_doc_other_chunk, document_id=gold_doc),
            _result(chunk_id=gold_chunk, document_id=gold_doc),
        ],
        case,
    )
    assert metrics["precision_at_5"] == 0.2
    assert metrics["recall_at_10"] == 1.0
    assert metrics["mrr"] == 0.5
    assert 0.0 <= metrics["ndcg_at_10"] <= 1.0


def test_document_gold_falls_back_to_document_relevance() -> None:
    gold_doc = uuid.uuid4()
    case = EvaluationCaseRequest(
        id="doc-gold",
        query="Find the relevant document",
        relevant_document_ids=[gold_doc],
    )
    metrics = _case_metrics([_result(chunk_id=uuid.uuid4(), document_id=gold_doc)], case)
    assert metrics["recall_at_10"] == 1.0
    assert metrics["mrr"] == 1.0
    assert metrics["hit_at_10"] == 1.0


def test_no_answer_case_does_not_require_relevance_anchor() -> None:
    case = EvaluationCaseRequest(id="no-answer", query="Unknown future value", answerable=False)
    assert case.relevant_chunk_ids == []
    assert case.relevant_document_ids == []


def test_strategy_recommendation_is_transparent_and_unique() -> None:
    metrics = [
        {"strategy": "lexical", "label": "Lexical", "available": True, "precision_at_5": 40.0, "recall_at_10": 30.0, "mrr": 50.0, "ndcg_at_10": 25.0, "hit_rate_at_10": 70.0, "avg_latency_ms": 100.0},
        {"strategy": "hybrid", "label": "Hybrid", "available": True, "precision_at_5": 42.0, "recall_at_10": 50.0, "mrr": 65.0, "ndcg_at_10": 40.0, "hit_rate_at_10": 100.0, "avg_latency_ms": 180.0},
    ]
    _apply_strategy_recommendation(metrics)
    winners = [item for item in metrics if item["recommended"]]
    assert len(winners) == 1
    assert winners[0]["strategy"] == "hybrid"
    assert winners[0]["benchmark_score"] > metrics[0]["benchmark_score"]
    assert winners[0]["recommendation_reasons"]



def test_zero_signal_benchmark_has_no_recommended_strategy() -> None:
    metrics = [
        {
            "strategy": "lexical",
            "label": "Lexical",
            "available": True,
            "precision_at_5": 0.0,
            "recall_at_10": 0.0,
            "mrr": 0.0,
            "ndcg_at_10": 0.0,
            "hit_rate_at_10": 0.0,
            "avg_latency_ms": 100.0,
        },
        {
            "strategy": "hybrid",
            "label": "Hybrid",
            "available": True,
            "precision_at_5": 0.0,
            "recall_at_10": 0.0,
            "mrr": 0.0,
            "ndcg_at_10": 0.0,
            "hit_rate_at_10": 0.0,
            "avg_latency_ms": 200.0,
        },
    ]
    _apply_strategy_recommendation(metrics)
    assert not any(item["recommended"] for item in metrics)


def test_pacc_gold_suite_contains_40_balanced_cases() -> None:
    suite_path = Path(__file__).resolve().parents[1] / "app" / "evaluation_suites" / "pacc_p149995_gold_v1.json"
    payload = json.loads(suite_path.read_text(encoding="utf-8"))
    cases = payload["cases"]
    assert len(cases) == 40
    assert sum(1 for case in cases if case["answerable"]) == 36
    assert sum(1 for case in cases if not case["answerable"]) == 4
    categories = {case["category"] for case in cases}
    assert "information-absente" in categories
    assert "multi-document" in categories
    assert "temporel" in categories
