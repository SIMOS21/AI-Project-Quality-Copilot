"""Project-scoped aggregation for LLM call telemetry."""

from __future__ import annotations

import uuid
from collections import defaultdict
from datetime import UTC, datetime, timedelta

from sqlalchemy.orm import Session

from app.models.user import User
from app.repositories.llm_telemetry_repository import LLMTelemetryRepository
from app.schemas.llm_telemetry import LLMChatTelemetryPublic, ProviderTelemetryPublic
from app.services.project_service import get_project


def get_chat_telemetry(
    db: Session,
    *,
    actor: User,
    project_id: uuid.UUID,
    days: int,
) -> LLMChatTelemetryPublic:
    get_project(db, actor=actor, project_id=project_id)
    since = datetime.now(UTC) - timedelta(days=days)
    events = LLMTelemetryRepository(db).list_since(
        project_id=project_id, since=since
    )

    total = len(events)
    completed = sum(event.status != "failed" for event in events)
    failed = sum(event.status == "failed" for event in events)
    cache_hits = sum(event.cache_hit for event in events)
    fallback_uses = sum(event.fallback_used for event in events)
    citation_repairs = sum(event.citation_repaired for event in events)
    prompt_tokens = sum(event.prompt_tokens or 0 for event in events)
    completion_tokens = sum(event.completion_tokens or 0 for event in events)
    latencies = [event.latency_ms for event in events if event.latency_ms is not None]

    grouped: dict[tuple[str, str], list] = defaultdict(list)
    for event in events:
        grouped[(event.provider, event.model)].append(event)

    providers: list[ProviderTelemetryPublic] = []
    for (provider, model), items in sorted(grouped.items()):
        item_latencies = [item.latency_ms for item in items if item.latency_ms is not None]
        providers.append(
            ProviderTelemetryPublic(
                provider=provider,
                model=model,
                requests=len(items),
                failures=sum(item.status == "failed" for item in items),
                cache_hits=sum(item.cache_hit for item in items),
                fallback_uses=sum(item.fallback_used for item in items),
                citation_repairs=sum(item.citation_repaired for item in items),
                prompt_tokens=sum(item.prompt_tokens or 0 for item in items),
                completion_tokens=sum(item.completion_tokens or 0 for item in items),
                average_latency_ms=(
                    round(sum(item_latencies) / len(item_latencies), 2)
                    if item_latencies
                    else None
                ),
            )
        )

    return LLMChatTelemetryPublic(
        period_days=days,
        total_requests=total,
        completed_requests=completed,
        failed_requests=failed,
        cache_hits=cache_hits,
        cache_hit_rate_pct=round((cache_hits / total) * 100, 2) if total else 0.0,
        fallback_uses=fallback_uses,
        citation_repairs=citation_repairs,
        total_prompt_tokens=prompt_tokens,
        total_completion_tokens=completion_tokens,
        average_latency_ms=(round(sum(latencies) / len(latencies), 2) if latencies else None),
        providers=providers,
    )
