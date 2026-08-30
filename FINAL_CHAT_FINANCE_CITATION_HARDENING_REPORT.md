# Final Chat finance & citation hardening

Date: 2026-08-28

## Scope

This final hardening is deliberately limited to the Chat layer. Retrieval, embeddings, reranking, Agent, Evaluation and Actions logic were not modified.

## Fix 1 — financial amount / percentage integrity

A multi-year disbursement question could be grounded on the correct ISR rows while the LLM still interpreted the `Disbursed` monetary amount as a percentage and recomputed `Undisbursed` incorrectly.

The final implementation now:

- detects explicit multi-period disbursement comparisons;
- parses only retrieved `Disbursements (by loan)` numeric rows;
- preserves the documented semantic column order `Original, Revised, Cancelled, Disbursed, Undisbursed, % Disbursed`;
- generates the year-by-year comparison deterministically from the retrieved evidence;
- never hard-codes P172926 financial values;
- bypasses semantic-cache answers for this narrow query class so an older incorrect cached answer cannot be reused;
- keeps normal LLM generation for other Chat requests;
- adds a general prompt rule preventing monetary amounts from being converted into percentages on other finance questions.

For the validated P172926 evidence, the expected timeline is therefore reconstructed from the source rows as:

- 2022: 81.46 M USD disbursed / 261.63 M USD undisbursed / 24%
- 2023: 97.71 M USD disbursed / 245.17 M USD undisbursed / 28%
- 2024: 106.40 M USD disbursed / 236.23 M USD undisbursed / 31.05%
- 2025: 106.40 M USD disbursed / 236.23 M USD undisbursed / 31.05%

These numbers are test fixtures reflecting the already validated source rows; the production code contains no project-specific amount constants.

## Fix 2 — citation presentation

Provider-generated trailing lines such as `Sources used: [S1], [S2]` are now removed when the user did not explicitly request a bibliography, because the UI already renders authoritative source cards.

The UI label `Citations réparées` is replaced by the product-oriented `Citations vérifiées` after successful grounding validation.

For deterministic financial timelines the UI displays `Données financières vérifiées`, and the generation panel no longer leaks an internal response-path identifier when no provider latency exists.

## Validation performed

- Python compilation of `backend/app/services/chat_service.py`: PASS.
- Python compile-all of backend application and tests: PASS.
- Isolated regression execution of the financial row parser and deterministic timeline: PASS.
- Verified that 81.46 and 97.71 remain monetary amounts, not percentages: PASS.
- Verified expected 2022/2023/2024/2025 timeline rendering: PASS.
- Verified plain `Sources used:` suffix removal: PASS.
- Frontend change is limited to JSX labels/rendering expressions; no dependency or API contract change.

Full pytest execution was not available in the artifact runtime because external package installation is disabled; the project should still be rebuilt and exercised through Docker in the target environment as the final acceptance step.
