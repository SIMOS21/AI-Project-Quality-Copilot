"""Task 008 production configuration hard-gate tests."""

import pytest
from pydantic import ValidationError

from app.core.config import Settings


VALID_SECRET = "s" * 64


def _production_settings(**overrides):
    values = {
        "environment": "production",
        "debug": False,
        "jwt_secret_key": VALID_SECRET,
        "cors_origins": ["https://quality.example.com"],
        "file_security_scan_enabled": True,
        "file_security_clamav_mode": "required",
        "chat_quota_enabled": True,
        "chat_quota_fail_open": False,
        "agent_async_enabled": True,
        "database_url": "postgresql+psycopg://aqc:strong-database-secret@db:5432/quality_copilot",
        "embedding_provider": "nvidia_nim",
        "embedding_model": "nvidia/nemotron-3-embed-1b",
        "embedding_api_base_url": "https://integrate.api.nvidia.com/v1",
        "embedding_api_key": "test-external-embedding-secret",
        "rerank_provider": "nvidia_nim",
        "rerank_model": "nvidia/llama-nemotron-rerank-vl-1b-v2",
        "rerank_api_base_url": "https://ai.api.nvidia.com",
        "rerank_api_key": "test-external-rerank-secret",
        "llm_provider": "nvidia_nim",
        "llm_model": "nvidia/nemotron-3-nano-30b-a3b",
        "llm_api_base_url": "https://integrate.api.nvidia.com/v1",
        "llm_api_key": "test-external-llm-secret",
        "chat_semantic_cache_enabled": True,
        "chat_semantic_cache_fail_open": False,
    }
    values.update(overrides)
    return Settings(_env_file=None, **values)


def test_safe_production_configuration_is_accepted() -> None:
    settings = _production_settings()
    assert settings.environment == "production"
    assert settings.debug is False


def test_production_rejects_debug_mode() -> None:
    with pytest.raises(ValidationError, match="DEBUG must be false"):
        _production_settings(debug=True)


def test_production_rejects_development_jwt_secret() -> None:
    with pytest.raises(ValidationError, match="JWT_SECRET_KEY"):
        _production_settings(jwt_secret_key="dev-only-placeholder-not-a-real-production-secret")


def test_production_rejects_wildcard_cors() -> None:
    with pytest.raises(ValidationError, match="CORS_ORIGINS"):
        _production_settings(cors_origins=["*"])


def test_production_requires_clamav_fail_closed() -> None:
    with pytest.raises(ValidationError, match="FILE_SECURITY_CLAMAV_MODE"):
        _production_settings(file_security_clamav_mode="optional")


def test_production_rejects_quota_fail_open() -> None:
    with pytest.raises(ValidationError, match="CHAT_QUOTA_FAIL_OPEN"):
        _production_settings(chat_quota_fail_open=True)


def test_production_rejects_disabled_quota() -> None:
    with pytest.raises(ValidationError, match="CHAT_QUOTA_ENABLED"):
        _production_settings(chat_quota_enabled=False)


def test_production_requires_async_agent_worker() -> None:
    with pytest.raises(ValidationError, match="AGENT_ASYNC_ENABLED"):
        _production_settings(agent_async_enabled=False)


def test_production_rejects_default_database_credential() -> None:
    with pytest.raises(ValidationError, match="DATABASE_URL"):
        _production_settings(
            database_url="postgresql+psycopg://postgres:postgres@db:5432/quality_copilot"
        )


def test_development_keeps_local_convenience_defaults() -> None:
    settings = Settings(
        _env_file=None,
        environment="development",
        debug=True,
        jwt_secret_key="dev-only-placeholder",
    )
    assert settings.environment == "development"


def test_production_requires_external_embedding_provider() -> None:
    with pytest.raises(ValidationError, match="EMBEDDING_PROVIDER"):
        _production_settings(embedding_provider="local_hash")


def test_production_requires_reranker() -> None:
    with pytest.raises(ValidationError, match="RERANK_PROVIDER"):
        _production_settings(rerank_provider="none")


def test_production_requires_external_llm_provider() -> None:
    with pytest.raises(ValidationError, match="LLM_PROVIDER"):
        _production_settings(llm_provider="local_grounded")


def test_production_rejects_placeholder_provider_keys() -> None:
    with pytest.raises(ValidationError, match="EMBEDDING provider URL/key"):
        _production_settings(embedding_api_key="replace-with-your-nvidia-api-key")


def test_production_rejects_semantic_cache_fail_open() -> None:
    with pytest.raises(ValidationError, match="CHAT_SEMANTIC_CACHE_FAIL_OPEN"):
        _production_settings(chat_semantic_cache_fail_open=True)


def test_production_rejects_local_llm_fallback() -> None:
    with pytest.raises(ValidationError, match="LLM_FALLBACK_PROVIDER"):
        _production_settings(llm_fallback_provider="local_grounded")


def test_production_rejects_unvalidated_external_llm_fallback() -> None:
    with pytest.raises(ValidationError, match="LLM_FALLBACK_PROVIDER"):
        _production_settings(llm_fallback_provider="openrouter")


def test_production_rejects_unvalidated_embedding_model() -> None:
    with pytest.raises(ValidationError, match="EMBEDDING_MODEL"):
        _production_settings(embedding_model="nvidia/nv-embedqa-e5-v5")


def test_production_rejects_unvalidated_rerank_model() -> None:
    with pytest.raises(ValidationError, match="RERANK_MODEL"):
        _production_settings(rerank_model="some/other-reranker")


def test_production_rejects_unvalidated_llm_model() -> None:
    with pytest.raises(ValidationError, match="LLM_MODEL"):
        _production_settings(llm_model="some/other-llm")


def test_production_rejects_unvalidated_external_primary_provider() -> None:
    with pytest.raises(ValidationError, match="LLM_PROVIDER"):
        _production_settings(llm_provider="openrouter")


def test_production_rejects_unvalidated_provider_endpoints() -> None:
    with pytest.raises(ValidationError, match="EMBEDDING_API_BASE_URL"):
        _production_settings(embedding_api_base_url="http://example.invalid/v1")
    with pytest.raises(ValidationError, match="RERANK_API_BASE_URL"):
        _production_settings(rerank_api_base_url="https://example.invalid")
    with pytest.raises(ValidationError, match="LLM_API_BASE_URL"):
        _production_settings(llm_api_base_url="https://example.invalid/v1")
