"""Synthetic integration tests for experiment execution and persistence."""

from __future__ import annotations

import json
import time
from pathlib import Path
from uuid import UUID, uuid4

import numpy as np
import pytest
from log_cluster.clustering.experiment_runner import deterministic_shared_row_indices
from sqlalchemy import inspect, select

from app.core.exceptions import AppError
from app.models import Experiment
from app.services.experiments import ExperimentCommand, ExperimentService
from tests.conftest import ExperimentTestEnvironment, SyntheticExplanationSource


def _command(
    *,
    sample_size: int = 6,
    idempotency_key: str | None = None,
    algorithm: str = "kmeans",
    parameters: dict[str, object] | None = None,
) -> ExperimentCommand:
    return ExperimentCommand(
        algorithm=algorithm,
        representation_id="tfidf_reference_pca_100",
        component_count=100,
        sample_size=sample_size,
        sampling_seed=42,
        evaluation_seed=42,
        parameters=parameters
        or {"n_clusters": 2, "random_state": 42, "n_init": 2},
        idempotency_key=idempotency_key,
    )


def _wait_for_terminal_status(
    environment: ExperimentTestEnvironment,
    experiment_id: UUID,
) -> str:
    deadline = time.monotonic() + 15
    status = "queued"
    while time.monotonic() < deadline:
        experiment = environment.service.get_experiment(experiment_id)
        status = experiment.status
        if status not in {"queued", "running"}:
            return status
        time.sleep(0.02)
    raise AssertionError(f"Experiment did not finish in time; status={status}")


def test_synthetic_experiment_completes_and_persists_aligned_artifacts(
    experiment_environment: ExperimentTestEnvironment,
) -> None:
    environment = experiment_environment
    created = environment.service.submit(_command())

    assert _wait_for_terminal_status(environment, created.id) == "completed"
    completed = environment.service.get_experiment(created.id)
    metrics = environment.service.get_metrics(created.id)
    clusters = environment.service.get_clusters(created.id, limit=10, offset=0)
    visualization = environment.service.get_cluster_visualization(
        created.id,
        limit=10,
        cluster_id=None,
    )
    explanations = environment.service.get_explanations(
        created.id,
        limit=10,
        offset=0,
    )
    artifact_dir = environment.artifact_root / str(created.id)

    assert completed.started_at is not None
    assert completed.completed_at is not None
    assert completed.output_artifact_reference == f"api-experiments:{created.id}"
    assert completed.input_artifact_reference == "pca:tfidf_reference_pca_100:100"
    assert metrics.sample_count == 6
    assert metrics.cluster_count == 2
    assert clusters["total"] == 2
    assert sum(item["record_count"] for item in clusters["items"]) == 6
    assert visualization["method"] == "PCA"
    assert visualization["displayed_count"] == 6
    assert len(explanations["cluster_profiles"]) == 2
    assert "artifact_path" not in json.dumps(explanations)
    assert "blk_123" not in json.dumps(explanations)
    assert "10.1.2.3" not in json.dumps(explanations)

    row_indices = np.load(
        artifact_dir / "experiment" / "fit_source_row_indices.npy",
        allow_pickle=False,
    )
    source_lines = np.load(
        artifact_dir / "experiment" / "clustering" / "source_line_numbers.npy",
        allow_pickle=False,
    )
    expected_rows = deterministic_shared_row_indices(8, 6, 42)
    assert np.array_equal(row_indices, expected_rows)
    assert np.array_equal(
        source_lines,
        environment.representation.source_line_numbers[row_indices],
    )
    assert {
        point["record_id"] for point in visualization["points"]
    } == set(source_lines.tolist())
    persisted_labels = np.load(
        artifact_dir / "experiment" / "clustering" / "cluster_labels.npy",
        allow_pickle=False,
    )
    assert {
        point["cluster_id"] for point in visualization["points"]
    } == set(persisted_labels.tolist())
    assert (artifact_dir / "artifact_manifest.json").is_file()

    with environment.session_factory() as session:
        stored = session.get(Experiment, created.id)
        assert stored is not None
        assert stored.status == "completed"
        experiment_columns = {
            column["name"]
            for column in inspect(environment.engine).get_columns("experiments")
        }
        assert not experiment_columns.intersection(
            {"labels", "cluster_labels", "matrix", "embedding"}
        )


@pytest.mark.parametrize(
    ("algorithm", "parameters"),
    [
        ("kmeans", {"n_clusters": 2, "random_state": 42, "n_init": 2}),
        (
            "minibatch_kmeans",
            {"n_clusters": 2, "random_state": 42, "n_init": 2, "batch_size": 4},
        ),
        ("dbscan", {"eps": 0.5, "min_samples": 2}),
        ("agglomerative", {"n_clusters": 2}),
        ("hdbscan", {"min_cluster_size": 2, "min_samples": 2}),
    ],
)
def test_supported_algorithms_fit_pca_representation(
    experiment_environment: ExperimentTestEnvironment,
    algorithm: str,
    parameters: dict[str, object],
) -> None:
    environment = experiment_environment
    created = environment.service.submit(
        _command(
            algorithm=algorithm,
            parameters=parameters,
        )
    )

    assert _wait_for_terminal_status(environment, created.id) == "completed"
    cluster_metadata = json.loads(
        (
            environment.artifact_root
            / str(created.id)
            / "experiment"
            / "clustering"
            / "metadata.json"
        ).read_text(encoding="utf-8")
    )
    assert cluster_metadata["input"]["representation"] == "tfidf_reference_pca_100"
    assert cluster_metadata["input"]["feature_count"] == 100


