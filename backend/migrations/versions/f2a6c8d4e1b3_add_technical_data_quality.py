"""add technical data quality

Revision ID: f2a6c8d4e1b3
Revises: c7d1e4a9b2f0
Create Date: 2026-07-25 00:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "f2a6c8d4e1b3"
down_revision: str | None = "c7d1e4a9b2f0"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "data_quality_runs",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column(
            "project_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("projects.id", name="fk_dq_runs_project_id_projects"),
            nullable=False,
        ),
        sa.Column(
            "initiated_by",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("users.id", name="fk_dq_runs_initiated_by_users"),
            nullable=False,
        ),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("technical_score", sa.Numeric(5, 2), nullable=True),
        sa.Column("total_checks", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("passed_checks", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("warning_checks", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("failed_checks", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("metrics", sa.JSON(), nullable=True),
        sa.Column("thresholds", sa.JSON(), nullable=False),
        sa.Column("safe_error_message", sa.String(length=500), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "status IN ('running','completed','failed')", name="ck_dq_runs_status"
        ),
        sa.CheckConstraint(
            "technical_score IS NULL OR (technical_score >= 0 AND technical_score <= 100)",
            name="ck_dq_runs_score_range",
        ),
        sa.CheckConstraint("total_checks >= 0", name="ck_dq_runs_total_checks_nonnegative"),
        sa.CheckConstraint("passed_checks >= 0", name="ck_dq_runs_passed_checks_nonnegative"),
        sa.CheckConstraint("warning_checks >= 0", name="ck_dq_runs_warning_checks_nonnegative"),
        sa.CheckConstraint("failed_checks >= 0", name="ck_dq_runs_failed_checks_nonnegative"),
    )
    op.create_index("ix_dq_runs_project_id", "data_quality_runs", ["project_id"])
    op.create_index("ix_dq_runs_status", "data_quality_runs", ["status"])
    op.create_index("ix_dq_runs_created_at", "data_quality_runs", ["created_at"])

    op.create_table(
        "data_quality_findings",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column(
            "run_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("data_quality_runs.id", name="fk_dq_findings_run_id_runs"),
            nullable=False,
        ),
        sa.Column(
            "project_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("projects.id", name="fk_dq_findings_project_id_projects"),
            nullable=False,
        ),
        sa.Column(
            "document_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("documents.id", name="fk_dq_findings_document_id_documents"),
            nullable=True,
        ),
        sa.Column(
            "document_version_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey(
                "document_versions.id", name="fk_dq_findings_version_id_document_versions"
            ),
            nullable=True,
        ),
        sa.Column("rule_code", sa.String(length=100), nullable=False),
        sa.Column("dimension", sa.String(length=30), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("severity", sa.String(length=20), nullable=False),
        sa.Column("message", sa.String(length=500), nullable=False),
        sa.Column("measured_value", sa.JSON(), nullable=True),
        sa.Column("threshold", sa.JSON(), nullable=True),
        sa.Column("finding_metadata", sa.JSON(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "dimension IN ('completeness','uniqueness','freshness','validity','reliability')",
            name="ck_dq_findings_dimension",
        ),
        sa.CheckConstraint(
            "status IN ('passed','warning','failed')", name="ck_dq_findings_status"
        ),
        sa.CheckConstraint(
            "severity IN ('info','low','medium','high','critical')",
            name="ck_dq_findings_severity",
        ),
    )
    op.create_index("ix_dq_findings_run_id", "data_quality_findings", ["run_id"])
    op.create_index("ix_dq_findings_project_id", "data_quality_findings", ["project_id"])
    op.create_index("ix_dq_findings_document_id", "data_quality_findings", ["document_id"])
    op.create_index("ix_dq_findings_status", "data_quality_findings", ["status"])
    op.create_index("ix_dq_findings_severity", "data_quality_findings", ["severity"])
    op.create_index("ix_dq_findings_rule_code", "data_quality_findings", ["rule_code"])

    op.create_table(
        "data_quality_alerts",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column(
            "run_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("data_quality_runs.id", name="fk_dq_alerts_run_id_runs"),
            nullable=False,
        ),
        sa.Column(
            "finding_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("data_quality_findings.id", name="fk_dq_alerts_finding_id_findings"),
            nullable=False,
        ),
        sa.Column(
            "project_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("projects.id", name="fk_dq_alerts_project_id_projects"),
            nullable=False,
        ),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("severity", sa.String(length=20), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column(
            "acknowledged_by",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("users.id", name="fk_dq_alerts_acknowledged_by_users"),
            nullable=True,
        ),
        sa.Column("acknowledged_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("finding_id", name="uq_dq_alerts_finding_id"),
        sa.CheckConstraint(
            "status IN ('open','acknowledged','resolved')", name="ck_dq_alerts_status"
        ),
        sa.CheckConstraint(
            "severity IN ('info','low','medium','high','critical')",
            name="ck_dq_alerts_severity",
        ),
    )
    op.create_index("ix_dq_alerts_project_id", "data_quality_alerts", ["project_id"])
    op.create_index("ix_dq_alerts_status", "data_quality_alerts", ["status"])
    op.create_index("ix_dq_alerts_severity", "data_quality_alerts", ["severity"])
    op.create_index("ix_dq_alerts_created_at", "data_quality_alerts", ["created_at"])


def downgrade() -> None:
    op.drop_index("ix_dq_alerts_created_at", table_name="data_quality_alerts")
    op.drop_index("ix_dq_alerts_severity", table_name="data_quality_alerts")
    op.drop_index("ix_dq_alerts_status", table_name="data_quality_alerts")
    op.drop_index("ix_dq_alerts_project_id", table_name="data_quality_alerts")
    op.drop_table("data_quality_alerts")

    op.drop_index("ix_dq_findings_rule_code", table_name="data_quality_findings")
    op.drop_index("ix_dq_findings_severity", table_name="data_quality_findings")
    op.drop_index("ix_dq_findings_status", table_name="data_quality_findings")
    op.drop_index("ix_dq_findings_document_id", table_name="data_quality_findings")
    op.drop_index("ix_dq_findings_project_id", table_name="data_quality_findings")
    op.drop_index("ix_dq_findings_run_id", table_name="data_quality_findings")
    op.drop_table("data_quality_findings")

    op.drop_index("ix_dq_runs_created_at", table_name="data_quality_runs")
    op.drop_index("ix_dq_runs_status", table_name="data_quality_runs")
    op.drop_index("ix_dq_runs_project_id", table_name="data_quality_runs")
    op.drop_table("data_quality_runs")
