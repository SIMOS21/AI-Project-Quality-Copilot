"""Deterministic professional report assembly and export (Task 007N)."""

from __future__ import annotations

import io
import json
import re
import unicodedata
import uuid
from datetime import date
from typing import Any, Literal

import pymupdf
from docx import Document as DocxDocument
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Inches, Pt
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.db.base import utcnow
from app.models.agent import (
    AgentActionProposal,
    AgentActionStatus,
    AgentFinding,
    AgentRun,
    AgentRunStatus,
    AgentSeverity,
)
from app.models.corrective_action import CorrectiveAction, CorrectiveActionPriority, CorrectiveActionStatus
from app.models.data_quality import DataQualityRun, DataQualityRunStatus
from app.models.document import Document, DocumentVersion, FileSecurityStatus, ProcessingStatus
from app.models.evaluation import EvaluationRun, EvaluationRunStatus
from app.models.user import User
from app.schemas.evaluation import QualityIntelligencePublic
from app.schemas.reporting import (
    ProfessionalReportPreview,
    ReportAction,
    ReportActionSummary,
    ReportBenchmark,
    ReportBenchmarkStrategy,
    ReportDocumentCoverage,
    ReportFinding,
    ReportGovernance,
    ReportProjectSummary,
    ReportQualityScore,
)
from app.services.evaluation_service import build_quality_intelligence
from app.services.governance_service import governance_posture
from app.services.project_service import get_project


ReportFormat = Literal["pdf", "docx", "json"]

_SEVERITY_ORDER = {
    AgentSeverity.CRITICAL: 0,
    AgentSeverity.HIGH: 1,
    AgentSeverity.MEDIUM: 2,
    AgentSeverity.LOW: 3,
    AgentSeverity.INFO: 4,
}
_PRIORITY_ORDER = {
    CorrectiveActionPriority.P1: 0,
    CorrectiveActionPriority.P2: 1,
    CorrectiveActionPriority.P3: 2,
}
_ACTIVE_ACTION_STATUSES = {
    CorrectiveActionStatus.TO_VALIDATE,
    CorrectiveActionStatus.OPEN,
    CorrectiveActionStatus.IN_PROGRESS,
    CorrectiveActionStatus.BLOCKED,
}


def _percent(numerator: int, denominator: int) -> float | None:
    if denominator <= 0:
        return None
    return round(100.0 * numerator / denominator, 1)


def _number(value: Any) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value)
    return None


def _safe_source_label(value: Any) -> str | None:
    if not isinstance(value, dict):
        return None
    filename = value.get("filename") or value.get("document_name")
    if not filename:
        return None
    page = value.get("page_number")
    if isinstance(page, int) and page > 0:
        return f"{filename} - p. {page}"
    return str(filename)


def _action_is_overdue(action: CorrectiveAction) -> bool:
    return bool(
        action.due_date
        and action.due_date < date.today()
        and action.status in _ACTIVE_ACTION_STATUSES
    )


def _action_summary(
    actions: list[CorrectiveAction],
    *,
    agent_proposals_total: int = 0,
    agent_proposals_pending: int = 0,
) -> ReportActionSummary:
    total = len(actions)
    counts = {status: 0 for status in CorrectiveActionStatus}
    for action in actions:
        counts[action.status] += 1
    completed = counts[CorrectiveActionStatus.COMPLETED]
    verified = counts[CorrectiveActionStatus.VERIFIED]
    terminal_success = completed + verified
    denominator = total - counts[CorrectiveActionStatus.CANCELLED]
    return ReportActionSummary(
        total=total,
        active=sum(1 for action in actions if action.status in _ACTIVE_ACTION_STATUSES),
        to_validate=counts[CorrectiveActionStatus.TO_VALIDATE],
        in_progress=counts[CorrectiveActionStatus.IN_PROGRESS],
        blocked=counts[CorrectiveActionStatus.BLOCKED],
        overdue=sum(1 for action in actions if _action_is_overdue(action)),
        completed=completed,
        verified=verified,
        p1_active=sum(
            1
            for action in actions
            if action.priority == CorrectiveActionPriority.P1
            and action.status in _ACTIVE_ACTION_STATUSES
        ),
        completion_rate_pct=(
            round(100.0 * terminal_success / denominator, 1) if denominator else 0.0
        ),
        agent_proposals_total=agent_proposals_total,
        agent_proposals_pending=agent_proposals_pending,
    )



_STATUS_LABELS_FR = {
    "active": "Actif",
    "archived": "Archivé",
    "draft": "Brouillon",
    "good": "Bon",
    "watch": "À surveiller",
    "critical": "Critique",
    "not_assessed": "Non évalué",
}
_SEVERITY_LABELS_FR = {
    "critical": "CRITIQUE",
    "high": "ÉLEVÉ",
    "medium": "MOYEN",
    "low": "FAIBLE",
    "info": "INFO",
}


