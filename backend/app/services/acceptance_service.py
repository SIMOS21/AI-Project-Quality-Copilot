"""Task 007O non-destructive enterprise acceptance/readiness checks."""

from __future__ import annotations

import time
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.db.redis_client import get_redis_client
from app.models.agent import (
    AgentActionProposal,
    AgentActionStatus,
    AgentRun,
    AgentRunStatus,
)
from app.models.corrective_action import CorrectiveAction, CorrectiveActionStatus
from app.models.data_quality import DataQualityRun, DataQualityRunStatus
from app.models.document import Document, DocumentChunk, DocumentVersion, ProcessingStatus
from app.models.embedding import ChunkEmbedding
from app.models.evaluation import EvaluationRun, EvaluationRunStatus
from app.models.user import User
from app.schemas.acceptance import (
    AcceptanceCheckPublic,
    AcceptanceEvidenceSummary,
    AcceptanceReadinessPublic,
)
from app.services.project_service import get_project


def _check(
    *,
    key: str,
    category: str,
    label: str,
    status: str,
    detail: str,
    blocking: bool = False,
    observed: str | None = None,
    expected: str | None = None,
) -> AcceptanceCheckPublic:
    return AcceptanceCheckPublic(
        key=key,
        category=category,  # type: ignore[arg-type]
        label=label,
        status=status,  # type: ignore[arg-type]
        blocking=blocking,
        detail=detail,
        observed=observed,
        expected=expected,
    )


def _database_and_pgvector_checks(db: Session) -> list[AcceptanceCheckPublic]:
    checks: list[AcceptanceCheckPublic] = []
    try:
        db.execute(text("SELECT 1"))
        checks.append(
            _check(
                key="database",
                category="platform",
                label="PostgreSQL",
                status="passed",
                blocking=True,
                detail="La base de données répond aux requêtes de contrôle.",
                observed="reachable",
                expected="reachable",
            )
        )
    except Exception:
        checks.append(
            _check(
                key="database",
                category="platform",
                label="PostgreSQL",
                status="failed",
                blocking=True,
                detail="La base de données est indisponible.",
                observed="unreachable",
                expected="reachable",
            )
        )
        return checks

    dialect = db.get_bind().dialect.name
    if dialect != "postgresql":
        checks.append(
            _check(
                key="pgvector",
                category="platform",
                label="Extension pgvector",
                status="not_applicable",
                detail="Contrôle pgvector réservé à PostgreSQL; environnement de test détecté.",
                observed=dialect,
                expected="postgresql + vector",
            )
        )
        return checks

    try:
        version = db.execute(
            text("SELECT extversion FROM pg_extension WHERE extname='vector'")
        ).scalar_one_or_none()
    except Exception:
        version = None
    checks.append(
        _check(
            key="pgvector",
            category="platform",
            label="Extension pgvector",
            status="passed" if version else "failed",
            blocking=True,
            detail=(
                "pgvector est disponible pour la recherche sémantique."
                if version
                else "L'extension pgvector requise n'est pas disponible."
            ),
            observed=str(version or "missing"),
            expected="installed",
        )
    )
    return checks


def _redis_worker_checks(settings: Settings) -> list[AcceptanceCheckPublic]:
    checks: list[AcceptanceCheckPublic] = []
    try:
        client = get_redis_client()
        redis_ok = bool(client.ping())
    except Exception:
        client = None
        redis_ok = False

    checks.append(
        _check(
            key="redis",
            category="platform",
            label="Redis",
            status="passed" if redis_ok else "failed",
            blocking=True,
            detail=(
                "Redis répond et peut supporter cache, quotas et orchestration Agent."
                if redis_ok
                else "Redis est indisponible; plusieurs fonctions asynchrones seraient dégradées."
            ),
            observed="reachable" if redis_ok else "unreachable",
            expected="reachable",
        )
    )

    if not settings.agent_async_enabled:
        checks.append(
            _check(
                key="agent_worker",
                category="operations",
                label="Worker Agent",
                status="not_applicable",
                detail="L'exécution Agent asynchrone est désactivée dans cet environnement.",
                observed="async disabled",
                expected="enabled in Docker deployment",
            )
        )
        return checks

    if not redis_ok or client is None:
        checks.append(
            _check(
                key="agent_worker",
                category="operations",
                label="Worker Agent",
                status="failed",
                blocking=True,
                detail="Le heartbeat du worker ne peut pas être vérifié sans Redis.",
                observed="unknown",
                expected="fresh heartbeat",
            )
        )
        return checks

    try:
        raw = client.get(settings.agent_worker_heartbeat_key)
        queue_depth = int(client.llen(settings.agent_queue_key))
        heartbeat = float(raw.decode() if isinstance(raw, bytes) else raw) if raw else None
        age = max(0.0, time.time() - heartbeat) if heartbeat is not None else None
        worker_ok = age is not None and age <= settings.agent_worker_heartbeat_ttl_seconds
        observed = (
            f"heartbeat {age:.1f}s ago; queue={queue_depth}"
            if age is not None
            else f"heartbeat missing; queue={queue_depth}"
        )
    except Exception:
        worker_ok = False
        observed = "heartbeat check failed"

    checks.append(
        _check(
            key="agent_worker",
            category="operations",
            label="Worker Agent",
            status="passed" if worker_ok else "failed",
            blocking=True,
            detail=(
                "Le worker asynchrone publie un heartbeat récent."
                if worker_ok
                else "Aucun heartbeat récent du worker Agent n'a été observé."
            ),
            observed=observed,
            expected=f"heartbeat <= {settings.agent_worker_heartbeat_ttl_seconds}s",
        )
    )
    return checks


