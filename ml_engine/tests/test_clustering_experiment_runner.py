"""Tests for deterministic experiment planning and provenance envelopes."""

from pathlib import Path

import numpy as np
import pytest

from log_cluster.clustering.engine import DBSCANConfig, KMeansConfig, fit_clustering
from log_cluster.clustering.evaluation import evaluate_clustering
from log_cluster.clustering.experiment_runner import (
    ExperimentOutcome,
    ExperimentSpec,
    RepresentationArtifact,
    build_shared_subset_plan,
    deterministic_shared_row_indices,
    estimate_experiment_resources_for_shape,
    persist_experiment_outcome,
    resource_gate,
    verify_experiment_artifact_directory,
)


def _synthetic_outcome(tmp_path: Path) -> ExperimentOutcome:
    matrix = np.array(
        [
            [0.0, 0.0],
            [0.1, 0.0],
            [0.0, 0.1],
            [5.0, 5.0],
            [5.1, 5.0],
            [5.0, 5.1],
        ],
        dtype=np.float64,
    )
    source_lines = np.arange(101, 107, dtype=np.int64)
    row_indices = np.arange(matrix.shape[0], dtype=np.int64)
    artifact_dir = tmp_path / "source_representation"
    artifact_dir.mkdir()
    np.save(artifact_dir / "source_line_numbers.npy", source_lines, allow_pickle=False)
    representation = RepresentationArtifact(
        name="synthetic_pca_2",
        artifact_dir=artifact_dir,
        scores=matrix,
        source_line_numbers=source_lines,
        artifact_manifest_sha256="a" * 64,
        source_artifact_matrix_sha256="b" * 64,
        source_mapping_sha256="c" * 64,
        component_count=2,
        original_feature_count=4,
        explained_variance_ratio=0.8,
        cumulative_explained_variance_ratio=0.8,
        processing_duration_seconds=0.01,
        method="PCA",
        source_representation_id="synthetic",
    )
    config = KMeansConfig(n_clusters=2, random_state=42, n_init=5)
    spec = ExperimentSpec(
        experiment_key="kmeans_k2_seed42",
        config=config,
        parameter_basis="synthetic test",
    )
    model = fit_clustering(
        matrix,
        config,
        source_line_numbers=source_lines,
        input_representation="synthetic_pca_2",
        input_artifact_reference={
            "artifact_path": str(artifact_dir),
            "artifact_manifest_sha256": "a" * 64,
            "representation": "synthetic",
            "source_artifact_matrix_sha256": "b" * 64,
            "source_line_numbers_array_sha256": "c" * 64,
        },
    )
    evaluation = evaluate_clustering(matrix, model.labels)
    return ExperimentOutcome(
        experiment_id="kmeans_k2_seed42",
        spec=spec,
        population="shared_subset_2000",
        representation=representation,
        row_indices=row_indices,
        source_lines=source_lines,
        input_matrix=matrix,
        resource_preflight={"test": True},
        model=model,
        evaluation=evaluation,
        status="completed",
        duration_seconds=0.01,
        repeatability={"measured": False, "reason": "single synthetic run"},
    )


def test_shared_row_selection_is_sorted_unique_and_reproducible() -> None:
    first = deterministic_shared_row_indices(10_000, 2_000, 42)
    second = deterministic_shared_row_indices(10_000, 2_000, 42)

    assert first.shape == (2_000,)
    assert np.array_equal(first, second)
    assert np.all(np.diff(first) > 0)
    assert first.min() >= 0
    assert first.max() < 10_000


def test_shared_comparison_plan_is_bounded_and_covers_all_algorithms() -> None:
    eps = {
        metric: {
            str(min_samples): {"0.9": 0.1, "0.95": 0.2}
            for min_samples in (5, 10)
        }
        for metric in ("euclidean", "cosine")
    }

    groups = build_shared_subset_plan(eps)
    configs = [spec for group in groups for spec in group]

    assert len(configs) == 34
    assert {type(spec.config).__name__ for spec in configs} == {
        "KMeansConfig",
        "MiniBatchKMeansConfig",
        "DBSCANConfig",
        "AgglomerativeConfig",
        "HDBSCANConfig",
    }
    assert sum(spec.repetition_mode == "exact_repeat" for spec in configs) == 3
    assert all(
        spec.config.n_clusters in {2, 5, 8}
        for spec in configs
        if isinstance(spec.config, KMeansConfig)
    )


def test_shape_resource_preflight_estimates_without_allocating_sample() -> None:
    resource = estimate_experiment_resources_for_shape(
        sample_count=5_000,
        feature_count=100,
        dtype="float32",
        config=DBSCANConfig(),
        evaluation_sample_size=2_000,
    )

    assert resource["input_matrix_bytes"] == 2_000_000
    assert resource["estimated_pairwise_bytes"] == 200_000_000
    assert resource["peak_process_memory_measured"] is False
    permitted, reason = resource_gate(
        {
            "preflight_error": None,
            "available_physical_memory_bytes": 2_000_000_000,
            "estimated_working_bytes": 100,
            "required_free_memory_reserve_bytes": 100,
            "available_output_disk_bytes": 2_000_000_000,
            "estimated_output_bytes": 100,
            "required_free_disk_reserve_bytes": 100,
            "estimated_pairwise_bytes": 200_000_000,
        }
    )
    assert permitted
    assert reason == "resource preflight passed"


def test_shape_resource_preflight_rejects_invalid_sample_sizes() -> None:
    with pytest.raises(ValueError, match="valid sample"):
        estimate_experiment_resources_for_shape(
            sample_count=1,
            feature_count=100,
            dtype="float32",
            config=KMeansConfig(),
            evaluation_sample_size=1,
        )


def test_experiment_artifact_checks_integrity_and_source_row_alignment(
    tmp_path: Path,
) -> None:
    outcome = _synthetic_outcome(tmp_path)
    artifact_dir = tmp_path / "persisted_experiment"

    persisted = persist_experiment_outcome(outcome, artifact_dir)

    assert persisted["status"] == "completed"
    assert persisted["fit_sample_count"] == 6
    assert verify_experiment_artifact_directory(artifact_dir) == persisted
    assert np.array_equal(
        np.load(artifact_dir / "fit_source_row_indices.npy", allow_pickle=False),
        np.arange(6),
    )
    assert persisted["anomaly_labels_used"] is False
    assert persisted["source_line_numbers_used_as_model_features"] is False

    with (artifact_dir / "evaluation_sample_indices.npy").open("ab") as output:
        output.write(b"tampered")
    with pytest.raises(ValueError, match="checksum mismatch"):
        verify_experiment_artifact_directory(artifact_dir)
