"""Bounded in-process clustering execution and artifact management."""

from __future__ import annotations

import hashlib
import json
import logging
import os
import shutil
import tempfile
import threading
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import numpy as np
from log_cluster.analytics.cluster_explainability import (
    ClusterExplanationAccumulator,
    persist_cluster_explanation,
    verify_cluster_explanation_directory,
)
from log_cluster.clustering.engine import (
    AgglomerativeConfig,
    ClusteringConfig,
    DBSCANConfig,
    HDBSCANConfig,
    KMeansConfig,
    MiniBatchKMeansConfig,
    fit_clustering,
    validate_clustering_config,
)
from log_cluster.clustering.evaluation import cluster_summary, evaluate_clustering
from log_cluster.clustering.experiment_runner import (
    ExperimentOutcome,
    ExperimentSpec,
    RepresentationArtifact,
    deterministic_shared_row_indices,
    estimate_experiment_resources_for_shape,
    persist_experiment_outcome,
    resource_gate,
    verify_experiment_artifact_directory,
)
from log_cluster.config.paths import PROJECT_ROOT
from sklearn.decomposition import PCA
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker
from threadpoolctl import threadpool_limits

from app.core.constants import MAX_API_SAMPLE_SIZE
from app.core.exceptions import AppError
from app.models import Experiment, ExperimentMetric
from app.repositories.experiments import ExperimentRepository
from app.services.explanation_source import CanonicalExplanationSource
from app.services.representations import RepresentationInfo, RepresentationRegistry

logger = logging.getLogger(__name__)
MAX_QUEUED_OR_RUNNING_EXPERIMENTS = 8
METRIC_SAMPLE_LIMIT = 2_000
API_ARTIFACT_REFERENCE_PREFIX = "api-experiments:"
_REDUCTION_ARTIFACT_PREFIXES = {
    "PCA": "pca",
    "TruncatedSVD": "svd",
}

ConfigType = (
    type[KMeansConfig]
    | type[MiniBatchKMeansConfig]
    | type[DBSCANConfig]
    | type[AgglomerativeConfig]
    | type[HDBSCANConfig]
)
ConfigFactory = Callable[[str, dict[str, Any]], ClusteringConfig]
ResourceEstimator = Callable[..., dict[str, Any]]
ResourceGate = Callable[[dict[str, Any]], tuple[bool, str]]


def _representation_artifact_reference(
    representation: RepresentationArtifact,
    component_count: int,
) -> str:
    prefix = _REDUCTION_ARTIFACT_PREFIXES.get(representation.method)
    if prefix is None:
        raise ValueError(f"Unsupported representation method: {representation.method}.")
    return f"{prefix}:{representation.name}:{component_count}"


@dataclass(frozen=True, slots=True)
class ExperimentCommand:
    """Validated request data accepted by the execution service."""

    algorithm: str
    representation_id: str
    component_count: int
    sample_size: int
    sampling_seed: int
    evaluation_seed: int
    parameters: dict[str, Any]
    idempotency_key: str | None = None


@dataclass(frozen=True, slots=True)
class ExperimentMetricSnapshot:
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


@dataclass(frozen=True, slots=True)
class ExperimentSnapshot:
    id: UUID
    algorithm: str
    representation: str
    configuration: dict[str, Any]
    component_count: int
    sample_size: int
    sample_seed: int
    evaluation_seed: int
    status: str
    created_at: datetime
    started_at: datetime | None
    completed_at: datetime | None
    duration_seconds: float | None
    input_artifact_reference: str
    input_checksum: str
    output_artifact_reference: str | None
    error_code: str | None
    error_summary: str | None


def build_clustering_config(
    algorithm: str,
    parameters: dict[str, Any],
) -> ClusteringConfig:
    """Construct only the five supported engine configs from allowlisted fields."""
    config_types: dict[str, ConfigType] = {
        "kmeans": KMeansConfig,
        "minibatch_kmeans": MiniBatchKMeansConfig,
        "dbscan": DBSCANConfig,
        "agglomerative": AgglomerativeConfig,
        "hdbscan": HDBSCANConfig,
    }
    config_type = config_types.get(algorithm)
    if config_type is None:
        raise ValueError("Unsupported clustering algorithm.")
    try:
        return config_type(**parameters)
    except TypeError as error:
        raise ValueError("Algorithm parameters do not match the supported configuration.") from error


