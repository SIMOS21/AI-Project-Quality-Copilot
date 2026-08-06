"""Schemas for technical data-quality runs, KPIs, findings, alerts, and reports."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.models.data_quality import (
    DataQualityAlertStatus,
    DataQualityDimension,
    DataQualityFindingStatus,
    DataQualityRunStatus,
    DataQualitySeverity,
)


class DataQualityRunRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    freshness_days: int | None = Field(default=None, ge=1, le=3650)
    event_window_days: int | None = Field(default=None, ge=1, le=365)
    max_ingestion_error_rate_pct: float | None = Field(default=None, ge=0, le=100)
    max_processing_failure_rate_pct: float | None = Field(default=None, ge=0, le=100)


class DataQualityRunPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    project_id: uuid.UUID
    initiated_by: uuid.UUID
    status: DataQualityRunStatus
    technical_score: float | None
    total_checks: int
    passed_checks: int
    warning_checks: int
    failed_checks: int
    metrics: dict[str, Any] | None
    thresholds: dict[str, Any]
    safe_error_message: str | None
    started_at: datetime
    completed_at: datetime | None
    created_at: datetime


class DataQualityFindingPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    run_id: uuid.UUID
    project_id: uuid.UUID
    document_id: uuid.UUID | None
    document_version_id: uuid.UUID | None
    rule_code: str
    dimension: DataQualityDimension
    status: DataQualityFindingStatus
    severity: DataQualitySeverity
    message: str
    measured_value: dict[str, Any] | None
    threshold: dict[str, Any] | None
    finding_metadata: dict[str, Any] | None
    created_at: datetime


class DataQualityAlertPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    run_id: uuid.UUID
    finding_id: uuid.UUID
    project_id: uuid.UUID
    status: DataQualityAlertStatus
    severity: DataQualitySeverity
    title: str
    message: str
    acknowledged_by: uuid.UUID | None
    acknowledged_at: datetime | None
    resolved_at: datetime | None
    created_at: datetime


class DataQualityDashboardPublic(BaseModel):
    latest_run: DataQualityRunPublic
    open_alerts_count: int
    metrics: dict[str, Any]


class DataQualityReportProject(BaseModel):
    id: uuid.UUID
    name: str
    status: str
    knowledge_base_version: int


class DataQualityReportPublic(BaseModel):
    report_type: str = "technical_data_quality"
    generated_at: datetime
    project: DataQualityReportProject
    run: DataQualityRunPublic
    metrics: dict[str, Any]
    findings: list[DataQualityFindingPublic]
    alerts: list[DataQualityAlertPublic]
