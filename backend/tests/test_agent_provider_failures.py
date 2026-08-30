"""Agent provider failure classification and safe API mapping."""

import pytest
from fastapi import HTTPException

from app.api.v1.agents import _raise_agent_error
from app.embeddings.base import (
    EmbeddingProviderAuthenticationError,
    EmbeddingProviderRateLimitError,
)
from app.reranking.base import RerankerUnavailableError
from app.services.agent_service import (
    AgentProviderAuthenticationError,
    AgentProviderRateLimitError,
    AgentProviderUnavailableError,
    AgentServiceError,
    _agent_provider_error,
)


def test_agent_maps_chained_embedding_authentication_failure() -> None:
    low_level = EmbeddingProviderAuthenticationError()
    wrapped = AgentServiceError()
    wrapped.__cause__ = low_level

    mapped = _agent_provider_error(wrapped)

    assert isinstance(mapped, AgentProviderAuthenticationError)
    assert mapped.code == "AGENT_PROVIDER_AUTHENTICATION_FAILED"
    assert "clés API" in mapped.safe_message


def test_agent_maps_provider_rate_limit_and_unavailability() -> None:
    assert isinstance(
        _agent_provider_error(EmbeddingProviderRateLimitError()),
        AgentProviderRateLimitError,
    )
    assert isinstance(
        _agent_provider_error(RerankerUnavailableError()),
        AgentProviderUnavailableError,
    )


@pytest.mark.parametrize(
    ("exc", "status_code"),
    [
        (AgentProviderAuthenticationError(), 503),
        (AgentProviderUnavailableError(), 503),
        (AgentProviderRateLimitError(), 429),
    ],
)
def test_agent_provider_errors_have_actionable_http_status(exc: Exception, status_code: int) -> None:
    with pytest.raises(HTTPException) as caught:
        _raise_agent_error(exc)

    assert caught.value.status_code == status_code
    assert caught.value.detail["code"] == getattr(exc, "code")
    assert caught.value.detail["message"] == getattr(exc, "safe_message")