def _configuration_checks(settings: Settings) -> list[AcceptanceCheckPublic]:
    checks: list[AcceptanceCheckPublic] = []
    secret_lower = settings.jwt_secret_key.lower()
    weak_secret = (
        len(settings.jwt_secret_key) < 32
        or "dev-only" in secret_lower
        or "test-only" in secret_lower
        or "placeholder" in secret_lower
    )
    checks.append(
        _check(
            key="jwt_secret",
            category="governance",
            label="Secret JWT",
            status="warning" if weak_secret else "passed",
            detail=(
                "Un secret de développement est détecté; utilisez un secret aléatoire "
                "avant exposition réseau."
                if weak_secret
                else "Le secret JWT n'utilise pas les marqueurs de développement connus."
            ),
            observed="development-like" if weak_secret else "custom secret",
            expected="custom secret >= 32 chars",
        )
    )

    debug_warning = settings.debug and settings.environment.lower() != "development"
    checks.append(
        _check(
            key="debug_mode",
            category="governance",
            label="Mode debug",
            status="warning" if debug_warning else "passed",
            detail=(
                "Le mode debug doit être désactivé hors environnement de développement."
                if debug_warning
                else "La configuration debug est cohérente avec l'environnement déclaré."
            ),
            observed=f"environment={settings.environment}; debug={settings.debug}",
            expected="debug=false outside development",
        )
    )

    scanner_ok = settings.file_security_scan_enabled
    clamav_ok = settings.file_security_clamav_mode in {"optional", "required"}
    checks.append(
        _check(
            key="secure_ingestion",
            category="governance",
            label="Ingestion sécurisée",
            status="passed" if scanner_ok and clamav_ok else "warning",
            detail=(
                "Inspection de fichiers et intégration ClamAV sont configurées."
                if scanner_ok and clamav_ok
                else "L'inspection applicative reste active mais ClamAV n'est pas imposé "
                "dans ce profil."
            ),
            observed=f"scan={scanner_ok}; clamav={settings.file_security_clamav_mode}",
            expected="scan=true; clamav optional|required",
        )
    )
    return checks


