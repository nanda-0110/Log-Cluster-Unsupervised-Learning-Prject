"""Top-level API router."""

from fastapi import APIRouter

from app.api.v1.experiments import router as experiments_router
from app.api.v1.health import router as health_router
from app.api.v1.log_intelligence import router as log_intelligence_router
from app.api.v1.privacy import router as privacy_router
from app.api.v1.representations import router as representations_router

api_router = APIRouter()
api_router.include_router(health_router)
api_router.include_router(representations_router)
api_router.include_router(experiments_router)
api_router.include_router(log_intelligence_router)
api_router.include_router(privacy_router)
