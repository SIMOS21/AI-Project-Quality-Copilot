"""Construct reranking providers from centralized settings."""

from __future__ import annotations

from app.core.config import Settings
from app.reranking.base import Reranker, RerankerConfigurationError
from app.reranking.local_overlap import LocalOverlapReranker
from app.reranking.nvidia_nim import NvidiaNimReranker


def reranker_is_configured(settings: Settings) -> bool:
    provider = settings.rerank_provider.strip().lower()
    if provider == "none":
        return False
    if provider == "local_overlap":
        return True
    if provider in {"nvidia_nim", "openai_compatible"}:
        key = (
            settings.rerank_api_key.get_secret_value()
            if settings.rerank_api_key is not None
            else ""
        )
        return bool(
            settings.rerank_model.strip()
            and settings.rerank_api_base_url
            and key.strip()
        )
    return False


def get_reranker(settings: Settings) -> Reranker:
    provider = settings.rerank_provider.strip().lower()
    if provider == "local_overlap":
        return LocalOverlapReranker(model=settings.rerank_model)
    if provider in {"nvidia_nim", "openai_compatible"}:
        secret = settings.rerank_api_key.get_secret_value() if settings.rerank_api_key else ""
        return NvidiaNimReranker(
            provider_name=provider,
            model=settings.rerank_model,
            base_url=settings.rerank_api_base_url or "",
            api_key=secret,
            timeout_seconds=settings.rerank_request_timeout_seconds,
        )
    raise RerankerConfigurationError()