def _project_evidence(
    db: Session, project_id: uuid.UUID, settings: Settings
) -> AcceptanceEvidenceSummary:
    current_join = (
        (DocumentVersion.document_id == Document.id)
        & (DocumentVersion.version_number == Document.current_version)
    )
    active_documents = int(
        db.execute(
            select(func.count()).select_from(Document).where(
                Document.project_id == project_id,
                Document.is_active.is_(True),
            )
        ).scalar_one()
    )
    processed_documents = int(
        db.execute(
            select(func.count())
            .select_from(Document)
            .join(DocumentVersion, current_join)
            .where(
                Document.project_id == project_id,
                Document.is_active.is_(True),
                DocumentVersion.processing_status == ProcessingStatus.PROCESSED,
            )
        ).scalar_one()
    )
    chunks = int(
        db.execute(
            select(func.count()).select_from(DocumentChunk).where(
                DocumentChunk.project_id == project_id
            )
        ).scalar_one()
    )
    embeddings = int(
        db.execute(
            select(func.count(func.distinct(ChunkEmbedding.chunk_id))).where(
                ChunkEmbedding.project_id == project_id,
                ChunkEmbedding.provider == settings.embedding_provider,
                ChunkEmbedding.model == settings.embedding_model,
            )
        ).scalar_one()
    )
    completed_quality_runs = int(
        db.execute(
            select(func.count()).select_from(DataQualityRun).where(
                DataQualityRun.project_id == project_id,
                DataQualityRun.status == DataQualityRunStatus.COMPLETED,
            )
        ).scalar_one()
    )
    completed_evaluation_runs = int(
        db.execute(
            select(func.count()).select_from(EvaluationRun).where(
                EvaluationRun.project_id == project_id,
                EvaluationRun.status == EvaluationRunStatus.COMPLETED,
            )
        ).scalar_one()
    )
    completed_agent_runs = int(
        db.execute(
            select(func.count()).select_from(AgentRun).where(
                AgentRun.project_id == project_id,
                AgentRun.status == AgentRunStatus.COMPLETED,
            )
        ).scalar_one()
    )
    corrective_actions = int(
        db.execute(
            select(func.count()).select_from(CorrectiveAction).where(
                CorrectiveAction.project_id == project_id
            )
        ).scalar_one()
    )
    verified_actions = int(
        db.execute(
            select(func.count()).select_from(CorrectiveAction).where(
                CorrectiveAction.project_id == project_id,
                CorrectiveAction.status == CorrectiveActionStatus.VERIFIED,
            )
        ).scalar_one()
    )
    agent_action_proposals = int(
        db.execute(
            select(func.count()).select_from(AgentActionProposal).where(
                AgentActionProposal.project_id == project_id
            )
        ).scalar_one()
    )
    pending_agent_action_proposals = int(
        db.execute(
            select(func.count()).select_from(AgentActionProposal).where(
                AgentActionProposal.project_id == project_id,
                AgentActionProposal.status == AgentActionStatus.PENDING,
            )
        ).scalar_one()
    )
    coverage = round(100.0 * embeddings / chunks, 1) if chunks else 0.0
    return AcceptanceEvidenceSummary(
        active_documents=active_documents,
        processed_documents=processed_documents,
        chunks=chunks,
        embeddings=embeddings,
        embedding_coverage_pct=min(100.0, coverage),
        completed_quality_runs=completed_quality_runs,
        completed_evaluation_runs=completed_evaluation_runs,
        completed_agent_runs=completed_agent_runs,
        corrective_actions=corrective_actions,
        verified_actions=verified_actions,
        agent_action_proposals=agent_action_proposals,
        pending_agent_action_proposals=pending_agent_action_proposals,
    )


