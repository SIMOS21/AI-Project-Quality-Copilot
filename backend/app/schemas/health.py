"""Schemas for the health endpoint."""

from pydantic import BaseModel


class HealthData(BaseModel):
    """Payload returned inside the health response envelope."""

    status: str
    service: str
    release: str
    database: str
    redis: str


class LivenessData(BaseModel):
    """Process-only liveness response; does not depend on backing services."""

    status: str
    service: str
    release: str
