"""Create the configured language-model provider."""

from __future__ import annotations

from app.core.config import Settings
from app.llm.base import LLMProvider, LLMProviderConfigurationError
from app.llm.fallback import FallbackLLMProvider
from app.llm.local_grounded import LocalGroundedProvider
from app.llm.openai_compatible import OpenAICompatibleChatProvider


def _external_provider(
    *,
    provider: str,
    model: str,
    base_url: str | None,
    api_key: str | None,
    settings: Settings,
) -> LLMProvider:
    if provider == "openrouter":
        return OpenAICompatibleChatProvider(
            provider=provider,
            model=model,
            base_url=base_url or "https://openrouter.ai/api/v1",
            api_key=api_key,
            timeout_seconds=settings.llm_request_timeout_seconds,
            temperature=settings.llm_temperature,
            max_output_tokens=settings.llm_max_output_tokens,
            site_url=settings.openrouter_site_url,
            app_title=settings.openrouter_app_title,
            max_retries=settings.llm_max_retries,
            retry_backoff_seconds=settings.llm_retry_backoff_seconds,
        )
    if provider == "nvidia_nim":
        return OpenAICompatibleChatProvider(
            provider=provider,
            model=model,
            base_url=base_url or "https://integrate.api.nvidia.com/v1",
            api_key=api_key,
            timeout_seconds=settings.llm_request_timeout_seconds,
            temperature=settings.llm_temperature,
            max_output_tokens=settings.llm_max_output_tokens,
            max_retries=settings.llm_max_retries,
            retry_backoff_seconds=settings.llm_retry_backoff_seconds,
        )
    if provider == "openai_compatible":
        return OpenAICompatibleChatProvider(
            provider=provider,
            model=model,
            base_url=base_url,
            api_key=api_key,
            timeout_seconds=settings.llm_request_timeout_seconds,
            temperature=settings.llm_temperature,
            max_output_tokens=settings.llm_max_output_tokens,
            max_retries=settings.llm_max_retries,
            retry_backoff_seconds=settings.llm_retry_backoff_seconds,
        )
    raise LLMProviderConfigurationError()


def _provider(
    *,
    provider: str,
    model: str,
    base_url: str | None,
    api_key: str | None,
    settings: Settings,
) -> LLMProvider:
    normalized = provider.strip().lower()
    if normalized == "local_grounded":
        return LocalGroundedProvider(model)
    return _external_provider(
        provider=normalized,
        model=model,
        base_url=base_url,
        api_key=api_key,
        settings=settings,
    )


def get_llm_provider(settings: Settings) -> LLMProvider:
    primary_key = settings.llm_api_key.get_secret_value() if settings.llm_api_key else None
    primary = _provider(
        provider=settings.llm_provider,
        model=settings.llm_model,
        base_url=settings.llm_api_base_url,
        api_key=primary_key,
        settings=settings,
    )

    fallback_name = settings.llm_fallback_provider.strip().lower()
    if fallback_name in {"", "none", settings.llm_provider.strip().lower()}:
        return primary

    fallback_model = settings.llm_fallback_model or settings.llm_model
    fallback_key = (
        settings.llm_fallback_api_key.get_secret_value()
        if settings.llm_fallback_api_key
        else None
    )
    fallback = _provider(
        provider=fallback_name,
        model=fallback_model,
        base_url=settings.llm_fallback_api_base_url,
        api_key=fallback_key,
        settings=settings,
    )
    return FallbackLLMProvider(primary, fallback)
