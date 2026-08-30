# AI Project Quality Copilot - Final Acceptance

Release: 008
Alembic head: c4f1a8e9d203
Mode: production
Generated: 2026-08-26T14:37:11.3364743+01:00
Passed: 24 | Warnings: 0 | Failed: 0

| Check | Status | Detail |
|---|---|---|
| docker-compose-config | PASS | valid production merged compose |
| docker-services | PASS | all required services running |
| backend-liveness | PASS | release=008 |
| backend-readiness | PASS | database=ok redis=ok |
| frontend-health-release | PASS | release=008 |
| security-headers | PASS | required API headers present |
| alembic-head | PASS | c4f1a8e9d203 (head) |
| pgvector | PASS | vector=0.8.5 |
| production-runtime-hard-gates | PASS | production-hard-gates=ok |
| clamav-connectivity | PASS | clamav=tcp-ok |
| external-ai-provider-smoke | PASS | embedding=ok rerank=ok llm=ok |
| provider-identity-consistency | PASS | backend=worker; 008/nvidia_nim/nvidia/nemotron-3-embed-1b/2048/nvidia_nim/nvidia/llama-nemotron-rerank-vl-1b-v2/nvidia_nim/nvidia/nemotron-3-nano-30b-a3b/2800/none |
| openapi-critical-routes | PASS | 11 critical routes present |
| authentication | PASS | authenticated |
| project-project | PASS | ok |
| project-documents | PASS | ok |
| project-embeddings | PASS | ok |
| project-quality | PASS | ok |
| project-agents | PASS | ok |
| project-evaluation | PASS | ok |
| project-actions | PASS | ok |
| project-governance | PASS | ok |
| project-report-preview | PASS | ok |
| project-acceptance | PASS | ok |