def test_idempotency_reuses_identical_job_and_rejects_changed_payload(
    experiment_environment: ExperimentTestEnvironment,
) -> None:
    service = experiment_environment.service
    first = service.submit(_command(idempotency_key="same-request"))
    second = service.submit(_command(idempotency_key="same-request"))

    assert first.id == second.id
    with pytest.raises(AppError) as error:
        service.submit(_command(sample_size=7, idempotency_key="same-request"))
    assert error.value.status_code == 409


def test_failed_explanation_marks_experiment_failed_without_completed_artifact(
    experiment_environment: ExperimentTestEnvironment,
    tmp_path: Path,
) -> None:
    environment = experiment_environment
    source = SyntheticExplanationSource(fail=True)
    service = ExperimentService(
        environment.session_factory,
        artifact_root=tmp_path / "failed_experiment_artifacts",
        registry=environment.registry,
        explanation_source=source,
        estimator=environment.estimator,
        gate=lambda _: (True, "synthetic resource allowance"),
    )
    service.start()
    try:
        created = service.submit(_command())
        assert _wait_for_terminal_status(
            ExperimentTestEnvironment(
                service=service,
                session_factory=environment.session_factory,
                engine=environment.engine,
                representation=environment.representation,
                artifact_root=tmp_path / "failed_experiment_artifacts",
                registry=environment.registry,
                explanation_source=source,
                estimator=environment.estimator,
            ),
            created.id,
        ) == "failed"
        failed = service.get_experiment(created.id)
        assert failed.output_artifact_reference is None
        assert failed.error_code == "experiment_execution_failed"
        assert failed.error_summary is not None
        assert "synthetic explanation source failure" not in failed.error_summary
        assert not (tmp_path / "failed_experiment_artifacts" / str(created.id)).exists()
    finally:
        service.shutdown()


def test_resource_gate_rejects_before_persisting_a_job(
    experiment_environment: ExperimentTestEnvironment,
    tmp_path: Path,
) -> None:
    environment = experiment_environment
    service = ExperimentService(
        environment.session_factory,
        artifact_root=tmp_path / "resource_rejected_artifacts",
        registry=environment.registry,
        explanation_source=environment.explanation_source,
        estimator=environment.estimator,
        gate=lambda _: (False, "memory reserve unavailable"),
    )
    service.start()
    try:
        with pytest.raises(AppError) as error:
            service.submit(_command())
        assert error.value.code == "resource_limit_exceeded"
        with environment.session_factory() as session:
            assert session.scalar(select(Experiment)) is None
    finally:
        service.shutdown()


def test_noise_is_reported_separately_from_non_noise_clusters(
    experiment_environment: ExperimentTestEnvironment,
) -> None:
    environment = experiment_environment
    command = _command(
        algorithm="dbscan",
        parameters={"eps": 0.01, "min_samples": 2, "metric": "euclidean"},
    )
    created = environment.service.submit(command)

    assert _wait_for_terminal_status(environment, created.id) == "completed"
    clusters = environment.service.get_clusters(created.id, limit=10, offset=0)
    visualization = environment.service.get_cluster_visualization(
        created.id,
        limit=10,
        cluster_id=-1,
    )
    explanations = environment.service.get_explanations(
        created.id,
        limit=10,
        offset=0,
    )

    assert clusters["cluster_count"] == 0
    assert clusters["noise_count"] == command.sample_size
    assert clusters["total"] == 1
    assert clusters["items"][0]["cluster_id"] == -1
    assert clusters["items"][0]["noise"] is True
    assert visualization["cluster_filter_id"] == -1
    assert {
        point["cluster_id"] for point in visualization["points"]
    } == {-1}
    assert visualization["displayed_count"] == command.sample_size
    assert explanations["cluster_profiles"] == []
    assert explanations["noise_summary"]["noise_count"] == command.sample_size


def test_api_database_stores_metadata_not_cluster_arrays(
    experiment_environment: ExperimentTestEnvironment,
) -> None:
    columns = {
        column["name"]
        for table in ("experiments", "experiment_metrics")
        for column in inspect(experiment_environment.engine).get_columns(table)
    }

    assert not columns.intersection(
        {"labels", "cluster_labels", "matrix", "embedding", "source_rows"}
    )


def test_restart_marks_queued_and_running_jobs_failed(
    experiment_environment: ExperimentTestEnvironment,
    tmp_path: Path,
) -> None:
    environment = experiment_environment
    queued_id = uuid4()
    running_id = uuid4()
    with environment.session_factory() as session:
        for experiment_id, status in (
            (queued_id, "queued"),
            (running_id, "running"),
        ):
            session.add(
                Experiment(
                    id=experiment_id,
                    algorithm="kmeans",
                    representation="tfidf_reference",
                    configuration={"parameters": {"n_clusters": 2}},
                    component_count=100,
                    sample_size=6,
                    sample_seed=42,
                    evaluation_seed=42,
                    status=status,
                    input_artifact_reference="svd:tfidf_reference:100",
                    input_checksum="b" * 64,
                    request_sha256="a" * 64,
                )
            )
        session.commit()

    restarted = ExperimentService(
        environment.session_factory,
        artifact_root=tmp_path / "restart_artifacts",
        registry=environment.registry,
        explanation_source=environment.explanation_source,
        estimator=environment.estimator,
        gate=lambda _: (True, "synthetic resource allowance"),
    )
    restarted.start()
    try:
        assert restarted.get_experiment(queued_id).status == "failed"
        assert restarted.get_experiment(running_id).status == "failed"
        assert restarted.get_experiment(queued_id).error_code == "backend_restarted"
    finally:
        restarted.shutdown()