def _localized_status(value: str) -> str:
    return _STATUS_LABELS_FR.get(value, value.replace("_", " ").capitalize())


def _benchmark_strategy_has_signal(strategy: ReportBenchmarkStrategy) -> bool:
    values = (
        strategy.benchmark_score,
        strategy.precision_at_5,
        strategy.recall_at_10,
        strategy.mrr,
        strategy.ndcg_at_10,
        strategy.hit_rate_at_10,
    )
    return any(isinstance(value, (int, float)) and float(value) > 0.0001 for value in values)


def _clean_business_text(value: str | None, *, limit: int = 900) -> str:
    if not value:
        return ""
    text = re.sub(r"\s+", " ", value).strip(" |")
    text = re.sub(r"(?:\s*\|\s*)+", " · ", text)
    text = re.sub(r"(?:·\s*){3,}", " · ", text)
    if len(text) > limit:
        return text[: limit - 3].rstrip() + "..."
    return text


def _finding_is_reportable(finding: AgentFinding) -> bool:
    analysis = finding.analysis or {}
    confidence = _number(analysis.get("confidence"))
    material = f"{finding.title} {finding.description} {analysis.get('observed_fact') or ''}".casefold()
    cover_markers = (
        "for official use only",
        "program appraisal document on a proposed loan",
        "report no: pad",
    )
    if len(finding.evidence or []) <= 1 and any(marker in material for marker in cover_markers):
        return False
    if finding.title.casefold().startswith("éléments documentaires à examiner"):
        corroborated = bool((analysis.get("confidence_components") or {}).get("corroboration_supported"))
        if not corroborated and (confidence is None or confidence < 0.5):
            return False
    return True


def _report_finding_description(finding: AgentFinding) -> str:
    analysis = finding.analysis or {}
    observed = _clean_business_text(str(analysis.get("observed_fact") or ""), limit=720)
    if observed:
        return observed
    return _clean_business_text(finding.description, limit=720)


def _benchmark_scope_label(benchmark: ReportBenchmark) -> str:
    if benchmark.run_id is None:
        return "Aucun benchmark terminé"
    if benchmark.recommended_strategy:
        if benchmark.case_count < 5:
            return f"Meilleure stratégie sur ce benchmark limité ({benchmark.case_count} cas) : {benchmark.recommended_strategy}"
        return f"Meilleure stratégie sur ce benchmark : {benchmark.recommended_strategy}"
    if benchmark.strategies and not any(_benchmark_strategy_has_signal(item) for item in benchmark.strategies):
        return "Aucune stratégie concluante : les métriques Retrieval de ce run sont nulles."
    return "Aucune stratégie ne se détache de manière concluante sur ce benchmark."

def _executive_summary(
    *,
    project_name: str,
    readiness: float | None,
    business_score: float | None,
    critical_findings: int,
    high_findings: int,
    overdue_actions: int,
    recommended_strategy: str | None,
) -> str:
    parts = [f"Le dossier de décision consolidé du projet {project_name} a été généré à partir des données actuellement disponibles dans la plateforme."]
    if readiness is not None:
        parts.append(f"Le score de préparation à la décision est de {readiness:.0f}/100.")
    if business_score is not None:
        parts.append(f"La qualité métier est évaluée à {business_score:.0f}/100.")
    if critical_findings or high_findings:
        parts.append(
            f"La dernière mission Agent contient {critical_findings} constat(s) critique(s) et {high_findings} constat(s) de sévérité élevée."
        )
    if overdue_actions:
        parts.append(f"{overdue_actions} action(s) corrective(s) active(s) sont en retard et nécessitent un suivi prioritaire.")
    if recommended_strategy:
        parts.append(f"Le benchmark Retrieval place actuellement {recommended_strategy} en tête sur le jeu d'évaluation disponible; cette conclusion reste limitée à ce benchmark.")
    return " ".join(parts)


