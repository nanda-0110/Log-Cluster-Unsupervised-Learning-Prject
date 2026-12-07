"""FastAPI application entry point."""

import asyncio
import logging
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError

from app.api.router import api_router
from app.core.config import settings
from app.core.exceptions import AppError
from app.core.logging import configure_logging
from app.database.session import SessionLocal
from app.services.experiments import ExperimentService

logger = logging.getLogger(__name__)

configure_logging(settings.LOG_LEVEL)


@asynccontextmanager
async def lifespan(application: FastAPI) -> AsyncGenerator[None, None]:
    service = ExperimentService(
        SessionLocal,
        artifact_root=settings.ARTIFACTS_DIR / "api_experiments_hdfs_v1",
    )
    await asyncio.to_thread(service.start)
    application.state.experiment_service = service
    try:
        yield
    finally:
        await asyncio.to_thread(service.shutdown)


app = FastAPI(
    title=settings.PROJECT_NAME,
    version=settings.APP_VERSION,
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(AppError)
async def handle_app_error(_request: Request, exc: AppError) -> JSONResponse:
    return JSONResponse(
        status_code=exc.status_code,
        content={"code": exc.code, "message": exc.message},
    )


@app.exception_handler(RequestValidationError)
async def handle_request_validation_error(
    _request: Request,
    exc: RequestValidationError,
) -> JSONResponse:
    errors = [
        {
            "field": ".".join(str(part) for part in error["loc"][1:]),
            "type": error["type"],
        }
        for error in exc.errors()
    ]
    return JSONResponse(
        status_code=422,
        content={
            "code": "invalid_request",
            "message": "One or more request fields are invalid.",
            "errors": errors,
        },
    )


@app.exception_handler(SQLAlchemyError)
async def handle_database_error(
    _request: Request,
    exc: SQLAlchemyError,
) -> JSONResponse:
    logger.error("Database operation failed: %s", type(exc).__name__)
    return JSONResponse(
        status_code=503,
        content={
            "code": "database_unavailable",
            "message": "The experiment database is unavailable.",
        },
    )


@app.get("/health", tags=["health"])
async def health() -> dict[str, str]:
    """Report API process liveness without requiring PostgreSQL."""
    return {
        "status": "ok",
        "service": settings.PROJECT_NAME,
        "version": settings.APP_VERSION,
    }


app.include_router(api_router, prefix=settings.API_V1_PREFIX)
