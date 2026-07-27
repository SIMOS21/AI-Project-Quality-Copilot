"""Create the configured language-model provider."""

from __future__ import annotations

from app.core.config import Settings
from app.llm.base import LLMProvider, LLMProviderConfigurationError
from app.llm.local_grounded import LocalGroundedProvider
from app.llm.openai_compatible import OpenAICompatibleChatProvider


def get_llm_provider(settings: Settings) -> LLMProvider:
    provider = settings.llm_provider.strip().lower()
    if provider == "local_grounded":
        return LocalGroundedProvider(settings.llm_model)

    api_key = settings.llm_api_key.get_secret_value() if settings.llm_api_key else None
    if provider == "openrouter":
        return OpenAICompatibleChatProvider(
            provider=provider,
            model=settings.llm_model,
            base_url=settings.llm_api_base_url or "https://openrouter.ai/api/v1",
            api_key=api_key,
            timeout_seconds=settings.llm_request_timeout_seconds,
            temperature=settings.llm_temperature,
            max_output_tokens=settings.llm_max_output_tokens,
            site_url=settings.openrouter_site_url,
            app_title=settings.openrouter_app_title,
        )
    if provider == "nvidia_nim":
        return OpenAICompatibleChatProvider(
            provider=provider,
            model=settings.llm_model,
            base_url=settings.llm_api_base_url or "https://integrate.api.nvidia.com/v1",
            api_key=api_key,
            timeout_seconds=settings.llm_request_timeout_seconds,
            temperature=settings.llm_temperature,
            max_output_tokens=settings.llm_max_output_tokens,
        )
    if provider == "openai_compatible":
        return OpenAICompatibleChatProvider(
            provider=provider,
            model=settings.llm_model,
            base_url=settings.llm_api_base_url,
            api_key=api_key,
            timeout_seconds=settings.llm_request_timeout_seconds,
            temperature=settings.llm_temperature,
            max_output_tokens=settings.llm_max_output_tokens,
        )
    raise LLMProviderConfigurationError()
