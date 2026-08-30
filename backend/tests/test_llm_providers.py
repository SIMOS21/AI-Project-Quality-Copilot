"""Language-model provider contract tests."""

from __future__ import annotations

from typing import Any

import httpx
import pytest

from app.llm.base import (
    LLMCompletion,
    LLMMessage,
    LLMProviderConfigurationError,
    LLMProviderError,
)
from app.llm.local_grounded import LocalGroundedProvider
from app.llm.openai_compatible import OpenAICompatibleChatProvider


def test_local_grounded_provider_requires_and_emits_source_markers() -> None:
    provider = LocalGroundedProvider("local-grounded-v1")
    completion = provider.complete(
        [
            LLMMessage(role="system", content="Use sources."),
            LLMMessage(
                role="user",
                content=(
                    'REFERENCE_SOURCES\n<source id="S1" filename="audit.txt">\n'
                    "<content>The action owner is Alice.</content>\n</source>"
                ),
            ),
            LLMMessage(role="user", content="USER_QUESTION\nWho owns the action?"),
        ]
    )
    assert "Alice" in completion.text
    assert "[S1]" in completion.text
    assert completion.provider == "local_grounded"


def test_openai_compatible_chat_adapter_sends_expected_request(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[dict[str, Any]] = []

    class FakeResponse:
        @staticmethod
        def raise_for_status() -> None:
            return None

        @staticmethod
        def json() -> dict[str, Any]:
            return {
                "choices": [{"message": {"content": "Grounded answer [S1]"}}],
                "usage": {"prompt_tokens": 12, "completion_tokens": 5},
            }

    class FakeClient:
        def __init__(self, *, timeout: float) -> None:
            calls.append({"timeout": timeout})

        def __enter__(self) -> "FakeClient":
            return self

        def __exit__(self, *_: object) -> None:
            return None

        def post(self, url: str, **kwargs: Any) -> FakeResponse:
            calls.append({"url": url, **kwargs})
            return FakeResponse()

    monkeypatch.setattr(httpx, "Client", FakeClient)
    provider = OpenAICompatibleChatProvider(
        provider="openrouter",
        model="provider/model",
        base_url="https://openrouter.ai/api/v1/",
        api_key="secret-key",
        timeout_seconds=17,
        temperature=0.1,
        max_output_tokens=512,
        site_url="https://quality.example",
        app_title="Quality Copilot",
    )
    completion = provider.complete([LLMMessage(role="user", content="Question")])

    assert completion.text == "Grounded answer [S1]"
    assert completion.prompt_tokens == 12
    request = calls[1]
    assert request["url"] == "https://openrouter.ai/api/v1/chat/completions"
    assert request["headers"]["Authorization"] == "Bearer secret-key"
    assert request["headers"]["HTTP-Referer"] == "https://quality.example"
    assert request["json"]["model"] == "provider/model"
    assert request["json"]["stream"] is False


def test_external_chat_provider_requires_configuration_and_fails_safely(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    with pytest.raises(LLMProviderConfigurationError):
        OpenAICompatibleChatProvider(
            provider="nvidia_nim",
            model="model",
            base_url="",
            api_key="",
            timeout_seconds=30,
            temperature=0.1,
            max_output_tokens=100,
        )

    class ErrorClient:
        def __init__(self, *, timeout: float) -> None:
            self.timeout = timeout

        def __enter__(self) -> "ErrorClient":
            return self

        def __exit__(self, *_: object) -> None:
            return None

        def post(self, *_: object, **__: object) -> object:
            raise httpx.ConnectError("secret remote failure")

    monkeypatch.setattr(httpx, "Client", ErrorClient)
    provider = OpenAICompatibleChatProvider(
        provider="nvidia_nim",
        model="model",
        base_url="https://integrate.api.nvidia.com/v1",
        api_key="secret-key",
        timeout_seconds=5,
        temperature=0.1,
        max_output_tokens=100,
    )
    with pytest.raises(LLMProviderError) as raised:
        provider.complete([LLMMessage(role="user", content="Question")])
    assert "secret" not in str(raised.value).lower()


def test_openai_compatible_chat_adapter_accepts_full_endpoint(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    requested_urls: list[str] = []

    class FakeResponse:
        @staticmethod
        def raise_for_status() -> None:
            return None

        @staticmethod
        def json() -> dict[str, Any]:
            return {"choices": [{"message": {"content": "Answer [S1]"}}]}

    class FakeClient:
        def __init__(self, *, timeout: float) -> None:
            self.timeout = timeout

        def __enter__(self) -> "FakeClient":
            return self

        def __exit__(self, *_: object) -> None:
            return None

        def post(self, url: str, **_: Any) -> FakeResponse:
            requested_urls.append(url)
            return FakeResponse()

    monkeypatch.setattr(httpx, "Client", FakeClient)
    provider = OpenAICompatibleChatProvider(
        provider="openai_compatible",
        model="model",
        base_url="https://provider.example/v1/chat/completions",
        api_key="secret-key",
        timeout_seconds=5,
        temperature=0.1,
        max_output_tokens=100,
    )
    provider.complete([LLMMessage(role="user", content="Question")])
    assert requested_urls == ["https://provider.example/v1/chat/completions"]


def test_openai_compatible_retries_transient_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls = 0

    class FakeResponse:
        def __init__(self, status_code: int) -> None:
            self.status_code = status_code
            self.headers: dict[str, str] = {}

        def raise_for_status(self) -> None:
            return None

        def json(self) -> dict[str, Any]:
            return {
                "id": "generation-1",
                "choices": [{"message": {"content": "Recovered [S1]"}}],
                "usage": {
                    "prompt_tokens": 10,
                    "completion_tokens": 4,
                    "total_tokens": 14,
                },
            }

    class FakeClient:
        def __init__(self, *, timeout: float) -> None:
            self.timeout = timeout

        def __enter__(self) -> "FakeClient":
            return self

        def __exit__(self, *_: object) -> None:
            return None

        def post(self, *_: object, **__: object) -> FakeResponse:
            nonlocal calls
            calls += 1
            return FakeResponse(503 if calls == 1 else 200)

    monkeypatch.setattr(httpx, "Client", FakeClient)
    monkeypatch.setattr("app.llm.openai_compatible.time.sleep", lambda _: None)
    provider = OpenAICompatibleChatProvider(
        provider="openrouter",
        model="provider/model",
        base_url="https://openrouter.ai/api/v1",
        api_key="secret-key",
        timeout_seconds=5,
        temperature=0.1,
        max_output_tokens=100,
        max_retries=2,
        retry_backoff_seconds=0,
    )
    completion = provider.complete([LLMMessage(role="user", content="Question")])
    assert calls == 2
    assert completion.text == "Recovered [S1]"
    assert completion.retry_count == 1
    assert completion.total_tokens == 14
    assert completion.generation_id == "generation-1"


def test_fallback_provider_uses_secondary_after_primary_failure() -> None:
    from app.llm.fallback import FallbackLLMProvider

    class FailingProvider:
        identity = type("Identity", (), {"provider": "primary", "model": "p"})()

        def complete(self, messages: list[LLMMessage]) -> LLMCompletion:
            raise LLMProviderError()

    class WorkingProvider:
        identity = type("Identity", (), {"provider": "fallback", "model": "f"})()

        def complete(self, messages: list[LLMMessage]) -> LLMCompletion:
            return LLMCompletion(text="Fallback [S1]", provider="fallback", model="f")

    provider = FallbackLLMProvider(FailingProvider(), WorkingProvider())
    completion = provider.complete([LLMMessage(role="user", content="Question")])
    assert completion.provider == "fallback"
    assert completion.fallback_used is True


def test_openai_compatible_surfaces_retry_after_on_rate_limit(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.llm.base import LLMProviderRateLimitError

    class FakeResponse:
        status_code = 429
        headers = {"Retry-After": "7"}

        @staticmethod
        def json() -> dict[str, object]:
            return {}

    class FakeClient:
        def __init__(self, *, timeout: float) -> None:
            self.timeout = timeout

        def __enter__(self) -> "FakeClient":
            return self

        def __exit__(self, *_: object) -> None:
            return None

        def post(self, *_: object, **__: object) -> FakeResponse:
            return FakeResponse()

    monkeypatch.setattr(httpx, "Client", FakeClient)
    provider = OpenAICompatibleChatProvider(
        provider="openrouter",
        model="provider/model",
        base_url="https://openrouter.ai/api/v1",
        api_key="secret-key",
        timeout_seconds=5,
        temperature=0.1,
        max_output_tokens=100,
        max_retries=0,
    )

    with pytest.raises(LLMProviderRateLimitError) as captured:
        provider.complete([LLMMessage(role="user", content="Question")])

    assert captured.value.retry_after_seconds == 7


def test_openai_compatible_classifies_authentication_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.llm.base import LLMProviderAuthenticationError

    class FakeResponse:
        status_code = 401
        headers: dict[str, str] = {}

        @staticmethod
        def json() -> dict[str, object]:
            return {}

    class FakeClient:
        def __init__(self, *, timeout: float) -> None:
            self.timeout = timeout

        def __enter__(self) -> "FakeClient":
            return self

        def __exit__(self, *_: object) -> None:
            return None

        def post(self, *_: object, **__: object) -> FakeResponse:
            return FakeResponse()

    monkeypatch.setattr(httpx, "Client", FakeClient)
    provider = OpenAICompatibleChatProvider(
        provider="nvidia_nim",
        model="model",
        base_url="https://integrate.api.nvidia.com/v1",
        api_key="secret-key",
        timeout_seconds=5,
        temperature=0.1,
        max_output_tokens=100,
        max_retries=0,
    )

    with pytest.raises(LLMProviderAuthenticationError):
        provider.complete([LLMMessage(role="user", content="Question")])
