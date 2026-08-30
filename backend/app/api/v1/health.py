"""Health check route.

Kept intentionally thin per coding rules: dependency checks live in
`app.services.health_service`; this route only calls that service and
formats the response envelope.
"""

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.db.session import get_db
from app.schemas.common import ErrorDetail, ErrorEnvelope, ResponseEnvelope
from app.schemas.health import HealthData, LivenessData
from app.services.health_service import get_dependency_status

router = APIRouter()

_SERVICE_NAME = "backend"


@router.get("/health")
def get_health(
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> JSONResponse:
    """Report liveness plus PostgreSQL and Redis connectivity.

    Returns HTTP 200 with a success envelope when both dependencies are
    reachable, or HTTP 503 with a generic, safe error envelope when
    either is unavailable.
    """
    status_result = get_dependency_status(db)

    if not status_result.all_ok:
        error = ErrorEnvelope(
            error=ErrorDetail(
                code="DEPENDENCY_UNAVAILABLE",
                message="A required service is temporarily unavailable.",
            )
        )
        return JSONResponse(status_code=503, content=error.model_dump())

    data = HealthData(
        status="ok",
        service=_SERVICE_NAME,
        release=settings.app_release,
        database="ok",
        redis="ok",
    )
    envelope = ResponseEnvelope[HealthData](data=data)
    return JSONResponse(status_code=200, content=envelope.model_dump(exclude_none=True))


@router.get("/health/live")
def get_liveness(settings: Settings = Depends(get_settings)) -> ResponseEnvelope[LivenessData]:
    """Process liveness only. Always independent from PostgreSQL/Redis state."""
    return ResponseEnvelope(
        data=LivenessData(status="ok", service=_SERVICE_NAME, release=settings.app_release)
    )


@router.get("/health/ready")
def get_readiness(
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> JSONResponse:
    """Dependency readiness alias kept separate from process liveness."""
    return get_health(db=db, settings=settings)