def build_professional_report(
    db: Session,
    *,
    actor: User,
    project_id: uuid.UUID,
    settings: Settings,
) -> ProfessionalReportPreview:
    project = get_project(db, actor=actor, project_id=project_id)

    document_rows = list(
        db.execute(
            select(Document, DocumentVersion)
            .join(
                DocumentVersion,
                (DocumentVersion.document_id == Document.id)
                & (DocumentVersion.version_number == Document.current_version),
            )
            .where(Document.project_id == project.id, Document.is_active.is_(True))
            .order_by(Document.created_at.asc())
        ).all()
    )
    active_documents = len(document_rows)
    processed_documents = sum(
        1 for _, version in document_rows if version.processing_status == ProcessingStatus.PROCESSED
    )
    failed_documents = sum(
        1 for _, version in document_rows if version.processing_status == ProcessingStatus.FAILED
    )
    safe_documents = sum(
        1 for _, version in document_rows if version.security_status == FileSecurityStatus.SAFE
    )
    warning_documents = sum(
        1 for _, version in document_rows if version.security_status == FileSecurityStatus.WARNING
    )
    total_chunks = sum(int(version.chunk_count or 0) for _, version in document_rows)

    latest_quality_run = db.execute(
        select(DataQualityRun)
        .where(
            DataQualityRun.project_id == project.id,
            DataQualityRun.status == DataQualityRunStatus.COMPLETED,
        )
        .order_by(DataQualityRun.completed_at.desc(), DataQualityRun.created_at.desc())
        .limit(1)
    ).scalar_one_or_none()

    latest_agent_run = db.execute(
        select(AgentRun)
        .where(
            AgentRun.project_id == project.id,
            AgentRun.status == AgentRunStatus.COMPLETED,
        )
        .order_by(AgentRun.completed_at.desc(), AgentRun.created_at.desc())
        .limit(1)
    ).scalar_one_or_none()

    findings: list[AgentFinding] = []
    if latest_agent_run is not None:
        findings = list(
            db.execute(
                select(AgentFinding)
                .where(AgentFinding.run_id == latest_agent_run.id)
                .order_by(AgentFinding.created_at.asc())
            ).scalars()
        )
        findings.sort(key=lambda item: (_SEVERITY_ORDER.get(item.severity, 99), item.title.casefold()))

    report_findings: list[ReportFinding] = []
    reportable_findings = [finding for finding in findings if _finding_is_reportable(finding)]
    for finding in reportable_findings[:10]:
        sources: list[str] = []
        for evidence in finding.evidence or []:
            label = _safe_source_label(evidence)
            if label and label not in sources:
                sources.append(label)
        analysis = finding.analysis or {}
        report_findings.append(
            ReportFinding(
                id=finding.id,
                category=finding.category,
                severity=finding.severity.value,
                title=finding.title,
                description=_report_finding_description(finding),
                observed_fact=str(analysis.get("observed_fact")) if analysis.get("observed_fact") else None,
                impact=str(analysis.get("impact")) if analysis.get("impact") else None,
                confidence=_number(analysis.get("confidence")),
                evidence_count=len(finding.evidence or []),
                evidence_sources=sources[:5],
            )
        )

    agent_proposals: list[AgentActionProposal] = []
    if latest_agent_run is not None:
        agent_proposals = list(
            db.execute(
                select(AgentActionProposal)
                .where(AgentActionProposal.run_id == latest_agent_run.id)
                .order_by(AgentActionProposal.created_at.asc())
            ).scalars()
        )
    pending_agent_proposals = sum(
        1 for item in agent_proposals if item.status == AgentActionStatus.PENDING
    )

    actions = list(
        db.execute(
            select(CorrectiveAction)
            .where(CorrectiveAction.project_id == project.id)
            .order_by(CorrectiveAction.created_at.desc())
        ).scalars()
    )
    action_summary = _action_summary(
        actions,
        agent_proposals_total=len(agent_proposals),
        agent_proposals_pending=pending_agent_proposals,
    )
    priority_candidates = sorted(
        actions,
        key=lambda action: (
            0 if action.status in _ACTIVE_ACTION_STATUSES else 1,
            _PRIORITY_ORDER.get(action.priority, 99),
            action.due_date is None,
            action.due_date or date.max,
            action.title.casefold(),
        ),
    )[:12]
    priority_actions = [
        ReportAction(
            id=action.id,
            title=action.title,
            priority=action.priority.value,
            status=action.status.value,
            owner=action.owner_label,
            due_date=action.due_date,
            overdue=_action_is_overdue(action),
            expected_result=action.expected_result,
            closure_evidence_count=len(action.closure_evidence or []),
        )
        for action in priority_candidates
    ]

    quality = QualityIntelligencePublic.model_validate(
        build_quality_intelligence(db, actor=actor, project_id=project.id)
    )
    quality_dimensions = [
        ReportQualityScore(
            key=dimension.key,
            label=dimension.label,
            score=dimension.score,
            status=dimension.status,
            evidence_count=dimension.evidence_count,
            explanation=dimension.explanation,
        )
        for dimension in quality.dimensions
    ]

    latest_evaluation = db.execute(
        select(EvaluationRun)
        .where(
            EvaluationRun.project_id == project.id,
            EvaluationRun.status == EvaluationRunStatus.COMPLETED,
        )
        .order_by(EvaluationRun.completed_at.desc(), EvaluationRun.created_at.desc())
        .limit(1)
    ).scalar_one_or_none()

    benchmark_strategies: list[ReportBenchmarkStrategy] = []
    recommended_strategy: str | None = None
    llm_metrics: dict[str, Any] = {}
    if latest_evaluation is not None:
        for item in latest_evaluation.retrieval_metrics or []:
            if not isinstance(item, dict):
                continue
            strategy = ReportBenchmarkStrategy(
                strategy=str(item.get("strategy") or "unknown"),
                label=str(item.get("label") or item.get("strategy") or "Stratégie"),
                available=bool(item.get("available", True)),
                recommended=bool(item.get("recommended", False)),
                case_count=int(item.get("case_count") or 0),
                precision_at_5=_number(item.get("precision_at_5")),
                recall_at_10=_number(item.get("recall_at_10")),
                mrr=_number(item.get("mrr")),
                ndcg_at_10=_number(item.get("ndcg_at_10")),
                hit_rate_at_10=_number(item.get("hit_rate_at_10")),
                avg_latency_ms=_number(item.get("avg_latency_ms")),
                benchmark_score=_number(item.get("benchmark_score")),
            )
            has_signal = _benchmark_strategy_has_signal(strategy)
            if strategy.recommended and not has_signal:
                strategy = strategy.model_copy(update={"recommended": False})
            benchmark_strategies.append(strategy)
            if strategy.recommended and has_signal:
                recommended_strategy = strategy.label
        llm_metrics = latest_evaluation.llm_metrics or {}

    benchmark = ReportBenchmark(
        run_id=latest_evaluation.id if latest_evaluation else None,
        suite_name=latest_evaluation.suite_name if latest_evaluation else None,
        suite_source=latest_evaluation.suite_source if latest_evaluation else None,
        case_count=latest_evaluation.case_count if latest_evaluation else 0,
        recommended_strategy=recommended_strategy,
        strategies=benchmark_strategies,
        grounded_rate_pct=_number(llm_metrics.get("grounded_rate_pct")),
        citation_coverage_pct=_number(llm_metrics.get("citation_coverage_pct")),
        citation_integrity_pct=_number(llm_metrics.get("citation_integrity_pct")),
        hallucination_proxy_pct=_number(llm_metrics.get("hallucination_proxy_pct")),
        llm_calls=int(llm_metrics.get("llm_calls") or 0),
    )

    governance = governance_posture(
        db,
        settings=settings,
        actor=actor,
        project_id=project.id,
    )
    report_governance = ReportGovernance(
        security_score=governance.security_score,
        active_controls=governance.active_controls,
        warning_controls=governance.warning_controls,
        external_llm_enabled=governance.external_llm_enabled,
        external_embedding_enabled=governance.external_embedding_enabled,
        audit_events_24h=governance.audit_events_24h,
        failed_requests_24h=governance.failed_requests_24h,
    )

    limitations: list[str] = []
    if active_documents == 0:
        limitations.append("Aucun document actif n'est disponible; les conclusions documentaires sont limitées.")
    elif processed_documents < active_documents:
        limitations.append("Tous les documents actifs ne sont pas encore traités; la couverture de preuves est partielle.")
    if latest_agent_run is None:
        limitations.append("Aucune mission Agent terminée n'est disponible; les constats métier ne sont pas consolidés.")
    if latest_evaluation is None:
        limitations.append("Aucun benchmark Retrieval/LLM terminé n'est disponible dans ce projet.")
    if not actions:
        if pending_agent_proposals:
            limitations.append(
                f"Aucune action corrective n'est encore enregistrée; {pending_agent_proposals} proposition(s) Agent reste(nt) en attente de validation humaine."
            )
        else:
            limitations.append("Aucune action corrective n'est encore enregistrée dans le module Actions.")
    for dimension in quality.dimensions:
        if dimension.status == "not_assessed":
            limitations.append(f"Dimension non évaluée faute de preuves suffisantes: {dimension.label}.")
    if governance.external_llm_enabled or governance.external_embedding_enabled:
        limitations.append("Un provider IA externe est configuré; la politique de gouvernance des données doit autoriser cet usage.")

    critical = sum(1 for finding in reportable_findings if finding.severity == AgentSeverity.CRITICAL)
    high = sum(1 for finding in reportable_findings if finding.severity == AgentSeverity.HIGH)
    executive_summary = _executive_summary(
        project_name=project.name,
        readiness=quality.decision_readiness_score,
        business_score=quality.business_score,
        critical_findings=critical,
        high_findings=high,
        overdue_actions=action_summary.overdue,
        recommended_strategy=recommended_strategy,
    )

    methodology = list(quality.methodology)
    methodology.extend(
        [
            "Le rapport est construit de manière déterministe à partir des snapshots persistés de la plateforme; il ne déclenche aucun nouvel appel LLM.",
            "Les constats proviennent de la dernière mission Agent terminée et conservent leur nombre de preuves documentaires.",
            "Les métriques Retrieval/LLM proviennent du dernier benchmark terminé et ne sont pas recalculées pendant l'export.",
            "Les actions sont considérées en retard uniquement si leur échéance est dépassée et si leur statut reste actif.",
            "Les propositions Agent en attente sont distinguées des actions correctives approuvées/exécutables.",
            "Une stratégie Retrieval n'est présentée comme meilleure que si le benchmark contient un signal positif; un run entièrement nul reste non concluant.",
        ]
    )

    return ProfessionalReportPreview(
        generated_at=utcnow(),
        generated_by=actor.id,
        project=ReportProjectSummary(
            id=project.id,
            name=project.name,
            description=project.description,
            status=project.status.value,
            knowledge_base_version=project.knowledge_base_version,
            created_at=project.created_at,
            updated_at=project.updated_at,
        ),
        executive_summary=executive_summary,
        decision_readiness_score=quality.decision_readiness_score,
        technical_score=quality.technical_score if quality.technical_score is not None else (_number(latest_quality_run.technical_score) if latest_quality_run else None),
        documentary_score=quality.documentary_score,
        business_score=quality.business_score,
        quality_dimensions=quality_dimensions,
        document_coverage=ReportDocumentCoverage(
            active_documents=active_documents,
            processed_documents=processed_documents,
            failed_documents=failed_documents,
            safe_documents=safe_documents,
            warning_documents=warning_documents,
            total_chunks=total_chunks,
            processing_coverage_pct=_percent(processed_documents, active_documents),
        ),
        latest_agent_run_id=latest_agent_run.id if latest_agent_run else None,
        agent_summary=latest_agent_run.summary if latest_agent_run else None,
        findings=report_findings,
        action_summary=action_summary,
        priority_actions=priority_actions,
        benchmark=benchmark,
        governance=report_governance,
        limitations=limitations,
        methodology=methodology,
    )


