-- Enables the pgvector extension used for embedding storage and
-- similarity search by the RAG chatbot and semantic answer cache in
-- later tasks. Safe to re-run: CREATE EXTENSION IF NOT EXISTS is
-- idempotent.
CREATE EXTENSION IF NOT EXISTS vector;