def _project_checks(
    db: Session,
    *,
    project_id: uuid.UUID,
    evidence: AcceptanceEvidenceSummary,
    settings: Settings,
) -> list[AcceptanceCheckPublic]:
    checks: list[AcceptanceCheckPublic] = []
    docs = evidence.active_documents
    processed = evidence.processed_documents
    processing_pct = round(100 * processed / docs, 1) if docs else 0.0

    checks.append(
        _check(
            key="documents",
            category="data",
            label="Corpus documentaire",
            status="passed" if docs > 0 else "failed",
            blocking=True,
            detail=(
                "Le projet contient des documents actifs."
                if docs > 0
                else "Aucun document actif: les fonctions d'analyse ne peuvent pas être démontrées."
            ),
            observed=f"{docs} active document(s)",
            expected=">= 1",
        )
    )
    checks.append(
        _check(
            key="processing",
            category="data",
            label="Traitement documentaire",
            status="passed" if docs > 0 and processed == docs else "failed",
            blocking=True,
            detail=(
                "Tous les documents actifs sont traités."
                if docs > 0 and processed == docs
                else "Certains documents actifs ne sont pas complètement traités."
            ),
            observed=f"{processed}/{docs} ({processing_pct:.1f}%)",
            expected="100%",
        )
    )
    checks.append(
        _check(
            key="chunks",
            category="data",
            label="Base de connaissances",
            status="passed" if evidence.chunks > 0 else "failed",
            blocking=True,
            detail=(
                "La base de connaissances contient des chunks exploitables."
                if evidence.chunks > 0
                else "Aucun chunk n'est disponible pour Retrieval/RAG."
            ),
            observed=str(evidence.chunks),
            expected="> 0",
        )
    )

    if evidence.chunks == 0:
        embedding_status = "failed"
    elif evidence.embedding_coverage_pct >= 95:
        embedding_status = "passed"
    elif evidence.embedding_coverage_pct >= 80:
        embedding_status = "warning"
    else:
        embedding_status = "failed"
    checks.append(
        _check(
            key="embeddings",
            category="ai",
            label="Couverture embeddings",
            status=embedding_status,
            blocking=embedding_status == "failed",
            detail=(
                "La couverture vectorielle est suffisante pour la recherche sémantique."
                if embedding_status == "passed"
                else "La couverture vectorielle doit être complétée avant une démonstration fiable."
            ),
            observed=(
                f"{evidence.embeddings}/{evidence.chunks} ({evidence.embedding_coverage_pct:.1f}%) "
                f"[{settings.embedding_provider}/{settings.embedding_model}]"
            ),
            expected=">= 95%",
        )
    )

    checks.append(
        _check(
            key="quality_run",
            category="ai",
            label="Évaluation qualité",
            status="passed" if evidence.completed_quality_runs > 0 else "warning",
            detail=(
                "Au moins une évaluation qualité technique a été finalisée."
                if evidence.completed_quality_runs > 0
                else "Aucune évaluation qualité terminée n'est disponible pour ce projet."
            ),
            observed=str(evidence.completed_quality_runs),
            expected=">= 1 for demo project",
        )
    )
    checks.append(
        _check(
            key="evaluation_run",
            category="ai",
            label="Benchmark RAG/LLM",
            status="passed" if evidence.completed_evaluation_runs > 0 else "warning",
            detail=(
                "Un benchmark scientifique a été exécuté et persisté."
                if evidence.completed_evaluation_runs > 0
                else "Aucun benchmark terminé n'est encore disponible."
            ),
            observed=str(evidence.completed_evaluation_runs),
            expected=">= 1 for demo project",
        )
    )
    checks.append(
        _check(
            key="agent_run",
            category="ai",
            label="Mission Agent",
            status="passed" if evidence.completed_agent_runs > 0 else "warning",
            detail=(
                "Une mission Agent complète est disponible."
                if evidence.completed_agent_runs > 0
                else "Aucune mission Agent terminée n'est disponible pour la démonstration."
            ),
            observed=str(evidence.completed_agent_runs),
            expected=">= 1 for demo project",
        )
    )

    stale_cutoff = datetime.now(UTC) - timedelta(seconds=settings.agent_stale_heartbeat_seconds)
    stale_active = int(
        db.execute(
            select(func.count()).select_from(AgentRun).where(
                AgentRun.project_id == project_id,
                AgentRun.status.in_([
                    AgentRunStatus.RUNNING,
                    AgentRunStatus.CANCELLING,
                ]),
                AgentRun.heartbeat_at.is_not(None),
                AgentRun.heartbeat_at < stale_cutoff,
            )
        ).scalar_one()
    )
    checks.append(
        _check(
            key="stale_agent_runs",
            category="operations",
            label="Missions Agent bloquées",
            status="passed" if stale_active == 0 else "warning",
            detail=(
                "Aucune mission active avec heartbeat périmé."
                if stale_active == 0
                else "Des missions actives semblent périmées et doivent être récupérées "
                "avant la démo."
            ),
            observed=str(stale_active),
            expected="0",
        )
    )

    action_status = (
        "passed"
        if evidence.corrective_actions > 0 or evidence.agent_action_proposals > 0
        else "not_applicable"
    )
    checks.append(
        _check(
            key="corrective_actions",
            category="operations",
            label="Actions et propositions Agent",
            status=action_status,
            detail=(
                "Le workflow distingue les propositions Agent soumises à validation humaine des actions correctives enregistrées."
                if action_status == "passed"
                else "Aucune action corrective ni proposition Agent; ce contrôle n'est pas bloquant."
            ),
            observed=(
                f"{evidence.corrective_actions} corrective(s); "
                f"{evidence.verified_actions} vérifiée(s); "
                f"{evidence.pending_agent_action_proposals} proposition(s) Agent en attente"
            ),
            expected="workflow available",
        )
    )
    return checks


def _score(checks: list[AcceptanceCheckPublic]) -> tuple[int, int, int, str]:
    applicable = [item for item in checks if item.status != "not_applicable"]
    points = sum(
        1.0 if item.status == "passed" else 0.5 if item.status == "warning" else 0.0
        for item in applicable
    )
    score = round(100 * points / len(applicable)) if applicable else 100
    blocking_failures = sum(1 for item in checks if item.blocking and item.status == "failed")
    warnings = sum(1 for item in checks if item.status == "warning")
    status = "blocked" if blocking_failures else "ready_with_warnings" if warnings else "ready"
    return score, blocking_failures, warnings, status


def acceptance_readiness(
    db: Session,
    *,
    actor: User,
    project_id: uuid.UUID,
    settings: Settings,
) -> AcceptanceReadinessPublic:
    """Build a non-destructive readiness snapshot for one visible project."""
    project = get_project(db, actor=actor, project_id=project_id)
    evidence = _project_evidence(db, project.id, settings)
    checks = [
        *_database_and_pgvector_checks(db),
        *_redis_worker_checks(settings),
        *_configuration_checks(settings),
        *_project_checks(
            db,
            project_id=project.id,
            evidence=evidence,
            settings=settings,
        ),
    ]
    score, blocking_failures, warnings, status = _score(checks)
    return AcceptanceReadinessPublic(
        project_id=project.id,
        release=settings.app_release,
        environment=settings.environment,
        status=status,  # type: ignore[arg-type]
        readiness_score=score,
        blocking_failures=blocking_failures,
        warnings=warnings,
        checks=checks,
        evidence=evidence,
        generated_at=datetime.now(UTC),
    )
