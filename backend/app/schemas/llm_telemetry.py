"""Public LLM usage and reliability telemetry schemas."""

from __future__ import annotations

from pydantic import BaseModel, Field


class ProviderTelemetryPublic(BaseModel):
    provider: str
    model: str
    requests: int
    failures: int
    cache_hits: int
    fallback_uses: int
    citation_repairs: int
    prompt_tokens: int
    completion_tokens: int
    average_latency_ms: float | None


class LLMChatTelemetryPublic(BaseModel):
    period_days: int = Field(ge=1, le=90)
    total_requests: int
    completed_requests: int
    failed_requests: int
    cache_hits: int
    cache_hit_rate_pct: float
    fallback_uses: int
    citation_repairs: int
    total_prompt_tokens: int
    total_completion_tokens: int
    average_latency_ms: float | None
    providers: list[ProviderTelemetryPublic]
