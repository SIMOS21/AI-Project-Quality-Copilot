"""Task 007M enterprise security and governance service."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy.orm import Session

from app.core.config import Settings
from app.models.governance import SecurityAuditEvent
from app.models.user import User, UserRole
from app.repositories.governance_repository import GovernanceRepository
from app.schemas.governance import (
    GovernancePosturePublic,
    RoleCapabilityPublic,
    SecurityAuditEventPublic,
    SecurityControlPublic,
)
from app.services.project_service import get_project


def _provider_external(provider: str) -> bool:
    return provider not in {"none", "local_hash", "local_grounded", "fallback"}


def _role_matrix() -> list[RoleCapabilityPublic]:
    return [
        RoleCapabilityPublic(
            role=UserRole.ADMINISTRATOR.value,
            label="Administrateur",
            read_project=True,
            modify_project=True,
            run_ai=True,
            manage_actions=True,
            administer_users=True,
        ),
        RoleCapabilityPublic(
            role=UserRole.PROJECT_MANAGER.value,
            label="Chef de projet",
            read_project=True,
            modify_project=True,
            run_ai=True,
            manage_actions=True,
            administer_users=False,
        ),
        RoleCapabilityPublic(
            role=UserRole.QUALITY_MANAGER.value,
            label="Responsable qualité",
            read_project=False,
            modify_project=False,
            run_ai=False,
            manage_actions=False,
            administer_users=False,
        ),
        RoleCapabilityPublic(
            role=UserRole.PROJECT_MEMBER.value,
            label="Membre projet",
            read_project=False,
            modify_project=False,
            run_ai=False,
            manage_actions=False,
            administer_users=False,
        ),
    ]


def governance_posture(
    db: Session,
    *,
    actor: User,
    project_id: uuid.UUID,
    settings: Settings,
) -> GovernancePosturePublic:
    project = get_project(db, actor=actor, project_id=project_id)
    external_llm = _provider_external(settings.llm_provider)
    external_embedding = _provider_external(settings.embedding_provider)

    controls = [
        SecurityControlPublic(
            key="authentication",
            label="Authentification JWT",
            status="active",
            detail="JWT signé, expiration contrôlée et utilisateur rechargé depuis PostgreSQL à chaque requête.",
        ),
        SecurityControlPublic(
            key="password_hashing",
            label="Mots de passe",
            status="active",
            detail="Hachage Argon2 et réponses de connexion non révélatrices.",
        ),
        SecurityControlPublic(
            key="rbac",
            label="RBAC",
            status="active",
            detail="Rôles serveur et contrôle d'accès projet avec masquage 404 des ressources non autorisées.",
        ),
        SecurityControlPublic(
            key="secure_ingestion",
            label="Ingestion sécurisée",
            status="active" if settings.file_security_scan_enabled and settings.file_security_clamav_mode != "disabled" else "warning",
            detail=(
                f"Inspection active; ClamAV={settings.file_security_clamav_mode}."
                if settings.file_security_scan_enabled
                else "Inspection de fichiers désactivée par configuration."
            ),
        ),
        SecurityControlPublic(
            key="human_in_loop",
            label="Human-in-the-loop",
            status="active",
            detail="Les actions Agent restent contrôlées et les actions correctives exigent validation et preuve de clôture.",
        ),
        SecurityControlPublic(
            key="audit_trail",
            label="Audit trail",
            status="active",
            detail="Les mutations API sont journalisées sans corps de requête, jeton, mot de passe ni adresse IP.",
        ),
        SecurityControlPublic(
            key="security_headers",
            label="En-têtes de sécurité",
            status="active",
            detail="Anti-framing, nosniff, politique de référent et restrictions navigateur côté API et frontend.",
        ),
        SecurityControlPublic(
            key="llm_egress",
            label="Exposition LLM externe",
            status="warning" if external_llm else "active",
            detail=(
                f"Provider externe actif: {settings.llm_provider}. Vérifier la politique de données avant production."
                if external_llm
                else "Aucun provider LLM externe actif."
            ),
        ),
        SecurityControlPublic(
            key="embedding_egress",
            label="Exposition embeddings externe",
            status="warning" if external_embedding else "active",
            detail=(
                f"Provider embeddings externe actif: {settings.embedding_provider}."
                if external_embedding
                else "Embeddings locaux; aucun transfert externe configuré."
            ),
        ),
    ]

    active = sum(1 for item in controls if item.status == "active")
    warnings = sum(1 for item in controls if item.status == "warning")
    disabled = sum(1 for item in controls if item.status == "disabled")
    score = round(100 * active / max(1, active + warnings + disabled))
    since = datetime.now(UTC) - timedelta(hours=24)
    repo = GovernanceRepository(db)

    return GovernancePosturePublic(
        project_id=project.id,
        actor_role=actor.role.value,
        access_scope="global" if actor.role == UserRole.ADMINISTRATOR else "owner",
        security_score=score,
        active_controls=active,
        warning_controls=warnings,
        controls=controls,
        role_matrix=_role_matrix(),
        external_llm_enabled=external_llm,
        external_embedding_enabled=external_embedding,
        audit_events_24h=repo.count_since(project_id=project.id, since=since),
        failed_requests_24h=repo.count_since(project_id=project.id, since=since, failures_only=True),
        generated_at=datetime.now(UTC),
    )


def list_security_audit_events(
    db: Session,
    *,
    actor: User,
    project_id: uuid.UUID,
    page: int,
    page_size: int,
) -> tuple[list[SecurityAuditEventPublic], int]:
    project = get_project(db, actor=actor, project_id=project_id)
    items, total = GovernanceRepository(db).list_events(
        project_id=project.id, page=page, page_size=page_size
    )
    return [SecurityAuditEventPublic.model_validate(item) for item in items], total


def record_security_audit_event(
    db: Session,
    *,
    request_id: str,
    actor_id: uuid.UUID | None,
    project_id: uuid.UUID | None,
    event_type: str,
    method: str,
    path: str,
    status_code: int,
) -> None:
    """Persist one safe audit event; caller owns commit/rollback."""
    GovernanceRepository(db).add(
        SecurityAuditEvent(
            request_id=request_id[:64],
            actor_id=actor_id,
            project_id=project_id,
            event_type=event_type[:80],
            method=method[:10],
            path=path[:500],
            status_code=status_code,
            outcome="success" if status_code < 400 else "denied" if status_code in {401, 403, 404} else "failed",
        )
    )
