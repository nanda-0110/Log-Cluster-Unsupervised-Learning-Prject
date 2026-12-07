"""Approved PCA representation discovery routes."""

import asyncio
from typing import Annotated

from fastapi import APIRouter, Depends, Path

from app.api.dependencies import get_experiment_service
from app.schemas.experiments import RepresentationResponse
from app.services.experiments import ExperimentService

router = APIRouter(prefix="/representations", tags=["representations"])
ExperimentServiceDependency = Annotated[
    ExperimentService,
    Depends(get_experiment_service),
]
RepresentationId = Annotated[str, Path(pattern=r"^[a-z0-9_]{1,64}$")]


@router.get("", response_model=list[RepresentationResponse])
async def list_representations(
    service: ExperimentServiceDependency,
) -> list[RepresentationResponse]:
    representations = await asyncio.to_thread(service.list_representations)
    return [RepresentationResponse.model_validate(item) for item in representations]


@router.get("/{representation_id}", response_model=RepresentationResponse)
async def get_representation(
    representation_id: RepresentationId,
    service: ExperimentServiceDependency,
) -> RepresentationResponse:
    representation = await asyncio.to_thread(
        service.get_representation,
        representation_id,
    )
    return RepresentationResponse.model_validate(representation)
