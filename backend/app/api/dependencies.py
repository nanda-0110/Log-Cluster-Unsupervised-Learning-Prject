"""FastAPI dependencies for application-owned services."""

from fastapi import Request

from app.core.exceptions import AppError
from app.services.experiments import ExperimentService


def get_experiment_service(request: Request) -> ExperimentService:
    service = getattr(request.app.state, "experiment_service", None)
    if not isinstance(service, ExperimentService):
        raise AppError(
            "experiment_service_unavailable",
            "Experiment management is not available.",
            503,
        )
    return service
