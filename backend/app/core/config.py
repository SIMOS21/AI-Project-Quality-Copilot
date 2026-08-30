"""Application configuration loaded from environment variables."""

from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr, model_validator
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
    app_release: str = Field(default="008", min_length=1, max_length=64)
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

    # Upload security / quarantine inspection
    file_security_scan_enabled: bool = Field(default=True)
    file_security_max_inspection_bytes: int = Field(default=33_554_432, gt=0)
    file_security_clamav_mode: Literal["disabled", "optional", "required"] = Field(
        default="disabled"
    )
    clamav_host: str = Field(default="clamav")
    clamav_port: int = Field(default=3310, ge=1, le=65_535)
    clamav_timeout_seconds: float = Field(default=5.0, gt=0, le=120)

    # Conversation file attachments
    chat_attachment_max_size_bytes: int = Field(default=10_485_760, gt=0)
    chat_attachment_max_files_per_conversation: int = Field(default=20, ge=1, le=200)
    chat_attachment_max_files_per_message: int = Field(default=5, ge=1, le=20)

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
    # Release 008 production is migrated to 2048 dimensions, but local/test
    # providers remain configurable so the deterministic 1024-dimension test
    # fixtures and isolated development environments continue to work. The
    # production validator below still hard-requires 2048 for NVIDIA.
    embedding_provider: str = Field(default="local_hash")
    embedding_model: str = Field(default="local-hash-v1", min_length=1, max_length=200)
    embedding_dimensions: int = Field(default=2048, ge=64, le=4096)
    embedding_api_base_url: str | None = Field(default=None)
    embedding_api_key: SecretStr | None = Field(default=None)
    embedding_request_timeout_seconds: float = Field(default=30.0, gt=0, le=300)
    # Interactive retrieval must fail fast while document indexing may keep
    # the longer provider timeout.
    embedding_query_timeout_seconds: float = Field(default=12.0, gt=0, le=60)
    embedding_query_circuit_breaker_seconds: float = Field(
        default=60.0, ge=5, le=600
    )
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
    retrieval_query_expansion_enabled: bool = Field(default=True)
    retrieval_query_max_variants: int = Field(default=6, ge=1, le=12)
    retrieval_diversity_per_document: int = Field(default=2, ge=1, le=10)
    retrieval_complex_top_k: int = Field(default=12, ge=4, le=50)
    retrieval_complex_candidate_k: int = Field(default=80, ge=10, le=500)

    # Optional second-stage reranking. NVIDIA NeMo Retriever NIM exposes
    # a model-specific /v1/retrieval/.../reranking endpoint. Keep disabled by default.
    rerank_provider: str = Field(default="none")
    rerank_model: str = Field(
        default="nvidia/llama-nemotron-rerank-vl-1b-v2",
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
    llm_max_output_tokens: int = Field(default=2_800, ge=64, le=8_192)
    chat_max_question_chars: int = Field(default=4_000, ge=10, le=20_000)
    chat_max_context_chars: int = Field(default=24_000, ge=1_000, le=200_000)
    chat_max_history_messages: int = Field(default=12, ge=0, le=100)
    chat_max_messages_per_conversation: int = Field(default=200, ge=2, le=5_000)
    chat_default_top_k: int = Field(default=8, ge=1, le=50)
    chat_max_top_k: int = Field(default=20, ge=1, le=100)
    openrouter_site_url: str | None = Field(default=None)
    openrouter_app_title: str | None = Field(default="AI Project Quality Copilot")

    # Controlled agent mission orchestration
    # Unit tests keep synchronous execution by default; Docker production-like
    # deployments explicitly enable the Redis-backed worker.
    agent_async_enabled: bool = Field(default=False)
    agent_queue_key: str = Field(default="aqc:agent:runs", min_length=3, max_length=200)
    agent_worker_poll_seconds: int = Field(default=5, ge=1, le=60)
    agent_worker_concurrency: int = Field(default=2, ge=1, le=8)
    agent_run_timeout_seconds: int = Field(default=900, ge=30, le=86_400)
    agent_stale_heartbeat_seconds: int = Field(default=180, ge=30, le=3_600)
    agent_worker_heartbeat_key: str = Field(
        default="aqc:agent:worker:heartbeat", min_length=3, max_length=200
    )
    agent_worker_heartbeat_ttl_seconds: int = Field(default=30, ge=10, le=300)

    # Task 006D: provider resilience, grounding repair, quotas, cache and telemetry
    llm_max_retries: int = Field(default=2, ge=0, le=5)
    llm_retry_backoff_seconds: float = Field(default=0.5, ge=0.0, le=10.0)
    llm_fallback_provider: str = Field(default="none")
    llm_fallback_model: str | None = Field(default=None, max_length=200)
    llm_fallback_api_base_url: str | None = Field(default=None)
    llm_fallback_api_key: SecretStr | None = Field(default=None)
    chat_citation_repair_attempts: int = Field(default=1, ge=0, le=2)

    chat_quota_enabled: bool = Field(default=False)
    chat_quota_requests_per_hour: int = Field(default=120, ge=1, le=10_000)
    chat_quota_tokens_per_day: int = Field(default=1_000_000, ge=1_000, le=100_000_000)
    chat_quota_fail_open: bool = Field(default=False)

    chat_semantic_cache_enabled: bool = Field(default=False)
    chat_semantic_cache_ttl_seconds: int = Field(default=3_600, ge=60, le=604_800)
    chat_semantic_cache_similarity_threshold: float = Field(default=0.92, ge=0.0, le=1.0)
    chat_semantic_cache_max_entries: int = Field(default=200, ge=1, le=5_000)
    chat_semantic_cache_fail_open: bool = Field(default=False)

    chat_stream_chunk_chars: int = Field(default=96, ge=16, le=1_024)
    llm_telemetry_enabled: bool = Field(default=True)

    # Evaluation cost model (optional, USD per million tokens).
    evaluation_llm_input_cost_per_million: float | None = Field(default=None, ge=0)
    evaluation_llm_output_cost_per_million: float | None = Field(default=None, ge=0)

    @model_validator(mode="after")
    def validate_production_security(self) -> "Settings":
        """Fail closed on unsafe production configuration.

        Development and test environments keep their current convenience
        defaults. Only ENVIRONMENT=production activates these hard gates.
        """
        if self.environment.strip().lower() != "production":
            return self

        issues: list[str] = []
        secret = self.jwt_secret_key.strip()
        lowered_secret = secret.lower()

        if self.debug:
            issues.append("DEBUG must be false in production")
        if len(secret) < 48 or any(
            marker in lowered_secret
            for marker in ("dev-only-placeholder", "change_me", "change-me", "replace-me")
        ):
            issues.append("JWT_SECRET_KEY must be a unique secret of at least 48 characters")
        if not self.cors_origins or "*" in self.cors_origins:
            issues.append("CORS_ORIGINS must explicitly list trusted origins")
        if not self.file_security_scan_enabled:
            issues.append("FILE_SECURITY_SCAN_ENABLED must be true in production")
        if self.file_security_clamav_mode != "required":
            issues.append("FILE_SECURITY_CLAMAV_MODE must be required in production")
        if "postgres:postgres@" in self.database_url.lower():
            issues.append("DATABASE_URL must not use the default postgres/postgres credential")
        if not self.chat_quota_enabled:
            issues.append("CHAT_QUOTA_ENABLED must be true in production")
        elif self.chat_quota_fail_open:
            issues.append("CHAT_QUOTA_FAIL_OPEN must be false in production")
        if not self.agent_async_enabled:
            issues.append("AGENT_ASYNC_ENABLED must be true in production")
        if self.chat_semantic_cache_enabled and self.chat_semantic_cache_fail_open:
            issues.append("CHAT_SEMANTIC_CACHE_FAIL_OPEN must be false in production")

        placeholder_markers = (
            "replace-with", "replace_me", "replace-me", "change_me", "change-me",
            "example-key", "dummy", "placeholder",
        )

        def usable_secret(value: SecretStr | None) -> bool:
            if value is None:
                return False
            raw = value.get_secret_value().strip()
            lowered = raw.lower()
            return bool(raw) and not any(marker in lowered for marker in placeholder_markers)

        # Release 008 has one validated production AI identity. Development keeps
        # provider-neutral adapters, but production must not silently drift to an
        # unbenchmarked model/provider combination.
        embedding_provider = self.embedding_provider.strip().lower()
        if embedding_provider != "nvidia_nim":
            issues.append("EMBEDDING_PROVIDER must be nvidia_nim for release 008 production")
        if self.embedding_model != "nvidia/nemotron-3-embed-1b":
            issues.append("EMBEDDING_MODEL must match the validated release 008 hotfix model")
        if self.embedding_dimensions != 2048:
            issues.append("EMBEDDING_DIMENSIONS must be 2048 for release 008 production")
        if not self.embedding_api_base_url or not usable_secret(self.embedding_api_key):
            issues.append("EMBEDDING provider URL/key must be configured in production")
        elif self.embedding_api_base_url.rstrip("/") != "https://integrate.api.nvidia.com/v1":
            issues.append("EMBEDDING_API_BASE_URL must match the validated NVIDIA endpoint")

        rerank_provider = self.rerank_provider.strip().lower()
        if rerank_provider != "nvidia_nim":
            issues.append("RERANK_PROVIDER must be nvidia_nim for release 008 production")
        if self.rerank_model != "nvidia/llama-nemotron-rerank-vl-1b-v2":
            issues.append("RERANK_MODEL must match the validated release 008 model")
        if not self.rerank_api_base_url or not usable_secret(self.rerank_api_key):
            issues.append("RERANK provider URL/key must be configured in production")
        elif self.rerank_api_base_url.rstrip("/") != "https://ai.api.nvidia.com":
            issues.append("RERANK_API_BASE_URL must match the validated NVIDIA endpoint")

        llm_provider = self.llm_provider.strip().lower()
        if llm_provider != "nvidia_nim":
            issues.append("LLM_PROVIDER must be nvidia_nim for release 008 production")
        if self.llm_model != "nvidia/nemotron-3-nano-30b-a3b":
            issues.append("LLM_MODEL must match the validated release 008 model")
        if not usable_secret(self.llm_api_key):
            issues.append("LLM provider API key must be configured in production")
        if not self.llm_api_base_url:
            issues.append("LLM provider URL must be configured in production")
        elif self.llm_api_base_url.rstrip("/") != "https://integrate.api.nvidia.com/v1":
            issues.append("LLM_API_BASE_URL must match the validated NVIDIA endpoint")

        fallback_provider = self.llm_fallback_provider.strip().lower()
        if fallback_provider != "none":
            issues.append(
                "LLM_FALLBACK_PROVIDER must be none for release 008 production; "
                "an unvalidated fallback could bypass the validated provider path"
            )

        if issues:
            raise ValueError("Unsafe production configuration: " + "; ".join(issues))
        return self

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
