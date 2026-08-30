"""Task 007M request identity, security headers and mutation audit middleware."""

from __future__ import annotations

import re
import uuid

from fastapi import Request
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.responses import JSONResponse, Response

from app.core.logging import get_logger
from app.core.security import TokenError, decode_access_token
from app.db.session import SessionLocal
from app.schemas.common import ErrorDetail, ErrorEnvelope
from app.services.governance_service import record_security_audit_event

logger = get_logger(__name__)
_PROJECT_RE = re.compile(r"/api/v1/projects/([0-9a-fA-F-]{36})(?:/|$)")
_MUTATION_METHODS = {"POST", "PUT", "PATCH", "DELETE"}


def _safe_actor_id(request: Request) -> uuid.UUID | None:
    header = request.headers.get("authorization", "")
    if not header.lower().startswith("bearer "):
        return None
    try:
        return decode_access_token(header.split(" ", 1)[1].strip())
    except (TokenError, ValueError):
        return None


def _project_id(path: str) -> uuid.UUID | None:
    match = _PROJECT_RE.search(path)
    if not match:
        return None
    try:
        return uuid.UUID(match.group(1))
    except ValueError:
        return None


def _event_type(method: str, path: str) -> str:
    if "/auth/login" in path:
        return "auth.login"
    if "/auth/register" in path:
        return "auth.register"
    if "/agents" in path:
        return "agent.mutation"
    if "/actions" in path:
        return "action.mutation"
    if "/evaluation" in path:
        return "evaluation.mutation"
    if "/documents" in path:
        return "document.mutation"
    if "/projects" in path:
        return "project.mutation"
    return f"api.{method.lower()}"


class GovernanceMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        request_id = request.headers.get("x-request-id") or str(uuid.uuid4())
        try:
            response = await call_next(request)
        except Exception:
            logger.exception("Unhandled request failure; returning safe 500 envelope.")
            envelope = ErrorEnvelope(
                error=ErrorDetail(
                    code="INTERNAL_SERVER_ERROR",
                    message="The service encountered an unexpected error.",
                )
            )
            response = JSONResponse(status_code=500, content=envelope.model_dump())

        response.headers["X-Request-ID"] = request_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
        response.headers["Cross-Origin-Opener-Policy"] = "same-origin"

        path = request.url.path
        if request.method in _MUTATION_METHODS and path.startswith("/api/v1"):
            db = SessionLocal()
            try:
                record_security_audit_event(
                    db,
                    request_id=request_id,
                    actor_id=_safe_actor_id(request),
                    project_id=_project_id(path),
                    event_type=_event_type(request.method, path),
                    method=request.method,
                    path=path,
                    status_code=response.status_code,
                )
                db.commit()
            except Exception:
                db.rollback()
                logger.exception("Governance audit write failed; request continues.")
            finally:
                db.close()

        return response