def _ascii_slug(value: str) -> str:
    normalized = unicodedata.normalize("NFKD", value)
    ascii_value = normalized.encode("ascii", "ignore").decode("ascii")
    slug = re.sub(r"[^A-Za-z0-9]+", "-", ascii_value).strip("-").lower()
    return (slug or "project")[:80]


def report_filename(report: ProfessionalReportPreview, format_: ReportFormat) -> str:
    return f"quality-copilot-{_ascii_slug(report.project.name)}-{report.generated_at:%Y%m%d}.{format_}"


def _clean_pdf_text(value: str) -> str:
    return (
        value.replace("\u2019", "'")
        .replace("\u2018", "'")
        .replace("\u201c", '"')
        .replace("\u201d", '"')
        .replace("\u2013", "-")
        .replace("\u2014", "-")
        .replace("\u2022", "-")
        .replace("\u2026", "...")
        .replace("\u00a0", " ")
    )


class _PdfWriter:
    width = 595.0
    height = 842.0
    margin_x = 46.0
    margin_top = 46.0
    margin_bottom = 46.0

    def __init__(self) -> None:
        self.doc = pymupdf.open()
        self.page: pymupdf.Page | None = None
        self.y = self.margin_top
        self._new_page()

    def _new_page(self) -> None:
        self.page = self.doc.new_page(width=self.width, height=self.height)
        self.y = self.margin_top
        self.page.insert_text(
            (self.margin_x, 24),
            "AI Project Quality Copilot - Rapport professionnel d’audit",
            fontsize=7.5,
            fontname="helv",
            color=(0.35, 0.38, 0.44),
        )

    def _ensure(self, height: float) -> None:
        if self.y + height > self.height - self.margin_bottom:
            self._new_page()

    @staticmethod
    def _wrap(text: str, max_chars: int) -> list[str]:
        words = _clean_pdf_text(text).split()
        if not words:
            return [""]
        lines: list[str] = []
        current = words[0]
        for word in words[1:]:
            candidate = f"{current} {word}"
            if len(candidate) <= max_chars:
                current = candidate
            else:
                lines.append(current)
                current = word
        lines.append(current)
        return lines

    def text(self, value: str, *, size: float = 9.0, bold: bool = False, indent: float = 0.0, gap: float = 4.0) -> None:
        max_chars = max(28, int(92 - indent / 4 - (size - 9) * 4))
        lines = self._wrap(value, max_chars)
        line_height = size * 1.38
        self._ensure(line_height * len(lines) + gap)
        assert self.page is not None
        font = "hebo" if bold else "helv"
        for line in lines:
            self.page.insert_text(
                (self.margin_x + indent, self.y + size),
                line,
                fontsize=size,
                fontname=font,
                color=(0.08, 0.1, 0.14),
            )
            self.y += line_height
        self.y += gap

    def heading(self, value: str, *, level: int = 1) -> None:
        size = 15.0 if level == 1 else 11.5
        gap_before = 12.0 if level == 1 else 7.0
        self._ensure(size * 2 + gap_before)
        self.y += gap_before
        self.text(value, size=size, bold=True, gap=5.0)

    def kv(self, label: str, value: str) -> None:
        self.text(f"{label}: {value}", size=8.7, gap=2.0)

    def bytes(self) -> bytes:
        return self.doc.tobytes(garbage=4, deflate=True)


