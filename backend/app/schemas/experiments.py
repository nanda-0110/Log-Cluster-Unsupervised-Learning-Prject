"""Validated experiment requests and path-free API response models."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator
from pydantic import ValidationError as PydanticValidationError

from app.core.constants import MAX_API_SAMPLE_SIZE

Algorithm = Literal[
    "kmeans",
    "minibatch_kmeans",
    "dbscan",
    "agglomerative",
    "hdbscan",
]
ExperimentStatus = Literal["queued", "running", "completed", "failed"]
Metric = Literal[
    "euclidean",
    "manhattan",
    "cityblock",
    "l1",
    "l2",
    "cosine",
    "minkowski",
    "chebyshev",
]


class _ParameterModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class KMeansParameters(_ParameterModel):
    n_clusters: int = Field(default=8, ge=2, le=MAX_API_SAMPLE_SIZE)
    random_state: int = Field(default=42, ge=0, le=2**32 - 1)
    init: Literal["k-means++", "random"] = "k-means++"
    n_init: int = Field(default=10, ge=1, le=50)
    max_iter: int = Field(default=300, ge=1, le=1_000)
    tol: float = Field(default=1e-4, ge=0.0, le=1.0)


class MiniBatchKMeansParameters(_ParameterModel):
    n_clusters: int = Field(default=8, ge=2, le=MAX_API_SAMPLE_SIZE)
    random_state: int = Field(default=42, ge=0, le=2**32 - 1)
    init: Literal["k-means++", "random"] = "k-means++"
    n_init: int = Field(default=10, ge=1, le=50)
    max_iter: int = Field(default=100, ge=1, le=1_000)
    batch_size: int = Field(default=1_024, ge=1, le=8_192)
    max_no_improvement: int = Field(default=10, ge=1, le=100)
    tol: float = Field(default=0.0, ge=0.0, le=1.0)


class DBSCANParameters(_ParameterModel):
    eps: float = Field(default=0.5, gt=0.0, le=1_000_000.0)
    min_samples: int = Field(default=5, ge=1, le=MAX_API_SAMPLE_SIZE)
    metric: Metric = "euclidean"


class AgglomerativeParameters(_ParameterModel):
    n_clusters: int = Field(default=2, ge=2, le=2_000)
    linkage: Literal["ward", "complete", "average", "single"] = "ward"
    metric: Metric = "euclidean"


class HDBSCANParameters(_ParameterModel):
    min_cluster_size: int = Field(default=5, ge=2, le=MAX_API_SAMPLE_SIZE)
    min_samples: int | None = Field(default=None, ge=1, le=MAX_API_SAMPLE_SIZE)
    metric: Metric = "euclidean"
    cluster_selection_method: Literal["eom", "leaf"] = "eom"


class ExperimentCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    algorithm: Algorithm
    representation_id: str = Field(pattern=r"^[a-z0-9_]{1,64}$")
    component_count: int = Field(default=100, ge=1, le=500)
    sample_size: int = Field(default=2_000, ge=2, le=MAX_API_SAMPLE_SIZE)
    sampling_seed: int = Field(default=42, ge=0, le=2**32 - 1)
    evaluation_seed: int = Field(default=42, ge=0, le=2**32 - 1)
    parameters: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def validate_algorithm_parameters(self) -> ExperimentCreateRequest:
        parameter_models: dict[str, type[_ParameterModel]] = {
            "kmeans": KMeansParameters,
            "minibatch_kmeans": MiniBatchKMeansParameters,
            "dbscan": DBSCANParameters,
            "agglomerative": AgglomerativeParameters,
            "hdbscan": HDBSCANParameters,
        }
        try:
            validated = parameter_models[self.algorithm].model_validate(self.parameters)
        except PydanticValidationError as error:
            raise ValueError(
                f"Invalid or unsupported parameters for {self.algorithm}."
            ) from error
        self.parameters = validated.model_dump()
        return self


class RepresentationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    representation_id: str
    source_representation_id: str
    method: Literal["PCA", "TruncatedSVD"]
    component_count: int
    row_count: int
    feature_count: int
    original_feature_count: int
    explained_variance_ratio: float
    cumulative_explained_variance_ratio: float
    processing_duration_seconds: float
    matrix_checksum: str
    artifact_manifest_checksum: str


class ExperimentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    algorithm: Algorithm
    representation: str
    configuration: dict[str, Any]
    component_count: int
    sample_size: int
    sample_seed: int
    evaluation_seed: int
    status: ExperimentStatus
    created_at: datetime
    started_at: datetime | None
    completed_at: datetime | None
    duration_seconds: float | None
    input_artifact_reference: str
    input_checksum: str
    output_artifact_reference: str | None
    error_code: str | None
    error_summary: str | None


class ExperimentListResponse(BaseModel):
    items: list[ExperimentResponse]
    total: int
    limit: int
    offset: int


class ExperimentStatusResponse(BaseModel):
    id: UUID
    status: ExperimentStatus
    created_at: datetime
    started_at: datetime | None
    completed_at: datetime | None
    duration_seconds: float | None
    error_code: str | None
    error_summary: str | None


class ExperimentMetricResponse(BaseModel):
    experiment_id: UUID
    silhouette_score: float | None
    davies_bouldin_index: float | None
    calinski_harabasz_score: float | None
    cluster_count: int
    noise_ratio: float
    noise_count: int
    sample_count: int
    evaluation_sample_count: int
    minimum_cluster_size: int | None
    maximum_cluster_size: int | None
    average_cluster_size: float | None
    metric_details: dict[str, Any]


class ClusterItem(BaseModel):
    cluster_id: int
    record_count: int
    percentage: float
    noise: bool


class ClusterPageResponse(BaseModel):
    items: list[ClusterItem]
    total: int
    limit: int
    offset: int
    sample_count: int
    cluster_count: int
    noise_count: int
    noise_ratio: float


class ClusterVisualizationPoint(BaseModel):
    record_id: int
    cluster_id: int
    x: float
    y: float


class ClusterVisualizationResponse(BaseModel):
    experiment_id: UUID
    method: Literal["PCA"]
    sample_count: int
    displayed_count: int
    cluster_filter_id: int | None
    explained_variance_ratio: list[float]
    points: list[ClusterVisualizationPoint]


class ExplanationPageResponse(BaseModel):
    cluster_profiles: list[dict[str, Any]]
    cluster_text_explanations: list[dict[str, Any]]
    representative_records: list[dict[str, Any]]
    noise_summary: dict[str, Any]
    metadata: dict[str, Any]
    total: int
    limit: int
    offset: int
