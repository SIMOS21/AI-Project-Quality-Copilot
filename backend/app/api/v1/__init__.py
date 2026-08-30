"""Version 1 API routers."""

from fastapi import APIRouter

from app.api.v1.acceptance import router as acceptance_router
from app.api.v1.agents import router as agents_router
from app.api.v1.auth import router as auth_router
from app.api.v1.chat import router as chat_router
from app.api.v1.corrective_actions import router as corrective_actions_router
from app.api.v1.data_quality import router as data_quality_router
from app.api.v1.documents import router as documents_router
from app.api.v1.embeddings import router as embeddings_router
from app.api.v1.evaluation import router as evaluation_router
from app.api.v1.health import router as health_router
from app.api.v1.governance import router as governance_router
from app.api.v1.projects import router as projects_router
from app.api.v1.reporting import router as reporting_router
from app.api.v1.retrieval import router as retrieval_router
from app.api.v1.users import router as users_router

api_router = APIRouter()
api_router.include_router(acceptance_router, tags=["acceptance"])
api_router.include_router(health_router, tags=["health"])
api_router.include_router(governance_router, tags=["governance"])
api_router.include_router(agents_router, tags=["agents"])
api_router.include_router(auth_router, tags=["auth"])
api_router.include_router(chat_router, tags=["chat"])
api_router.include_router(corrective_actions_router, tags=["actions"])
api_router.include_router(users_router, tags=["users"])
api_router.include_router(projects_router, tags=["projects"])
api_router.include_router(reporting_router, tags=["reporting"])
api_router.include_router(documents_router, tags=["documents"])
api_router.include_router(embeddings_router, tags=["embeddings"])
api_router.include_router(evaluation_router, tags=["evaluation"])
api_router.include_router(retrieval_router, tags=["retrieval"])
api_router.include_router(data_quality_router, tags=["data-quality"])
