"""Application configuration loaded from environment variables."""

from functools import lru_cache

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Centralized application settings.

    All values can be overridden via environment variables or a `.env`
    file. This module is the single source of truth for configuration;
    no other module should read `os.environ` directly.
    """

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # General
    app_name: str = Field(default="AI Project Quality Copilot API")
    environment: str = Field(default="development")
    api_v1_prefix: str = Field(default="/api/v1")
    debug: bool = Field(default=True)

    # Database
    database_url: str = Field(
        default="postgresql+psycopg://postgres:postgres@localhost:5432/quality_copilot"
    )

    # Redis
    redis_url: str = Field(default="redis://localhost:6379/0")

    # CORS
    cors_origins: list[str] = Field(default_factory=lambda: ["http://localhost:3000"])

    # Logging
    log_level: str = Field(default="INFO")

    # Security
    #
    # `jwt_secret_key` has no default: the application must refuse to
    # start rather than run with a weak, hardcoded production secret.
    # `.env.example` provides a clearly marked development-only
    # placeholder; production deployments must set their own value.
    jwt_secret_key: str
    jwt_algorithm: str = Field(default="HS256")
    access_token_expire_minutes: int = Field(default=60)
    password_min_length: int = Field(default=12)

    # Raw/bronze document ingestion
    raw_storage_root: str = Field(default="/app/storage/raw")
    max_upload_size_bytes: int = Field(default=26_214_400, gt=0)
    max_archive_entries: int = Field(default=5_000, gt=0)
    max_archive_uncompressed_bytes: int = Field(default=104_857_600, gt=0)

    # Curated/silver processing
    max_pdf_pages: int = Field(default=2_000, gt=0)
    max_docx_units: int = Field(default=100_000, gt=0)
    max_xlsx_sheets: int = Field(default=200, gt=0)
    max_xlsx_rows: int = Field(default=100_000, gt=0)
    max_extracted_characters: int = Field(default=5_000_000, gt=0)
    chunk_size_chars: int = Field(default=1_200, ge=200, le=10_000)
    chunk_overlap_chars: int = Field(default=150, ge=0, le=2_000)

    # Technical data-quality assessment
    quality_freshness_days: int = Field(default=90, ge=1, le=3_650)
    quality_event_window_days: int = Field(default=30, ge=1, le=365)
    quality_max_ingestion_error_rate_pct: float = Field(default=10.0, ge=0, le=100)
    quality_max_processing_failure_rate_pct: float = Field(default=10.0, ge=0, le=100)

    # Embeddings and pgvector indexing
    # The first production schema intentionally fixes vectors at 1024 dimensions.
    # Changing this value requires a database migration and a full reindex.
    embedding_provider: str = Field(default="local_hash")
    embedding_model: str = Field(default="local-hash-v1", min_length=1, max_length=200)
    embedding_dimensions: int = Field(default=1024, ge=1024, le=1024)
    embedding_api_base_url: str | None = Field(default=None)
    embedding_api_key: SecretStr | None = Field(default=None)
    embedding_request_timeout_seconds: float = Field(default=30.0, gt=0, le=300)
    embedding_batch_size: int = Field(default=32, ge=1, le=256)
    embedding_max_chunks_per_run: int = Field(default=5_000, ge=1, le=100_000)
    embedding_max_input_chars: int = Field(default=20_000, ge=100, le=200_000)

    # Hybrid retrieval
    retrieval_default_top_k: int = Field(default=8, ge=1, le=50)
    retrieval_max_top_k: int = Field(default=50, ge=1, le=100)
    retrieval_default_candidate_k: int = Field(default=40, ge=1, le=200)
    retrieval_max_candidate_k: int = Field(default=200, ge=1, le=500)
    retrieval_rrf_k: int = Field(default=60, ge=1, le=1_000)
    retrieval_vector_weight: float = Field(default=1.0, gt=0, le=10)
    retrieval_lexical_weight: float = Field(default=1.0, gt=0, le=10)
    retrieval_max_query_chars: int = Field(default=2_000, ge=10, le=20_000)
    retrieval_max_result_chars: int = Field(default=5_000, ge=200, le=50_000)

    # Optional second-stage reranking. NVIDIA NeMo Retriever NIM exposes
    # an OpenAI-compatible /v1/ranking endpoint. Keep disabled by default.
    rerank_provider: str = Field(default="none")
    rerank_model: str = Field(
        default="nvidia/llama-3.2-nemoretriever-500m-rerank-v2",
        min_length=1,
        max_length=200,
    )
    rerank_api_base_url: str | None = Field(default=None)
    rerank_api_key: SecretStr | None = Field(default=None)
    rerank_request_timeout_seconds: float = Field(default=30.0, gt=0, le=300)
    rerank_max_candidates: int = Field(default=50, ge=1, le=512)
    rerank_max_passage_chars: int = Field(default=20_000, ge=100, le=200_000)

    # Grounded RAG chat
    llm_provider: str = Field(default="local_grounded")
    llm_model: str = Field(default="local-grounded-v1", min_length=1, max_length=200)
    llm_api_base_url: str | None = Field(default=None)
    llm_api_key: SecretStr | None = Field(default=None)
    llm_request_timeout_seconds: float = Field(default=60.0, gt=0, le=300)
    llm_temperature: float = Field(default=0.1, ge=0.0, le=2.0)
    llm_max_output_tokens: int = Field(default=900, ge=64, le=8_192)
    chat_max_question_chars: int = Field(default=4_000, ge=10, le=20_000)
    chat_max_context_chars: int = Field(default=24_000, ge=1_000, le=200_000)
    chat_max_history_messages: int = Field(default=12, ge=0, le=100)
    chat_max_messages_per_conversation: int = Field(default=200, ge=2, le=5_000)
    chat_default_top_k: int = Field(default=8, ge=1, le=50)
    chat_max_top_k: int = Field(default=20, ge=1, le=100)
    openrouter_site_url: str | None = Field(default=None)
    openrouter_app_title: str | None = Field(default="AI Project Quality Copilot")

    # Administrator bootstrap (used only by `app.cli.create_admin`)
    initial_admin_full_name: str | None = Field(default=None)
    initial_admin_email: str | None = Field(default=None)
    initial_admin_password: str | None = Field(default=None)


@lru_cache
def get_settings() -> Settings:
    """Return a cached Settings instance.

    Cached with `lru_cache` so environment parsing happens once per
    process instead of on every request.
    """
    return Settings()