def _score(value: float | None) -> str:
    return "Non évalué" if value is None else f"{value:.0f}/100"


def _pct(value: float | None) -> str:
    return "n/a" if value is None else f"{value:.1f}%"


def render_pdf(report: ProfessionalReportPreview) -> bytes:
    pdf = _PdfWriter()
    pdf.text(report.project.name, size=20, bold=True, gap=4)
    pdf.text("Rapport professionnel d'audit qualité et d'aide à la décision", size=11, gap=10)
    pdf.kv("Généré le", report.generated_at.strftime("%d/%m/%Y %H:%M UTC"))
    pdf.kv("Statut projet", _localized_status(report.project.status))
    pdf.kv("Base de connaissances", f"v{report.project.knowledge_base_version}")

    pdf.heading("Synthèse exécutive")
    pdf.text(report.executive_summary)
    pdf.kv("Préparation à la décision", _score(report.decision_readiness_score))
    pdf.kv("Qualité technique", _score(report.technical_score))
    pdf.kv("Qualité documentaire", _score(report.documentary_score))
    pdf.kv("Qualité métier", _score(report.business_score))

    pdf.heading("Couverture documentaire")
    coverage = report.document_coverage
    pdf.kv("Documents actifs", str(coverage.active_documents))
    pdf.kv("Documents traités", str(coverage.processed_documents))
    pdf.kv("Chunks indexables", str(coverage.total_chunks))
    pdf.kv("Couverture processing", _pct(coverage.processing_coverage_pct))
    pdf.kv("Documents sûrs / warning", f"{coverage.safe_documents} / {coverage.warning_documents}")

    pdf.heading("Intelligence qualité")
    if report.quality_dimensions:
        for dimension in report.quality_dimensions:
            pdf.text(f"{dimension.label} - {_score(dimension.score)} - {_localized_status(dimension.status)}", bold=True, gap=1)
            pdf.text(dimension.explanation, size=8.3, indent=8, gap=3)
    else:
        pdf.text("Aucune dimension métier n'est actuellement évaluée.")

    pdf.heading("Constats prioritaires")
    if report.findings:
        for index, finding in enumerate(report.findings, 1):
            pdf.text(f"{index}. [{_SEVERITY_LABELS_FR.get(finding.severity, finding.severity.upper())}] {finding.title}", bold=True, gap=1)
            pdf.text(finding.description, size=8.4, indent=8, gap=1)
            if finding.impact:
                pdf.text(f"Impact potentiel: {finding.impact}", size=8.2, indent=8, gap=1)
            if finding.confidence is not None:
                pdf.text(f"Confiance de la preuve: {finding.confidence * 100:.0f}%", size=8.0, indent=8, gap=1)
            if finding.evidence_sources:
                pdf.text("Sources: " + "; ".join(finding.evidence_sources), size=7.8, indent=8, gap=4)
    else:
        pdf.text("Aucun constat Agent terminé n'est disponible.")

    pdf.heading("Plan d'actions correctives")
    summary = report.action_summary
    pdf.kv("Total / actives / en retard", f"{summary.total} / {summary.active} / {summary.overdue}")
    pdf.kv("P1 actives / vérifiées", f"{summary.p1_active} / {summary.verified}")
    pdf.kv("Taux de clôture", f"{summary.completion_rate_pct:.1f}%")
    if report.priority_actions:
        for action in report.priority_actions:
            due = action.due_date.isoformat() if action.due_date else "sans échéance"
            overdue = " - EN RETARD" if action.overdue else ""
            pdf.text(f"[{action.priority.upper()}] {action.title} - {action.status} - {due}{overdue}", bold=True, size=8.6, gap=1)
            if action.owner:
                pdf.text(f"Responsable: {action.owner}", size=8.0, indent=8, gap=1)
            if action.expected_result:
                pdf.text(f"Résultat attendu: {action.expected_result}", size=8.0, indent=8, gap=3)

    pdf.heading("Benchmark Retrieval et qualité LLM")
    benchmark = report.benchmark
    pdf.kv("Suite", benchmark.suite_name or "Aucun benchmark terminé")
    pdf.kv("Cas", str(benchmark.case_count))
    pdf.kv("Conclusion benchmark", _benchmark_scope_label(benchmark))
    for strategy in benchmark.strategies:
        marker = "MEILLEURE SUR CE BENCHMARK" if strategy.recommended else ""
        pdf.text(
            f"{strategy.label} {marker} - score {_pct(strategy.benchmark_score)} - Hit@10 {_pct(strategy.hit_rate_at_10)} - MRR {_pct(strategy.mrr)} - nDCG@10 {_pct(strategy.ndcg_at_10)}",
            size=8.2,
            gap=2,
        )
    pdf.kv("Groundedness", _pct(benchmark.grounded_rate_pct))
    pdf.kv("Couverture citations", _pct(benchmark.citation_coverage_pct))
    pdf.kv("Intégrité citations", _pct(benchmark.citation_integrity_pct))
    pdf.kv("Proxy hallucination", _pct(benchmark.hallucination_proxy_pct))

    pdf.heading("Sécurité et gouvernance")
    gov = report.governance
    pdf.kv("Score sécurité", f"{gov.security_score}/100")
    pdf.kv("Contrôles actifs / warnings", f"{gov.active_controls} / {gov.warning_controls}")
    pdf.kv("Événements audit 24 h", str(gov.audit_events_24h))
    pdf.kv("Requêtes refusées/échouées 24 h", str(gov.failed_requests_24h))
    pdf.kv("LLM externe", "Oui" if gov.external_llm_enabled else "Non")
    pdf.kv("Embeddings externes", "Oui" if gov.external_embedding_enabled else "Non")

    pdf.heading("Limites et méthodologie")
    if report.limitations:
        for item in report.limitations:
            pdf.text(f"- {item}", size=8.2, gap=2)
    else:
        pdf.text("Aucune limitation majeure détectée dans les sources de ce snapshot.", size=8.2)
    for item in report.methodology:
        pdf.text(f"- {item}", size=7.8, gap=2)

    return pdf.bytes()


