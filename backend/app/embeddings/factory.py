"""Embedding provider factory."""

from __future__ import annotations

from app.core.config import Settings
from app.embeddings.base import EmbeddingProvider, EmbeddingProviderConfigurationError
from app.embeddings.local_hash import LocalHashEmbeddingProvider
from app.embeddings.openai_compatible import OpenAICompatibleEmbeddingProvider

_EXTERNAL_PROVIDERS = {"openai_compatible", "openrouter", "nvidia_nim"}


def get_embedding_provider(
    settings: Settings, *, timeout_seconds: float | None = None
) -> EmbeddingProvider:
    provider = settings.embedding_provider.strip().lower()
    if provider == "local_hash":
        return LocalHashEmbeddingProvider(
            model=settings.embedding_model,
            dimensions=settings.embedding_dimensions,
        )
    if provider in _EXTERNAL_PROVIDERS:
        key = settings.embedding_api_key.get_secret_value() if settings.embedding_api_key else ""
        return OpenAICompatibleEmbeddingProvider(
            provider_name=provider,
            model=settings.embedding_model,
            dimensions=settings.embedding_dimensions,
            base_url=settings.embedding_api_base_url or "",
            api_key=key,
            timeout_seconds=(
                timeout_seconds
                if timeout_seconds is not None
                else settings.embedding_request_timeout_seconds
            ),
        )
    raise EmbeddingProviderConfigurationError()


def embedding_provider_is_configured(settings: Settings) -> bool:
    provider = settings.embedding_provider.strip().lower()
    if provider == "local_hash":
        return True
    if provider not in _EXTERNAL_PROVIDERS:
        return False
    key = (
        settings.embedding_api_key.get_secret_value()
        if settings.embedding_api_key is not None
        else ""
    )
    return bool(
        settings.embedding_api_base_url
        and key.strip()
        and settings.embedding_model.strip()
    )
