#!/usr/bin/env python3
"""Deterministic Task 006E extraction/chunk provenance evaluation."""

from __future__ import annotations

import argparse
import json
import sys
import unicodedata
from dataclasses import asdict, dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.processing.chunking import build_chunks  # noqa: E402
from app.processing.extractors.pdf import PdfExtractor  # noqa: E402


@dataclass(frozen=True)
class CaseResult:
    case_id: str
    passed: bool
    expected_page: int
    matched_pages: list[int]
    missing_terms: list[str]


def comparable(value: str) -> str:
    normalized = unicodedata.normalize("NFKD", value.casefold())
    return "".join(character for character in normalized if not unicodedata.combining(character))


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--golden",
        type=Path,
        default=ROOT / "docs/ai/evaluation/NOVA_CRM_GOLDEN.json",
    )
    parser.add_argument("--document", type=Path)
    parser.add_argument("--json-output", type=Path)
    parser.add_argument("--chunk-size", type=int, default=1200)
    parser.add_argument("--chunk-overlap", type=int, default=150)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    golden = json.loads(args.golden.read_text(encoding="utf-8"))
    document_path = args.document or ROOT / golden["document"]

    result = PdfExtractor(max_pages=5000).extract(document_path)
    chunks = build_chunks(
        result.units,
        max_chars=args.chunk_size,
        overlap_chars=args.chunk_overlap,
    )

    case_results: list[CaseResult] = []
    for case in golden["cases"]:
        required = [comparable(term) for term in case["required_terms"]]
        hits = []
        for chunk in chunks:
            content = comparable(chunk.content)
            if all(term in content for term in required):
                hits.append(chunk)
        matched_pages = sorted(
            {chunk.page_number for chunk in hits if chunk.page_number is not None}
        )
        missing_terms = [] if hits else list(case["required_terms"])
        passed = case["expected_page"] in matched_pages
        case_results.append(
            CaseResult(
                case_id=case["id"],
                passed=passed,
                expected_page=case["expected_page"],
                matched_pages=matched_pages,
                missing_terms=missing_terms,
            )
        )

    passed_count = sum(case.passed for case in case_results)
    payload = {
        "document": str(document_path),
        "page_count": result.metadata.get("page_count"),
        "expected_page_count": golden["expected_page_count"],
        "unit_count": len(result.units),
        "chunk_count": len(chunks),
        "table_count": result.metadata.get("table_count", 0),
        "text_block_count": result.metadata.get("text_block_count", 0),
        "skipped_running_text_count": result.metadata.get(
            "skipped_running_text_count", 0
        ),
        "cases_passed": passed_count,
        "cases_total": len(case_results),
        "pass_rate": passed_count / len(case_results) if case_results else 0,
        "cases": [asdict(case) for case in case_results],
    }

    print("Task 006E document-intelligence evaluation")
    print(f"Document: {document_path.name}")
    print(
        f"Pages: {payload['page_count']} / expected {payload['expected_page_count']} | "
        f"Units: {payload['unit_count']} | Chunks: {payload['chunk_count']}"
    )
    for case in case_results:
        status = "PASS" if case.passed else "FAIL"
        print(
            f"[{status}] {case.case_id}: expected page {case.expected_page}, "
            f"matched {case.matched_pages or 'none'}"
        )
    print(f"Result: {passed_count}/{len(case_results)} cases passed")

    if args.json_output:
        args.json_output.parent.mkdir(parents=True, exist_ok=True)
        args.json_output.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
        )

    page_count_ok = payload["page_count"] == payload["expected_page_count"]
    return 0 if page_count_ok and passed_count == len(case_results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