class ExperimentService:
    """Owns the job lifecycle, database metadata, and API artifact boundary."""

    def __init__(
        self,
        session_factory: sessionmaker[Session],
        *,
        artifact_root: Path,
        registry: RepresentationRegistry | None = None,
        explanation_source: CanonicalExplanationSource | None = None,
        repository: ExperimentRepository | None = None,
        estimator: ResourceEstimator = estimate_experiment_resources_for_shape,
        gate: ResourceGate = resource_gate,
        config_factory: ConfigFactory = build_clustering_config,
    ) -> None:
        self._session_factory = session_factory
        self._artifact_root = artifact_root.resolve()
        self._registry = registry or RepresentationRegistry()
        self._explanation_source = explanation_source or CanonicalExplanationSource()
        self._repository = repository or ExperimentRepository()
        self._estimator = estimator
        self._gate = gate
        self._config_factory = config_factory
        self._executor: ThreadPoolExecutor | None = None
        self._submission_lock = threading.Lock()
        self._validate_output_root(self._artifact_root)

    def start(self) -> None:
        if self._executor is not None:
            return
        self._executor = ThreadPoolExecutor(
            max_workers=1,
            thread_name_prefix="log-cluster-experiment",
        )
        self._recover_interrupted_jobs()

    def shutdown(self) -> None:
        executor = self._executor
        if executor is None:
            return
        self._fail_queued_jobs(
            "backend_shutting_down",
            "The backend stopped before this queued experiment started.",
        )
        executor.shutdown(wait=False, cancel_futures=True)
        self._executor = None

    def list_representations(self) -> list[RepresentationInfo]:
        try:
            return self._registry.list()
        except AppError:
            raise
        except Exception as error:
            logger.exception("Representation discovery failed.")
            raise AppError(
                "representation_artifacts_unavailable",
                "Approved representation artifacts are missing or invalid.",
                503,
            ) from error

    def get_representation(self, representation_id: str) -> RepresentationInfo:
        try:
            return self._registry.info(representation_id)
        except AppError:
            raise
        except Exception as error:
            logger.exception("Representation detail lookup failed.")
            raise AppError(
                "representation_artifacts_unavailable",
                "Approved representation artifacts are missing or invalid.",
                503,
            ) from error

    def submit(self, command: ExperimentCommand) -> ExperimentSnapshot:
        if self._executor is None:
            raise AppError(
                "experiment_service_unavailable",
                "Experiment execution is not available.",
                503,
            )
        request_sha256 = self._request_sha256(command)
        with self._submission_lock:
            if command.idempotency_key is not None:
                existing = self._get_by_idempotency_key(command.idempotency_key)
                if existing is not None:
                    if existing.request_sha256 != request_sha256:
                        raise AppError(
                            "idempotency_conflict",
                            "The idempotency key was already used for a different request.",
                            409,
                        )
                    return self._snapshot(existing)

            if self._active_count() >= MAX_QUEUED_OR_RUNNING_EXPERIMENTS:
                raise AppError(
                    "experiment_queue_full",
                    "The local experiment queue is full; retry after a job finishes.",
                    429,
                )
            representation = self._registry.resolve(
                command.representation_id,
                verify=True,
            )
            config = self._validate_command(command, representation)
            resource = self._preflight(command, config, representation)
            configuration = {
                "parameters": asdict(config),
                "sampling_seed": command.sampling_seed,
                "evaluation_seed": command.evaluation_seed,
                "evaluation_sample_limit": min(command.sample_size, METRIC_SAMPLE_LIMIT),
                "resource_preflight": resource,
                "dimensionality_reduction": {
                    "method": representation.method,
                    "source_representation_id": representation.source_representation_id,
                    "component_count": representation.component_count,
                    "original_feature_count": representation.original_feature_count,
                    "explained_variance_ratio": representation.explained_variance_ratio,
                    "cumulative_explained_variance_ratio": (
                        representation.cumulative_explained_variance_ratio
                    ),
                    "processing_duration_seconds": (
                        representation.processing_duration_seconds
                    ),
                },
            }
            experiment = Experiment(
                id=uuid4(),
                algorithm=command.algorithm,
                representation=command.representation_id,
                configuration=configuration,
                component_count=command.component_count,
                sample_size=command.sample_size,
                sample_seed=command.sampling_seed,
                evaluation_seed=command.evaluation_seed,
                status="queued",
                input_artifact_reference=_representation_artifact_reference(
                    representation,
                    command.component_count,
                ),
                input_checksum=representation.source_artifact_matrix_sha256,
                request_sha256=request_sha256,
                idempotency_key=command.idempotency_key,
            )
            with self._session_factory() as session:
                session.add(experiment)
                try:
                    session.commit()
                    session.refresh(experiment)
                except IntegrityError:
                    session.rollback()
                    duplicate = (
                        self._repository.by_idempotency_key(
                            session,
                            command.idempotency_key,
                        )
                        if command.idempotency_key is not None
                        else None
                    )
                    if duplicate is None or duplicate.request_sha256 != request_sha256:
                        raise AppError(
                            "experiment_conflict",
                            "The experiment could not be queued because of a database conflict.",
                            409,
                        )
                    return self._snapshot(duplicate)

            try:
                self._executor.submit(self._run_experiment, experiment.id)
            except RuntimeError as error:
                logger.exception("Experiment worker could not be scheduled.")
                self._mark_failed(
                    experiment.id,
                    "execution_scheduler_unavailable",
                    "The local experiment worker could not accept this job.",
                )
                raise AppError(
                    "experiment_service_unavailable",
                    "The local experiment worker could not accept this job.",
                    503,
                ) from error
            return self.get_experiment(experiment.id)

    def list_experiments(
        self,
        *,
        algorithm: str | None,
        representation: str | None,
        status: str | None,
        limit: int,
        offset: int,
    ) -> tuple[list[ExperimentSnapshot], int]:
        with self._session_factory() as session:
            items, total = self._repository.page(
                session,
                algorithm=algorithm,
                representation=representation,
                status=status,
                limit=limit,
                offset=offset,
            )
            return [self._snapshot(item) for item in items], total

    def get_experiment(self, experiment_id: UUID) -> ExperimentSnapshot:
        with self._session_factory() as session:
            experiment = self._repository.get(session, experiment_id)
            if experiment is None:
                raise self._not_found()
            return self._snapshot(experiment)

    def get_metrics(self, experiment_id: UUID) -> ExperimentMetricSnapshot:
        with self._session_factory() as session:
            experiment = self._repository.get(session, experiment_id)
            if experiment is None:
                raise self._not_found()
            if experiment.status != "completed" or experiment.metrics is None:
                raise AppError(
                    "metrics_unavailable",
                    "Evaluation metrics are available only after successful completion.",
                    409,
                )
            return self._metric_snapshot(experiment.metrics)

    def get_clusters(
        self,
        experiment_id: UUID,
        *,
        limit: int,
        offset: int,
    ) -> dict[str, Any]:
        experiment = self.get_experiment(experiment_id)
        artifact_dir = self._verified_output_dir(experiment)
        labels_path = artifact_dir / "experiment" / "clustering" / "cluster_labels.npy"
        labels = np.load(labels_path, mmap_mode="r", allow_pickle=False)
        summary = cluster_summary(np.asarray(labels))
        sizes = summary["cluster_sizes"]
        items = [
            {
                "cluster_id": label,
                "record_count": count,
                "percentage": count / summary["sample_count"] * 100.0,
                "noise": label == -1,
            }
            for label, count in sorted(
                ((int(label), int(count)) for label, count in sizes.items()),
                key=lambda item: item[0],
            )
        ]
        if summary["noise_count"]:
            items.insert(
                0,
                {
                    "cluster_id": -1,
                    "record_count": summary["noise_count"],
                    "percentage": summary["noise_ratio"] * 100.0,
                    "noise": True,
                },
            )
        return {
            "items": items[offset : offset + limit],
            "total": len(items),
            "limit": limit,
            "offset": offset,
            "sample_count": summary["sample_count"],
            "cluster_count": summary["cluster_count"],
            "noise_count": summary["noise_count"],
            "noise_ratio": summary["noise_ratio"],
        }

    def get_cluster_visualization(
        self,
        experiment_id: UUID,
        *,
        limit: int,
        cluster_id: int | None,
    ) -> dict[str, Any]:
        """Project bounded fitted rows for display without changing stored labels."""
        experiment = self.get_experiment(experiment_id)
        if not experiment.input_artifact_reference.startswith("pca:"):
            raise AppError(
                "visualization_unavailable",
                "The PCA cluster visualization is unavailable for this representation.",
                409,
            )
        artifact_dir = self._verified_output_dir(experiment)
        if not 1 <= limit <= 2_000:
            raise ValueError("Visualization limit must be between 1 and 2,000.")
        representation = self._registry.resolve(experiment.representation, verify=True)
        if representation.scores.shape[1] < 2:
            raise AppError(
                "visualization_unavailable",
                "A 2D PCA visualization requires at least two PCA components.",
                409,
            )

        experiment_dir = artifact_dir / "experiment"
        row_indices = np.load(
            experiment_dir / "fit_source_row_indices.npy",
            mmap_mode="r",
            allow_pickle=False,
        )
        labels = np.load(
            experiment_dir / "clustering" / "cluster_labels.npy",
            mmap_mode="r",
            allow_pickle=False,
        )
        if (
            row_indices.ndim != 1
            or labels.ndim != 1
            or row_indices.size != labels.size
            or np.any(row_indices < 0)
            or np.any(row_indices >= representation.scores.shape[0])
            or representation.source_line_numbers.shape != representation.scores.shape[:1]
        ):
            raise ValueError("Visualization inputs have invalid row alignment.")

        sample_matrix = np.asarray(representation.scores[row_indices], dtype=np.float64)
        projection = PCA(n_components=2, svd_solver="full")
        coordinates = projection.fit_transform(sample_matrix)
        selected_positions = np.flatnonzero(
            np.ones(labels.size, dtype=bool)
            if cluster_id is None
            else labels == cluster_id
        )
        if selected_positions.size > limit:
            selected_positions = selected_positions[
                np.linspace(
                    0,
                    selected_positions.size - 1,
                    num=limit,
                    dtype=np.int64,
                )
            ]
        points = [
            {
                "record_id": int(
                    representation.source_line_numbers[int(row_indices[position])]
                ),
                "cluster_id": int(labels[position]),
                "x": float(coordinates[position, 0]),
                "y": float(coordinates[position, 1]),
            }
            for position in selected_positions
        ]
        return {
            "experiment_id": experiment_id,
            "method": "PCA",
            "sample_count": int(labels.size),
            "displayed_count": len(points),
            "cluster_filter_id": cluster_id,
            "explained_variance_ratio": [
                float(value) for value in projection.explained_variance_ratio_
            ],
            "points": points,
        }

    def get_explanations(
        self,
        experiment_id: UUID,
        *,
        limit: int,
        offset: int,
    ) -> dict[str, Any]:
        experiment = self.get_experiment(experiment_id)
        artifact_dir = self._verified_output_dir(experiment)
        explanation_dir = artifact_dir / "explanation"
        profiles = self._read_json_array(explanation_dir / "cluster_profiles.json")
        texts = self._read_json_array(
            explanation_dir / "cluster_text_explanations.json"
        )
        representatives = self._read_json_array(
            explanation_dir / "representative_records.json"
        )
        metadata = self._read_json_object(
            explanation_dir / "explanation_metadata.json"
        )
        start = offset
        end = offset + limit
        safe_metadata = {
            key: metadata[key]
            for key in (
                "input_experiment_sha256",
                "algorithm",
                "representation",
                "algorithm_configuration",
                "number_of_fit_records",
                "cluster_count",
                "noise_count",
                "noise_percentage",
                "representative_selection_method",
                "anomaly_labels_used",
                "source_line_numbers_used_as_features",
            )
            if key in metadata
        }
        return {
            "cluster_profiles": profiles[start:end],
            "cluster_text_explanations": texts[start:end],
            "representative_records": representatives[start:end],
            "noise_summary": self._read_json_object(
                explanation_dir / "noise_summary.json"
            ),
            "metadata": safe_metadata,
            "total": len(profiles),
            "limit": limit,
            "offset": offset,
        }

    def _validate_command(
        self,
        command: ExperimentCommand,
        representation: RepresentationArtifact,
    ) -> ClusteringConfig:
        if command.component_count != representation.component_count:
            raise AppError(
                "invalid_component_count",
                "The requested component count does not match the selected representation.",
                422,
            )
        if not 2 <= command.sample_size <= min(
            representation.scores.shape[0],
            MAX_API_SAMPLE_SIZE,
        ):
            raise AppError(
                "invalid_sample_size",
                "API experiments are limited to 5,000 available source rows.",
                422,
            )
        try:
            config = self._config_factory(command.algorithm, command.parameters)
            validate_clustering_config(config, command.sample_size)
            deterministic_shared_row_indices(
                total_rows=int(representation.scores.shape[0]),
                sample_size=command.sample_size,
                random_state=command.sampling_seed,
            )
            if not 0 <= command.evaluation_seed <= 2**32 - 1:
                raise ValueError("Evaluation seed is outside the supported range.")
        except (TypeError, ValueError) as error:
            raise AppError(
                "invalid_experiment_configuration",
                "The algorithm configuration or sample size is invalid.",
                422,
            ) from error
        return config

    def _preflight(
        self,
        command: ExperimentCommand,
        config: ClusteringConfig,
        representation: RepresentationArtifact,
    ) -> dict[str, Any]:
        resource = self._estimator(
            sample_count=command.sample_size,
            feature_count=int(representation.scores.shape[1]),
            dtype=representation.scores.dtype,
            config=config,
            evaluation_sample_size=min(command.sample_size, METRIC_SAMPLE_LIMIT),
        )
        permitted, reason = self._gate(resource)
        if not permitted:
            logger.warning(
                "Experiment resource preflight rejected algorithm=%s reason=%s",
                command.algorithm,
                reason,
            )
            raise AppError(
                "resource_limit_exceeded",
                "The experiment exceeds currently available resource limits.",
                503,
            )
        return resource

    def _run_experiment(self, experiment_id: UUID) -> None:
        started = time.perf_counter()
        artifact_dir: Path | None = None
        try:
            command, representation = self._begin_job(experiment_id)
            config = self._validate_command(command, representation)
            resource = self._preflight(command, config, representation)
            row_indices = deterministic_shared_row_indices(
                total_rows=int(representation.scores.shape[0]),
                sample_size=command.sample_size,
                random_state=command.sampling_seed,
            )
            matrix = np.asarray(representation.scores[row_indices])
            source_lines = np.asarray(
                representation.source_line_numbers[row_indices],
                dtype=np.int64,
            )
            input_reference = {
                "artifact_path": str(representation.artifact_dir),
                "artifact_manifest_sha256": representation.artifact_manifest_sha256,
                "representation": representation.name,
                "source_artifact_matrix_sha256": (
                    representation.source_artifact_matrix_sha256
                ),
                "source_line_numbers_array_sha256": representation.source_mapping_sha256,
            }
            with threadpool_limits(limits=1):
                model = fit_clustering(
                    matrix,
                    config,
                    source_line_numbers=source_lines,
                    input_representation=representation.name,
                    input_artifact_reference=input_reference,
                )
                evaluation = evaluate_clustering(
                    matrix,
                    model.labels,
                    random_state=command.evaluation_seed,
                    max_samples=min(command.sample_size, METRIC_SAMPLE_LIMIT),
                )
            outcome = ExperimentOutcome(
                experiment_id=str(experiment_id),
                spec=ExperimentSpec(
                    experiment_key=str(experiment_id),
                    config=config,
                    parameter_basis="validated API request",
                ),
                population=f"api_sample_{command.sample_size}",
                representation=representation,
                row_indices=row_indices,
                source_lines=source_lines,
                input_matrix=matrix,
                resource_preflight=resource,
                model=model,
                evaluation=evaluation,
                status="completed",
                duration_seconds=time.perf_counter() - started,
                repeatability={
                    "measured": False,
                    "reason": "one execution does not establish run stability",
                },
            )
            artifact_dir = self._persist_artifacts(
                experiment_id,
                command,
                config,
                outcome,
            )
            self._complete_job(
                experiment_id,
                evaluation,
                duration_seconds=time.perf_counter() - started,
            )
        except AppError as error:
            self._remove_artifacts(artifact_dir)
            if error.code != "experiment_not_queued":
                self._mark_failed(
                    experiment_id,
                    error.code,
                    error.message,
                    duration_seconds=time.perf_counter() - started,
                )
        except SQLAlchemyError:
            logger.exception("Experiment metadata could not be persisted.")
            self._remove_artifacts(artifact_dir)
            self._mark_failed(
                experiment_id,
                "database_persistence_failed",
                "Experiment metadata could not be saved.",
                duration_seconds=time.perf_counter() - started,
            )
        except MemoryError:
            logger.exception("Experiment exceeded available memory.")
            self._remove_artifacts(artifact_dir)
            self._mark_failed(
                experiment_id,
                "resource_limit_exceeded",
                "The experiment exceeded available memory.",
                duration_seconds=time.perf_counter() - started,
            )
        except (OSError, ValueError, TypeError, RuntimeError) as error:
            logger.exception("Experiment execution failed.")
            self._remove_artifacts(artifact_dir)
            code = (
                "artifact_storage_failed"
                if isinstance(error, OSError)
                else "experiment_execution_failed"
            )
            summary = (
                "The experiment artifact could not be stored."
                if isinstance(error, OSError)
                else "The experiment failed while fitting, evaluating, or explaining its sample."
            )
            self._mark_failed(
                experiment_id,
                code,
                summary,
                duration_seconds=time.perf_counter() - started,
            )
        except Exception:
            logger.exception("Unexpected experiment worker failure.")
            self._remove_artifacts(artifact_dir)
            self._mark_failed(
                experiment_id,
                "experiment_execution_failed",
                "The experiment failed during offline ML execution.",
                duration_seconds=time.perf_counter() - started,
            )

    def _begin_job(
        self,
        experiment_id: UUID,
    ) -> tuple[ExperimentCommand, RepresentationArtifact]:
        with self._session_factory() as session:
            experiment = self._repository.get(session, experiment_id)
            if experiment is None or experiment.status != "queued":
                raise AppError(
                    "experiment_not_queued",
                    "The experiment is no longer queued for execution.",
                    409,
                )
            parameters = experiment.configuration.get("parameters")
            if not isinstance(parameters, dict):
                raise TypeError("Stored experiment configuration is invalid.")
            command = ExperimentCommand(
                algorithm=experiment.algorithm,
                representation_id=experiment.representation,
                component_count=experiment.component_count,
                sample_size=experiment.sample_size,
                sampling_seed=experiment.sample_seed,
                evaluation_seed=experiment.evaluation_seed,
                parameters=parameters,
                idempotency_key=experiment.idempotency_key,
            )
        representation = self._registry.resolve(command.representation_id, verify=True)
        with self._session_factory() as session:
            experiment = session.get(Experiment, experiment_id)
            if experiment is None or experiment.status != "queued":
                raise AppError(
                    "experiment_not_queued",
                    "The experiment is no longer queued for execution.",
                    409,
                )
            experiment.status = "running"
            experiment.started_at = datetime.now(UTC)
            session.commit()
        return command, representation

    def _persist_artifacts(
        self,
        experiment_id: UUID,
        command: ExperimentCommand,
        config: ClusteringConfig,
        outcome: ExperimentOutcome,
    ) -> Path:
        self._artifact_root.mkdir(parents=True, exist_ok=True)
        final_dir = self._artifact_path(experiment_id)
        if final_dir.exists():
            raise FileExistsError("Experiment artifact already exists.")
        with tempfile.TemporaryDirectory(
            prefix=f".{experiment_id}-",
            dir=self._artifact_root,
        ) as temporary:
            stage_dir = Path(temporary) / "staged"
            stage_dir.mkdir()
            experiment_dir = stage_dir / "experiment"
            persisted = persist_experiment_outcome(outcome, experiment_dir)
            if persisted.get("status") != "completed":
                raise ValueError("Completed execution did not persist completed artifacts.")
            experiment_json = experiment_dir / "experiment.json"
            input_experiment_sha256 = self._file_sha256(experiment_json)
            explanation_data = self._explanation_source.load(
                outcome.representation,
                outcome.row_indices,
                outcome.source_lines,
            )
            if outcome.model is None:
                raise ValueError("Completed experiment is missing its fitted model.")
            accumulator = ClusterExplanationAccumulator(
                outcome.input_matrix,
                outcome.model.labels,
                outcome.row_indices,
                outcome.source_lines,
                algorithm=outcome.model.algorithm,
                estimator=outcome.model.estimator,
            )
            for record in explanation_data.records:
                accumulator.add(record)
            payload = accumulator.finalize(
                explanation_data.tfidf_matrix,
                explanation_data.tfidf_terms,
                {
                    "input_experiment_sha256": input_experiment_sha256,
                    "input_checksum": (
                        outcome.representation.source_artifact_matrix_sha256
                    ),
                    "representation": {
                        "name": outcome.representation.name,
                        "component_count": outcome.representation.component_count,
                        "matrix_checksum": (
                            outcome.representation.source_artifact_matrix_sha256
                        ),
                        "artifact_manifest_checksum": (
                            outcome.representation.artifact_manifest_sha256
                        ),
                    },
                    "algorithm_configuration": asdict(config),
                    "source_row_indices_sha256": self._array_sha256(outcome.row_indices),
                    "source_line_numbers_sha256": self._array_sha256(
                        outcome.source_lines
                    ),
                    "sampling_seed": command.sampling_seed,
                    "evaluation_seed": command.evaluation_seed,
                    "explanation_method": (
                        "Existing deterministic cluster explanation accumulator."
                    ),
                },
            )
            explanation_dir = stage_dir / "explanation"
            persist_cluster_explanation(payload, explanation_dir)
            self._write_json(
                stage_dir / "api_experiment.json",
                {
                    "artifact_format_version": 1,
                    "experiment_id": str(experiment_id),
                    "status": "completed",
                    "algorithm": outcome.model.algorithm,
                    "representation": command.representation_id,
                    "component_count": command.component_count,
                    "sample_size": command.sample_size,
                    "sampling_seed": command.sampling_seed,
                    "evaluation_seed": command.evaluation_seed,
                    "input_checksum": outcome.representation.source_artifact_matrix_sha256,
                    "input_artifact_reference": _representation_artifact_reference(
                        outcome.representation,
                        command.component_count,
                    ),
                    "fit_duration_seconds": (
                        outcome.model.metadata["execution"]["duration_seconds"]
                    ),
                    "anomaly_labels_used": False,
                },
            )
            files = {
                "api_experiment.json": self._file_sha256(
                    stage_dir / "api_experiment.json"
                ),
                "experiment/artifact_manifest.json": self._file_sha256(
                    experiment_dir / "artifact_manifest.json"
                ),
                "explanation/artifact_manifest.json": self._file_sha256(
                    explanation_dir / "artifact_manifest.json"
                ),
            }
            self._write_json(
                stage_dir / "artifact_manifest.json",
                {
                    "artifact_format_version": 1,
                    "experiment_id": str(experiment_id),
                    "files": files,
                },
            )
            os.replace(stage_dir, final_dir)
        try:
            self._verify_api_artifact_directory(final_dir, experiment_id)
        except Exception:
            self._remove_artifacts(final_dir)
            raise
        return final_dir

    def _complete_job(
        self,
        experiment_id: UUID,
        evaluation: Any,
        *,
        duration_seconds: float,
    ) -> None:
        summary = evaluation.cluster_summary
        metrics = evaluation.metrics
        metric_row = ExperimentMetric(
            experiment_id=experiment_id,
            silhouette_score=metrics["silhouette"].value,
            davies_bouldin_index=metrics["davies_bouldin"].value,
            calinski_harabasz_score=metrics["calinski_harabasz"].value,
            cluster_count=summary["cluster_count"],
            noise_ratio=summary["noise_ratio"],
            noise_count=summary["noise_count"],
            sample_count=summary["sample_count"],
            evaluation_sample_count=int(
                evaluation.evaluation_sample_indices.size
            ),
            minimum_cluster_size=summary["minimum_cluster_size"],
            maximum_cluster_size=summary["maximum_cluster_size"],
            average_cluster_size=summary["average_cluster_size"],
            metric_details=evaluation.to_dict(),
        )
        with self._session_factory() as session:
            experiment = self._repository.get(session, experiment_id)
            if experiment is None or experiment.status != "running":
                raise SQLAlchemyError("Experiment status changed before completion.")
            experiment.status = "completed"
            experiment.completed_at = datetime.now(UTC)
            experiment.duration_seconds = duration_seconds
            experiment.output_artifact_reference = (
                f"{API_ARTIFACT_REFERENCE_PREFIX}{experiment_id}"
            )
            experiment.error_code = None
            experiment.error_summary = None
            session.add(metric_row)
            session.commit()

    def _mark_failed(
        self,
        experiment_id: UUID,
        code: str,
        summary: str,
        *,
        duration_seconds: float | None = None,
    ) -> None:
        try:
            with self._session_factory() as session:
                experiment = self._repository.get(session, experiment_id)
                if experiment is None or experiment.status == "completed":
                    return
                experiment.status = "failed"
                experiment.completed_at = datetime.now(UTC)
                experiment.duration_seconds = duration_seconds
                experiment.error_code = code[:64]
                experiment.error_summary = summary[:255]
                session.commit()
        except SQLAlchemyError:
            logger.exception("Could not persist failed experiment status.")

    def _recover_interrupted_jobs(self) -> None:
        try:
            with self._session_factory() as session:
                interrupted = list(
                    session.scalars(
                        select(Experiment).where(
                            Experiment.status.in_(("queued", "running"))
                        )
                    ).all()
                )
                for experiment in interrupted:
                    experiment.status = "failed"
                    experiment.completed_at = datetime.now(UTC)
                    experiment.error_code = "backend_restarted"
                    experiment.error_summary = (
                        "The backend restarted before this experiment completed."
                    )
                if interrupted:
                    session.commit()
        except SQLAlchemyError:
            logger.exception("Interrupted experiment recovery could not access the database.")

    def _fail_queued_jobs(self, code: str, summary: str) -> None:
        try:
            with self._session_factory() as session:
                queued = list(
                    session.scalars(
                        select(Experiment).where(Experiment.status == "queued")
                    ).all()
                )
                for experiment in queued:
                    experiment.status = "failed"
                    experiment.completed_at = datetime.now(UTC)
                    experiment.error_code = code
                    experiment.error_summary = summary
                if queued:
                    session.commit()
        except SQLAlchemyError:
            logger.exception("Queued experiments could not be marked failed on shutdown.")

    def _active_count(self) -> int:
        with self._session_factory() as session:
            return self._repository.active_count(session)

    def _get_by_idempotency_key(self, key: str) -> Experiment | None:
        with self._session_factory() as session:
            experiment = self._repository.by_idempotency_key(session, key)
            if experiment is not None:
                session.expunge(experiment)
            return experiment

    def _verified_output_dir(self, experiment: ExperimentSnapshot) -> Path:
        if (
            experiment.status != "completed"
            or experiment.output_artifact_reference
            != f"{API_ARTIFACT_REFERENCE_PREFIX}{experiment.id}"
        ):
            raise AppError(
                "experiment_artifact_unavailable",
                "Completed artifacts are not available for this experiment.",
                409,
            )
        artifact_dir = self._artifact_path(experiment.id)
        try:
            self._verify_api_artifact_directory(artifact_dir, experiment.id)
        except Exception as error:
            logger.exception("Experiment output failed integrity validation.")
            raise AppError(
                "experiment_artifact_invalid",
                "The experiment output is missing or failed integrity validation.",
                503,
            ) from error
        return artifact_dir

    def _verify_api_artifact_directory(
        self,
        artifact_dir: Path,
        experiment_id: UUID,
    ) -> None:
        manifest = self._read_json_object(artifact_dir / "artifact_manifest.json")
        expected_files = {
            "api_experiment.json",
            "experiment/artifact_manifest.json",
            "explanation/artifact_manifest.json",
        }
        files = manifest.get("files")
        if (
            manifest.get("artifact_format_version") != 1
            or manifest.get("experiment_id") != str(experiment_id)
            or not isinstance(files, dict)
            or set(files) != expected_files
        ):
            raise ValueError("API experiment manifest is invalid.")
        for relative_path, expected_hash in files.items():
            if (
                not isinstance(relative_path, str)
                or not isinstance(expected_hash, str)
                or self._file_sha256(artifact_dir / relative_path) != expected_hash
            ):
                raise ValueError("API experiment artifact checksum mismatch.")
        api_metadata = self._read_json_object(artifact_dir / "api_experiment.json")
        experiment_metadata = verify_experiment_artifact_directory(
            artifact_dir / "experiment"
        )
        verify_cluster_explanation_directory(artifact_dir / "explanation")
        if (
            api_metadata.get("experiment_id") != str(experiment_id)
            or api_metadata.get("status") != "completed"
            or api_metadata.get("anomaly_labels_used") is not False
            or experiment_metadata.get("experiment_id") != str(experiment_id)
            or experiment_metadata.get("status") != "completed"
        ):
            raise ValueError("API experiment metadata does not match its artifacts.")

    def _artifact_path(self, experiment_id: UUID) -> Path:
        root = self._artifact_root.resolve()
        path = (root / str(experiment_id)).resolve()
        if path.parent != root or path.name != str(experiment_id):
            raise AppError(
                "experiment_artifact_unavailable",
                "The experiment artifact reference is invalid.",
                503,
            )
        return path

    @staticmethod
    def _validate_output_root(output_root: Path) -> None:
        protected = (
            PROJECT_ROOT / "storage" / "artifacts" / "tfidf_hdfs_v1",
            PROJECT_ROOT / "storage" / "artifacts" / "feature_integration_hdfs_v1",
            PROJECT_ROOT / "storage" / "artifacts" / "svd_hdfs_v1",
            PROJECT_ROOT / "storage" / "artifacts" / "pca_hdfs_v1",
            PROJECT_ROOT / "storage" / "artifacts" / "clustering_hdfs_v1",
            PROJECT_ROOT / "storage" / "artifacts" / "cluster_explainability_hdfs_v1",
            PROJECT_ROOT / "storage" / "processed",
            PROJECT_ROOT / "Data" / "raw",
        )
        for protected_root in protected:
            resolved_protected = protected_root.resolve()
            if (
                output_root == resolved_protected
                or resolved_protected in output_root.parents
                or output_root in resolved_protected.parents
            ):
                raise ValueError("API experiment artifacts cannot overlap protected inputs.")

    def _snapshot(self, experiment: Experiment) -> ExperimentSnapshot:
        public_configuration = dict(experiment.configuration)
        public_configuration.pop("resource_preflight", None)
        return ExperimentSnapshot(
            id=experiment.id,
            algorithm=experiment.algorithm,
            representation=experiment.representation,
            configuration=public_configuration,
            component_count=experiment.component_count,
            sample_size=experiment.sample_size,
            sample_seed=experiment.sample_seed,
            evaluation_seed=experiment.evaluation_seed,
            status=experiment.status,
            created_at=experiment.created_at,
            started_at=experiment.started_at,
            completed_at=experiment.completed_at,
            duration_seconds=experiment.duration_seconds,
            input_artifact_reference=experiment.input_artifact_reference,
            input_checksum=experiment.input_checksum,
            output_artifact_reference=experiment.output_artifact_reference,
            error_code=experiment.error_code,
            error_summary=experiment.error_summary,
        )

    @staticmethod
    def _metric_snapshot(metric: ExperimentMetric) -> ExperimentMetricSnapshot:
        return ExperimentMetricSnapshot(
            silhouette_score=metric.silhouette_score,
            davies_bouldin_index=metric.davies_bouldin_index,
            calinski_harabasz_score=metric.calinski_harabasz_score,
            cluster_count=metric.cluster_count,
            noise_ratio=metric.noise_ratio,
            noise_count=metric.noise_count,
            sample_count=metric.sample_count,
            evaluation_sample_count=metric.evaluation_sample_count,
            minimum_cluster_size=metric.minimum_cluster_size,
            maximum_cluster_size=metric.maximum_cluster_size,
            average_cluster_size=metric.average_cluster_size,
            metric_details=dict(metric.metric_details),
        )

    @staticmethod
    def _request_sha256(command: ExperimentCommand) -> str:
        payload = {
            "algorithm": command.algorithm,
            "representation_id": command.representation_id,
            "component_count": command.component_count,
            "sample_size": command.sample_size,
            "sampling_seed": command.sampling_seed,
            "evaluation_seed": command.evaluation_seed,
            "parameters": command.parameters,
        }
        canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), allow_nan=False)
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()

    @staticmethod
    def _read_json_object(path: Path) -> dict[str, Any]:
        with path.open(encoding="utf-8") as source:
            payload = json.load(source)
        if not isinstance(payload, dict):
            raise TypeError("Persisted artifact metadata is not an object.")
        return payload

    @staticmethod
    def _read_json_array(path: Path) -> list[Any]:
        with path.open(encoding="utf-8") as source:
            payload = json.load(source)
        if not isinstance(payload, list):
            raise TypeError("Persisted explanation artifact is not an array.")
        return payload

    @staticmethod
    def _write_json(path: Path, payload: dict[str, Any]) -> None:
        with path.open("w", encoding="utf-8", newline="\n") as destination:
            json.dump(payload, destination, ensure_ascii=False, indent=2, allow_nan=False)

    @staticmethod
    def _file_sha256(path: Path) -> str:
        digest = hashlib.sha256()
        with path.open("rb") as source:
            for block in iter(lambda: source.read(1024 * 1024), b""):
                digest.update(block)
        return digest.hexdigest()

    @staticmethod
    def _array_sha256(array: np.ndarray) -> str:
        digest = hashlib.sha256()
        for block_start in range(0, array.shape[0], 65_536):
            digest.update(np.ascontiguousarray(array[block_start : block_start + 65_536]).tobytes())
        return digest.hexdigest()

    @staticmethod
    def _remove_artifacts(artifact_dir: Path | None) -> None:
        if artifact_dir is not None and artifact_dir.exists():
            shutil.rmtree(artifact_dir)

    @staticmethod
    def _not_found() -> AppError:
        return AppError("experiment_not_found", "The experiment does not exist.", 404)
