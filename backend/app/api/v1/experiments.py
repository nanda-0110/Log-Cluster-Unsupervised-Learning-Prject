"""Typed experiment lifecycle and result routes."""

import asyncio
from typing import Annotated, Literal, cast
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query

from app.api.dependencies import get_experiment_service
from app.schemas.experiments import (
    ClusterPageResponse,
    ClusterVisualizationResponse,
    ExperimentCreateRequest,
    ExperimentListResponse,
    ExperimentMetricResponse,
    ExperimentResponse,
    ExperimentStatusResponse,
    ExplanationPageResponse,
)
from app.services.experiments import ExperimentCommand, ExperimentService

router = APIRouter(prefix="/experiments", tags=["experiments"])
ExperimentServiceDependency = Annotated[
    ExperimentService,
    Depends(get_experiment_service),
]

AlgorithmFilter = Literal[
    "kmeans",
    "minibatch_kmeans",
    "dbscan",
    "agglomerative",
    "hdbscan",
]
StatusFilter = Literal["queued", "running", "completed", "failed"]


@router.post("", response_model=ExperimentResponse, status_code=202)
async def create_experiment(
    request: ExperimentCreateRequest,
    service: ExperimentServiceDependency,
    idempotency_key: str | None = Header(
        default=None,
        alias="Idempotency-Key",
        min_length=1,
        max_length=128,
        pattern=r"^[A-Za-z0-9._:-]{1,128}$",
    ),
) -> ExperimentResponse:
    command = ExperimentCommand(
        algorithm=request.algorithm,
        representation_id=request.representation_id,
        component_count=request.component_count,
        sample_size=request.sample_size,
        sampling_seed=request.sampling_seed,
        evaluation_seed=request.evaluation_seed,
        parameters=request.parameters,
        idempotency_key=idempotency_key,
    )
    experiment = await asyncio.to_thread(service.submit, command)
    return ExperimentResponse.model_validate(experiment)


@router.get("", response_model=ExperimentListResponse)
def list_experiments(
    service: ExperimentServiceDependency,
    algorithm: AlgorithmFilter | None = None,
    representation: str | None = Query(
        default=None,
        pattern=r"^[a-z0-9_]{1,64}$",
    ),
    status: StatusFilter | None = None,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> ExperimentListResponse:
    items, total = service.list_experiments(
        algorithm=algorithm,
        representation=representation,
        status=status,
        limit=limit,
        offset=offset,
    )
    return ExperimentListResponse(
        items=[ExperimentResponse.model_validate(item) for item in items],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/{experiment_id}", response_model=ExperimentResponse)
def get_experiment(
    experiment_id: UUID,
    service: ExperimentServiceDependency,
) -> ExperimentResponse:
    return ExperimentResponse.model_validate(service.get_experiment(experiment_id))


@router.get("/{experiment_id}/status", response_model=ExperimentStatusResponse)
def get_experiment_status(
    experiment_id: UUID,
    service: ExperimentServiceDependency,
) -> ExperimentStatusResponse:
    experiment = service.get_experiment(experiment_id)
    return ExperimentStatusResponse(
        id=experiment.id,
        status=cast(StatusFilter, experiment.status),
        created_at=experiment.created_at,
        started_at=experiment.started_at,
        completed_at=experiment.completed_at,
        duration_seconds=experiment.duration_seconds,
        error_code=experiment.error_code,
        error_summary=experiment.error_summary,
    )


@router.get("/{experiment_id}/metrics", response_model=ExperimentMetricResponse)
def get_experiment_metrics(
    experiment_id: UUID,
    service: ExperimentServiceDependency,
) -> ExperimentMetricResponse:
    metrics = service.get_metrics(experiment_id)
    return ExperimentMetricResponse(
        experiment_id=experiment_id,
        silhouette_score=metrics.silhouette_score,
        davies_bouldin_index=metrics.davies_bouldin_index,
        calinski_harabasz_score=metrics.calinski_harabasz_score,
        cluster_count=metrics.cluster_count,
        noise_ratio=metrics.noise_ratio,
        noise_count=metrics.noise_count,
        sample_count=metrics.sample_count,
        evaluation_sample_count=metrics.evaluation_sample_count,
        minimum_cluster_size=metrics.minimum_cluster_size,
        maximum_cluster_size=metrics.maximum_cluster_size,
        average_cluster_size=metrics.average_cluster_size,
        metric_details=metrics.metric_details,
    )


@router.get("/{experiment_id}/clusters", response_model=ClusterPageResponse)
def get_experiment_clusters(
    experiment_id: UUID,
    service: ExperimentServiceDependency,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> ClusterPageResponse:
    return ClusterPageResponse.model_validate(
        service.get_clusters(experiment_id, limit=limit, offset=offset)
    )


@router.get(
    "/{experiment_id}/visualization",
    response_model=ClusterVisualizationResponse,
)
def get_experiment_visualization(
    experiment_id: UUID,
    service: ExperimentServiceDependency,
    limit: int = Query(default=1_000, ge=1, le=2_000),
    cluster_id: int | None = Query(default=None),
) -> ClusterVisualizationResponse:
    return ClusterVisualizationResponse.model_validate(
        service.get_cluster_visualization(
            experiment_id,
            limit=limit,
            cluster_id=cluster_id,
        )
    )


@router.get(
    "/{experiment_id}/explanations",
    response_model=ExplanationPageResponse,
)
def get_experiment_explanations(
    experiment_id: UUID,
    service: ExperimentServiceDependency,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> ExplanationPageResponse:
    return ExplanationPageResponse.model_validate(
        service.get_explanations(experiment_id, limit=limit, offset=offset)
    )
