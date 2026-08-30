# Task 007K.1 — Scientific RAG/LLM Evaluation Method

## Benchmark suites

007K.1 separates three evaluation intents instead of mixing them:

- **Smoke**: up to five evidence-anchored Agent cases for a fast deployment check.
- **Regression**: the latest completed Agent findings and their persisted citations.
- **Gold PACC v1**: 40 curated PACC Casablanca P149995 questions covering 2017–2026.

`auto` selects Gold PACC v1 when all ten expected official PACC files are active in the project; otherwise it falls back to Agent regression.

Gold PACC v1 contains 36 answerable retrieval cases and four explicit **information-absent** controls. The four controls are persisted for answerability/factuality review but are intentionally excluded from retrieval relevance metrics. They must not be interpreted as retrieval failures.

The PACC gold file is `backend/app/evaluation_suites/pacc_p149995_gold_v1.json`. Expected source documents are curated. When anchor terms can be resolved in the indexed source documents, deterministic chunk anchors are attached; otherwise the case remains document-level gold.

## One relevance unit per case

007K.1 removes the ambiguous mixed chunk/document relevance rule from 007K.

- If a case has chunk anchors, **only exact gold chunks count as relevant**.
- If a case has no chunk anchors, relevance is evaluated at the curated document level.
- A case never mixes both units in Precision, Recall, MRR or nDCG.

This makes Recall and nDCG mathematically interpretable and prevents soft document matches from inflating a chunk-level gold benchmark.

## Retrieval metrics

All quality metrics are exposed as percentages.

- **Precision@5**: relevant results in the top five divided by five.
- **Recall@5**: unique gold anchors retrieved in the top five divided by the number of gold anchors.
- **Recall@10**: unique gold anchors retrieved in the top ten divided by the number of gold anchors.
- **MRR**: reciprocal rank of the first relevant result, averaged over scored cases.
- **nDCG@10**: binary DCG through rank ten divided by the ideal DCG for the case.
- **Hit@10**: percentage of scored questions with at least one relevant result in the top ten.
- **Mean latency** and **p95 latency**: retrieval execution time for each strategy.
- **Document diversity**: mean number of distinct documents represented in retrieved results.

`Hit@10` and `Recall@10` answer different questions. A query can have Hit@10 = 100% while Recall@10 is lower when at least one relevant anchor is found for every query but not all relevant anchors are recovered.

## Strategy recommendation

007K.1 adds a transparent benchmark score:

`30% nDCG@10 + 25% MRR + 20% Recall@10 + 15% Precision@5 + 10% Hit@10`

The highest score is recommended. Mean latency is used only as a tie-breaker when ordering otherwise equivalent scores; latency is not silently mixed into the quality formula. The UI shows the formula and recommendation reasons.

A more complex method is not forced to win. If Hybrid RRF beats Hybrid + reranking on the measured corpus, the system reports that result as-is.

## LLM operational evaluation

LLM indicators remain derived from persisted chat messages, citations and `llm_call_events`:

- grounded response rate;
- citation coverage;
- citation integrity;
- ungrounded-response rate exposed as a hallucination **proxy**;
- average and p95 generation latency;
- token totals;
- semantic-cache, fallback and citation-repair rates;
- optional estimated spend when token prices are configured.

The hallucination value is explicitly a proxy from the application's grounding validator. It is not a human factuality score.

## Business Quality Intelligence

Missing business evidence never becomes a perfect score.

- Technical score: deterministic Data Quality score.
- Documentary score: document/version findings from the latest technical run.
- Business score: only sourced Agent dimensions that were actually assessed.
- Uncovered business dimensions: `not_assessed`, with no numeric score.
- Decision readiness: 30% technical + 25% documentary + 45% business when all three are available.

Business scores are severity-derived decision indicators, not compliance verdicts. Evidence counts and finding titles remain visible to explain each dimension.
