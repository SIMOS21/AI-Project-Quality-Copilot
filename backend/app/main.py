"""FastAPI application entrypoint."""

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.v1 import api_router
from app.core.config import get_settings
from app.core.logging import configure_logging, get_logger
from app.core.governance_middleware import GovernanceMiddleware
from app.schemas.common import ErrorDetail, ErrorEnvelope

settings = get_settings()
configure_logging()
logger = get_logger(__name__)


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncGenerator[None]:
    """Log a single line confirming the API started successfully."""
    logger.info("Application startup complete: %s", settings.app_name)
    yield


app = FastAPI(
    title=settings.app_name,
    version="0.1.0",
    debug=settings.debug,
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.add_middleware(GovernanceMiddleware)


@app.exception_handler(HTTPException)
async def http_exception_handler(_: Request, exc: HTTPException) -> JSONResponse:
    """Format every raised HTTPException as the standard error envelope.

    Routes and dependencies raise `HTTPException(detail={"code": ...,
    "message": ...})`; this handler is the single place that turns
    that into the response body, so every error in the API shares one
    shape without each route re-implementing it.
    """
    detail = exc.detail
    details: dict[str, Any]
    if isinstance(detail, dict) and "code" in detail and "message" in detail:
        code = str(detail["code"])
        message = str(detail["message"])
        details = detail.get("details", {})
    else:
        code = "HTTP_ERROR"
        message = str(detail)
        details = {}

    envelope = ErrorEnvelope(error=ErrorDetail(code=code, message=message, details=details))
    return JSONResponse(
        status_code=exc.status_code,
        content=envelope.model_dump(),
        headers=exc.headers,
    )


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(_: Request, exc: RequestValidationError) -> JSONResponse:
    """Format request validation failures without ever echoing submitted values.

    FastAPI's default validation error body includes the offending
    "input" value per field, which would leak a submitted password
    back to the client. This handler reports only the field location
    and message, never the input.
    """
    errors: list[dict[str, Any]] = [
        {
            "field": ".".join(str(part) for part in error["loc"] if part != "body"),
            "message": error["msg"],
        }
        for error in exc.errors()
    ]
    envelope = ErrorEnvelope(
        error=ErrorDetail(
            code="VALIDATION_ERROR",
            message="The request could not be validated.",
            details={"errors": errors},
        )
    )
    return JSONResponse(status_code=422, content=envelope.model_dump())




@app.exception_handler(Exception)
async def unexpected_exception_handler(_: Request, exc: Exception) -> JSONResponse:
    """Return a safe generic 500 envelope while preserving server-side diagnostics."""
    logger.error(
        "Unhandled application error: %s",
        type(exc).__name__,
        exc_info=(type(exc), exc, exc.__traceback__),
    )
    envelope = ErrorEnvelope(
        error=ErrorDetail(
            code="INTERNAL_SERVER_ERROR",
            message="The service encountered an unexpected error.",
        )
    )
    return JSONResponse(status_code=500, content=envelope.model_dump())


app.include_router(api_router, prefix=settings.api_v1_prefix)


@app.get("/")
def root() -> dict[str, str]:
    """Unversioned root route, useful for quick manual checks only."""
    return {"service": settings.app_name, "docs": "/docs"}