def _docx_add_kv(document: DocxDocument, label: str, value: str) -> None:
    paragraph = document.add_paragraph()
    run = paragraph.add_run(f"{label}: ")
    run.bold = True
    paragraph.add_run(value)


def render_docx(report: ProfessionalReportPreview) -> bytes:
    document = DocxDocument()
    section = document.sections[0]
    section.top_margin = Inches(0.65)
    section.bottom_margin = Inches(0.65)
    section.left_margin = Inches(0.7)
    section.right_margin = Inches(0.7)

    styles = document.styles
    styles["Normal"].font.name = "Arial"
    styles["Normal"].font.size = Pt(9.0)
    styles["Normal"].paragraph_format.space_after = Pt(3)
    for style_name in ("Title", "Heading 1", "Heading 2"):
        if style_name in styles:
            styles[style_name].font.name = "Arial"
    footer = section.footer.paragraphs[0]
    footer.alignment = WD_ALIGN_PARAGRAPH.CENTER
    footer.add_run("AI Project Quality Copilot · Rapport professionnel")
    footer.runs[0].font.size = Pt(7.5)

    title = document.add_heading(report.project.name, level=0)
    title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    subtitle = document.add_paragraph("Rapport professionnel d'audit qualité et d'aide à la décision")
    subtitle.alignment = WD_ALIGN_PARAGRAPH.CENTER
    _docx_add_kv(document, "Généré le", report.generated_at.strftime("%d/%m/%Y %H:%M UTC"))
    _docx_add_kv(document, "Statut", _localized_status(report.project.status))
    _docx_add_kv(document, "Base de connaissances", f"v{report.project.knowledge_base_version}")

    document.add_heading("1. Synthèse exécutive", level=1)
    document.add_paragraph(report.executive_summary)
    scores = document.add_table(rows=1, cols=4)
    scores.style = "Table Grid"
    for idx, label in enumerate(["Préparation à la décision", "Technique", "Documentaire", "Métier"]):
        scores.rows[0].cells[idx].text = label
    row = scores.add_row().cells
    for idx, value in enumerate([
        _score(report.decision_readiness_score),
        _score(report.technical_score),
        _score(report.documentary_score),
        _score(report.business_score),
    ]):
        row[idx].text = value

    document.add_heading("2. Couverture documentaire", level=1)
    coverage = report.document_coverage
    for label, value in [
        ("Documents actifs", str(coverage.active_documents)),
        ("Documents traités", str(coverage.processed_documents)),
        ("Chunks", str(coverage.total_chunks)),
        ("Couverture processing", _pct(coverage.processing_coverage_pct)),
        ("Documents sûrs", str(coverage.safe_documents)),
        ("Documents en warning", str(coverage.warning_documents)),
    ]:
        _docx_add_kv(document, label, value)

    document.add_heading("3. Intelligence qualité", level=1)
    table = document.add_table(rows=1, cols=5)
    table.style = "Table Grid"
    for idx, label in enumerate(["Dimension", "Score", "Statut", "Preuves", "Explication"]):
        table.rows[0].cells[idx].text = label
    for dimension in report.quality_dimensions:
        cells = table.add_row().cells
        cells[0].text = dimension.label
        cells[1].text = _score(dimension.score)
        cells[2].text = _localized_status(dimension.status)
        cells[3].text = str(dimension.evidence_count)
        cells[4].text = dimension.explanation

    document.add_heading("4. Constats prioritaires", level=1)
    if report.findings:
        for finding in report.findings:
            p = document.add_paragraph(style="List Bullet")
            p.add_run(f"[{_SEVERITY_LABELS_FR.get(finding.severity, finding.severity.upper())}] {finding.title}").bold = True
            document.add_paragraph(finding.description)
            if finding.impact:
                _docx_add_kv(document, "Impact potentiel", finding.impact)
            if finding.confidence is not None:
                _docx_add_kv(document, "Confiance de la preuve", f"{finding.confidence * 100:.0f}%")
            if finding.evidence_sources:
                _docx_add_kv(document, "Sources", "; ".join(finding.evidence_sources))
    else:
        document.add_paragraph("Aucun constat Agent terminé n'est disponible.")

    document.add_heading("5. Plan d'actions correctives", level=1)
    summary = report.action_summary
    _docx_add_kv(document, "Total / actives / en retard", f"{summary.total} / {summary.active} / {summary.overdue}")
    _docx_add_kv(document, "P1 actives / vérifiées", f"{summary.p1_active} / {summary.verified}")
    _docx_add_kv(document, "Taux de clôture", f"{summary.completion_rate_pct:.1f}%")
    if report.priority_actions:
        actions_table = document.add_table(rows=1, cols=6)
        actions_table.style = "Table Grid"
        for idx, label in enumerate(["Priorité", "Action", "Statut", "Responsable", "Échéance", "Preuves"]):
            actions_table.rows[0].cells[idx].text = label
        for action in report.priority_actions:
            cells = actions_table.add_row().cells
            cells[0].text = action.priority.upper()
            cells[1].text = action.title
            cells[2].text = action.status + (" - EN RETARD" if action.overdue else "")
            cells[3].text = action.owner or "Non assigné"
            cells[4].text = action.due_date.isoformat() if action.due_date else "-"
            cells[5].text = str(action.closure_evidence_count)
    else:
        if summary.agent_proposals_pending:
            document.add_paragraph(
                f"Aucune action corrective enregistrée. {summary.agent_proposals_pending} proposition(s) Agent est/sont en attente de validation humaine."
            )
        else:
            document.add_paragraph("Aucune action corrective enregistrée.")

    document.add_heading("6. Benchmark Retrieval & LLM", level=1)
    benchmark = report.benchmark
    _docx_add_kv(document, "Suite", benchmark.suite_name or "Aucun benchmark terminé")
    _docx_add_kv(document, "Cas", str(benchmark.case_count))
    _docx_add_kv(document, "Conclusion benchmark", _benchmark_scope_label(benchmark))
    bench_table = document.add_table(rows=1, cols=7)
    bench_table.style = "Table Grid"
    for idx, label in enumerate(["Stratégie", "Score", "P@5", "R@10", "MRR", "nDCG@10", "Hit@10"]):
        bench_table.rows[0].cells[idx].text = label
    for strategy in benchmark.strategies:
        cells = bench_table.add_row().cells
        cells[0].text = strategy.label + (" (meilleure sur ce benchmark)" if strategy.recommended else "")
        cells[1].text = _pct(strategy.benchmark_score)
        cells[2].text = _pct(strategy.precision_at_5)
        cells[3].text = _pct(strategy.recall_at_10)
        cells[4].text = _pct(strategy.mrr)
        cells[5].text = _pct(strategy.ndcg_at_10)
        cells[6].text = _pct(strategy.hit_rate_at_10)
    _docx_add_kv(document, "Groundedness", _pct(benchmark.grounded_rate_pct))
    _docx_add_kv(document, "Couverture citations", _pct(benchmark.citation_coverage_pct))
    _docx_add_kv(document, "Intégrité citations", _pct(benchmark.citation_integrity_pct))
    _docx_add_kv(document, "Proxy hallucination", _pct(benchmark.hallucination_proxy_pct))

    document.add_heading("7. Sécurité & gouvernance", level=1)
    gov = report.governance
    for label, value in [
        ("Score sécurité", f"{gov.security_score}/100"),
        ("Contrôles actifs / warnings", f"{gov.active_controls} / {gov.warning_controls}"),
        ("Événements audit 24 h", str(gov.audit_events_24h)),
        ("Requêtes refusées/échouées 24 h", str(gov.failed_requests_24h)),
        ("LLM externe", "Oui" if gov.external_llm_enabled else "Non"),
        ("Embeddings externes", "Oui" if gov.external_embedding_enabled else "Non"),
    ]:
        _docx_add_kv(document, label, value)

    document.add_heading("8. Limites & méthodologie", level=1)
    if report.limitations:
        for item in report.limitations:
            document.add_paragraph(item, style="List Bullet")
    else:
        document.add_paragraph("Aucune limitation majeure détectée dans les sources de ce snapshot.")
    for item in report.methodology:
        document.add_paragraph(item, style="List Bullet")

    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()


def render_json(report: ProfessionalReportPreview) -> bytes:
    return json.dumps(report.model_dump(mode="json"), ensure_ascii=False, indent=2).encode("utf-8")


def render_report(report: ProfessionalReportPreview, format_: ReportFormat) -> tuple[bytes, str]:
    if format_ == "pdf":
        return render_pdf(report), "application/pdf"
    if format_ == "docx":
        return render_docx(report), "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    if format_ == "json":
        return render_json(report), "application/json; charset=utf-8"
    raise ValueError(f"Unsupported report format: {format_}")
