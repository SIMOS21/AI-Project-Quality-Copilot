# Target and Current Architecture

## Frontend

- Next.js
- TypeScript strict mode
- Tailwind CSS
- API client isolated from UI components

## Backend

- FastAPI
- Python 3.11+
- SQLAlchemy 2
- Alembic migrations
- Pydantic settings and schemas
- Thin routes, service-layer business logic, repository-layer persistence

## Data

- PostgreSQL with pgvector enabled
- Redis reserved for asynchronous jobs and caching
- Raw/bronze files in a backend-only storage volume
- Curated/silver extracted text and source-aware chunks in PostgreSQL

## Implemented document pipeline

```text
validated upload
→ immutable raw/bronze version
→ format-specific extractor
→ deterministic normalization
→ source-aware chunking
→ curated/silver persistence
→ processing metrics and events
→ incremental embedding generation
→ pgvector index persistence
```

Implemented extractors:

- PyMuPDF for PDF with page provenance
- python-docx for DOCX paragraphs/tables with heading context
- openpyxl for XLSX sheets and rows
- UTF-8 TXT extractor

## Backend structure

```text
backend/app/
├── api/
├── core/
├── db/
├── ingestion/
├── models/
├── processing/
│   └── extractors/
├── repositories/
├── schemas/
├── services/
├── workers/
└── main.py
```

## Isolation rule

Every project resource is accessed through a verified `project_id`. Curated chunks store `project_id`, `document_id`, and `document_version_id` so later vector search can filter strictly by project and active/current version.

## Versioning rule

Uploading, replacing, deleting, or successfully reprocessing a project document increments `knowledge_base_version`. Later semantic caches must include this version and invalidate incompatible answers.

## Deterministic quality rule

The official compliance score will be calculated by deterministic/hybrid quality rules. The LLM will retrieve evidence and explain results, but will not be the sole scoring authority.

## Deferred components

- Redis-backed asynchronous processing/embedding worker
- Hybrid/semantic retrieval and reranking
- Business-compliance rules and scoring
- RAG chatbot
- Semantic answer cache
- PDF reporting

## Technical data-quality layer (Task 004C)

The ingestion and curated pipeline now feeds a deterministic technical-quality
service. It calculates operational KPIs, evaluates completeness, uniqueness,
freshness, validity and reliability rules, persists findings, and creates
internal alerts for high/critical failures. This layer is intentionally
separate from the future business-compliance engine and does not use an LLM to
calculate its score.

## Embedding layer (Task 006A)

Curated chunks are embedded through a provider-neutral interface. PostgreSQL
stores fixed 1024-dimensional vectors in `chunk_embeddings` and uses an HNSW
cosine index. `embedding_runs` records provider/model identity, scope, counters,
status and safe errors. Incremental matching uses the chunk content SHA-256;
content changes or forced runs replace the vector for the same
chunk/provider/model rather than appending duplicates.

The default `local_hash` adapter supports deterministic development and test
execution without external credentials. OpenAI-compatible adapters support the
configured `openrouter`, `nvidia_nim`, or generic provider identifier. Retrieval
is not exposed in this task and will always filter by verified `project_id`,
active document and eligible version in Task 006B.

