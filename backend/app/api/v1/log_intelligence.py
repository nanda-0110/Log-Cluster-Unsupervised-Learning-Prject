"""Stateless log-intelligence analysis endpoints."""

import asyncio
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query, Request

from app.api.dependencies import get_experiment_service
from app.core.exceptions import AppError
from app.schemas.log_intelligence import (
    ClusterIntelligenceResponse,
    LogIntelligenceResponse,
)
from app.services.experiments import ExperimentService
from app.services.log_intelligence import (
    MAX_ANALYZED_RECORDS,
    MAX_EXPERIMENT_CLUSTERS,
    analyze_experiment_explanations,
    analyze_log_text,
    build_cluster_intelligence,
)
from app.services.log_uploads import read_log_upload_text, safe_log_filename

router = APIRouter(prefix="/log-intelligence", tags=["log-intelligence"])

ExperimentServiceDependency = Annotated[
    ExperimentService,
    Depends(get_experiment_service),
]


@router.post("/analyze", response_model=LogIntelligenceResponse)
async def analyze_uploaded_log(
    request: Request,
    x_file_name: Annotated[
        str,
        Header(alias="X-File-Name", min_length=1, max_length=1024),
    ],
    limit: int = Query(default=MAX_ANALYZED_RECORDS, ge=1, le=MAX_ANALYZED_RECORDS),
) -> LogIntelligenceResponse:
    filename = safe_log_filename(x_file_name)
    text, _ = await read_log_upload_text(request)
    if not text.strip():
        raise AppError(
            "empty_log_file",
            "The uploaded file contains no log records.",
            422,
        )
    result = await asyncio.to_thread(
        analyze_log_text,
        text,
        record_limit=limit,
        source_filename=filename,
    )
    return LogIntelligenceResponse.model_validate(result)


@router.get(
    "/experiments/{experiment_id}",
    response_model=LogIntelligenceResponse,
)
async def analyze_experiment(
    experiment_id: UUID,
    service: ExperimentServiceDependency,
) -> LogIntelligenceResponse:
    try:
        explanation_data = await asyncio.to_thread(
            service.get_explanations,
            experiment_id,
            limit=MAX_EXPERIMENT_CLUSTERS,
            offset=0,
        )
        cluster_data = await asyncio.to_thread(
            service.get_clusters,
            experiment_id,
            limit=MAX_EXPERIMENT_CLUSTERS,
            offset=0,
        )
    except AppError as error:
        if error.code not in {
            "experiment_artifact_invalid",
            "experiment_artifact_unavailable",
        }:
            raise
        return _unavailable_experiment_analysis(experiment_id, error.code)

    result = analyze_experiment_explanations(
        str(experiment_id),
        explanation_data,
    )
    result["cluster_intelligence"] = build_cluster_intelligence(
        cluster_data,
        explanation_data,
    )
    return LogIntelligenceResponse.model_validate(result)


def _unavailable_experiment_analysis(
    experiment_id: UUID,
    reason: str,
) -> LogIntelligenceResponse:
    """Return explicit unavailable state without representing missing data as results."""
    return LogIntelligenceResponse.model_validate(
        {
            "analysis_status": "unavailable",
            "source_mode": "experiment",
            "source_filename": None,
            "experiment_id": str(experiment_id),
            "records_analyzed": 0,
            "records_available": 0,
            "error_count": 0,
            "warning_count": 0,
            "recurring_pattern_count": 0,
            "notable_finding_count": 0,
            "findings": [],
            "time_buckets": [],
            "timestamps_available": False,
            "records_truncated": False,
            "findings_truncated": False,
            "unstructured_record_count": 0,
            "format_note": None,
            "scope_note": (
                "No analysis was performed because saved experiment artifacts are unavailable."
            ),
            "explanation_method": "transparent_rules",
            "advisory_note": ("No findings or cluster interpretations were generated."),
            "cluster_intelligence": ClusterIntelligenceResponse(
                status="unavailable",
                fitted_sample_count=None,
                total_cluster_count=None,
                truncated=False,
                clusters=[],
                unavailable_reason=reason,
            ),
        }
    )
