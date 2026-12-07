"""Reproducible, resource-gated experiments on persisted reduced representations."""

from __future__ import annotations

import ctypes
import hashlib
import json
import os
import shutil
import tempfile
import time
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
from sklearn.neighbors import NearestNeighbors  # type: ignore[import-untyped]
from threadpoolctl import threadpool_limits  # type: ignore[import-untyped]

from log_cluster.clustering.artifacts import (
    CLUSTERING_ARTIFACT_ROOT,
    persist_clustering_result,
    verify_clustering_artifact_directory,
)
from log_cluster.clustering.engine import (
    BOUNDED_CLUSTERING_PAIRWISE_BYTES,
    AgglomerativeConfig,
    ClusteringConfig,
    ClusteringModel,
    DBSCANConfig,
    HDBSCANConfig,
    KMeansConfig,
    MiniBatchKMeansConfig,
    fit_clustering,
)
from log_cluster.clustering.evaluation import (
    ClusteringEvaluation,
    compare_clustering_stability,
    evaluate_clustering,
)
from log_cluster.config.paths import PROJECT_ROOT
from log_cluster.reduction.dimensionality_reduction import (
    verify_svd_artifact_directory,
)
from log_cluster.reduction.pca import (
    DEFAULT_PCA_REPRESENTATION_ROOT,
    verify_pca_artifact_directory,
)

SHARED_SAMPLE_SIZE = 2_000
SHARED_SAMPLE_SEED = 42
EVALUATION_SAMPLE_SEED = 42
FULL_SCALE_EVALUATION_SAMPLE_SIZE = 1_000
REPRODUCIBILITY_SEEDS = (42, 43)
KMEANS_CLUSTER_COUNTS = (2, 5, 8)
DBSCAN_MIN_SAMPLES = (5, 10)
DBSCAN_DISTANCE_QUANTILES = (0.90, 0.95)
HDBSCAN_MIN_CLUSTER_SIZES = (5, 20)
EXPERIMENT_REPRESENTATIONS = {
    "tfidf_reference": ("tfidf_reference", "100_components"),
    "tfidf_plus_categorical": ("tfidf_plus_categorical", "100_components"),
    "tfidf_plus_numeric": ("tfidf_plus_numeric", "100_components"),
    "tfidf_plus_combined": ("tfidf_plus_combined", "100_components"),
}
_DENSE_WORKING_MEMORY_RESERVE = 128 * 1024 * 1024
_MINIMUM_FREE_MEMORY_RESERVE = 256 * 1024 * 1024
_MINIMUM_FREE_DISK_RESERVE = 100 * 1024 * 1024
_REPRESENTATION_ROOT = (
    PROJECT_ROOT
    / "storage"
    / "artifacts"
    / "svd_hdfs_v1"
    / "representation_comparison"
)
_PCA_REPRESENTATION_NAMES = (
    "tfidf_reference",
    "tfidf_plus_categorical",
    "tfidf_plus_numeric",
    "tfidf_plus_combined",
)


class NoApprovedPCARepresentationsError(FileNotFoundError):
    """Raised only when no production PCA artifacts match the requested size."""


@dataclass(frozen=True, slots=True)
class RepresentationArtifact:
    """Verified 100-component score array and source artifact identity."""

    name: str
    artifact_dir: Path
    scores: np.ndarray
    source_line_numbers: np.ndarray
    artifact_manifest_sha256: str
    source_artifact_matrix_sha256: str
    source_mapping_sha256: str
    component_count: int
    original_feature_count: int = 0
    explained_variance_ratio: float = 0.0
    cumulative_explained_variance_ratio: float = 0.0
    processing_duration_seconds: float = 0.0
    method: str = "TruncatedSVD"
    source_representation_id: str = ""


@dataclass(frozen=True, slots=True)
class ExperimentSpec:
    """One algorithm configuration and its optional repeat/stability group."""

    experiment_key: str
    config: ClusteringConfig
    parameter_basis: str
    comparison_group: str | None = None
    repetition_mode: str | None = None


@dataclass(slots=True)
class ExperimentOutcome:
    """Fit, evaluation, source mapping, and preflight for a single execution."""

    experiment_id: str
    spec: ExperimentSpec
    population: str
    representation: RepresentationArtifact
    row_indices: np.ndarray
    source_lines: np.ndarray
    input_matrix: np.ndarray
    resource_preflight: dict[str, Any]
    model: ClusteringModel | None
    evaluation: ClusteringEvaluation | None
    status: str
    duration_seconds: float
    failure: dict[str, str] | None = None
    repeatability: dict[str, Any] | None = None


class _MemoryStatusEx(ctypes.Structure):
    _fields_ = [
        ("dwLength", ctypes.c_ulong),
        ("dwMemoryLoad", ctypes.c_ulong),
        ("ullTotalPhys", ctypes.c_ulonglong),
        ("ullAvailPhys", ctypes.c_ulonglong),
        ("ullTotalPageFile", ctypes.c_ulonglong),
        ("ullAvailPageFile", ctypes.c_ulonglong),
        ("ullTotalVirtual", ctypes.c_ulonglong),
        ("ullAvailVirtual", ctypes.c_ulonglong),
        ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
    ]


def deterministic_shared_row_indices(
    total_rows: int = 300_000,
    sample_size: int = SHARED_SAMPLE_SIZE,
    random_state: int = SHARED_SAMPLE_SEED,
) -> np.ndarray:
    """Return one sorted, reproducible subset of original representation rows."""
    if (
        not isinstance(total_rows, int)
        or isinstance(total_rows, bool)
        or total_rows < 2
        or not isinstance(sample_size, int)
        or isinstance(sample_size, bool)
        or not 2 <= sample_size <= total_rows
    ):
        raise ValueError("Sample size must be between two and the available row count.")
    if (
        not isinstance(random_state, int)
        or isinstance(random_state, bool)
        or not 0 <= random_state <= 2**32 - 1
    ):
        raise ValueError("random_state must be between 0 and 2**32 - 1.")
    return np.sort(
        np.random.default_rng(random_state).choice(
            total_rows,
            size=sample_size,
            replace=False,
        )
    ).astype(np.int64)


def load_selected_representations() -> dict[str, RepresentationArtifact]:
    """Load the verified four-source legacy SVD catalog."""
    representations: dict[str, RepresentationArtifact] = {}
    shared_source_lines: np.ndarray | None = None
    for name, relative_parts in EXPERIMENT_REPRESENTATIONS.items():
        artifact_dir = _REPRESENTATION_ROOT.joinpath(*relative_parts)
        metadata = verify_svd_artifact_directory(artifact_dir)
        output = metadata.get("output")
        input_metadata = metadata.get("input")
        input_reference = metadata.get("input_reference")
        explained_variance_ratios = metadata.get("explained_variance_ratio")
        cumulative_variance_ratios = metadata.get(
            "cumulative_explained_variance_ratio"
        )
        if (
            not isinstance(output, dict)
            or not isinstance(input_metadata, dict)
            or not isinstance(input_reference, dict)
            or not isinstance(explained_variance_ratios, list)
            or not isinstance(cumulative_variance_ratios, list)
        ):
            raise ValueError(f"{name} SVD artifact lacks output/input identity.")
        if (
            output.get("columns") != 100
            or output.get("rows") != 300_000
            or metadata.get("configuration", {}).get("n_components") != 100
            or input_reference.get("representation") != name
            or len(explained_variance_ratios) != 100
            or len(cumulative_variance_ratios) != 100
        ):
            raise ValueError(f"{name} is not the selected 300,000 x 100 representation.")
        fit_seconds = metadata.get("fit_seconds")
        transform_seconds = metadata.get("transform_seconds")
        if (
            not isinstance(input_metadata.get("columns"), int)
            or not isinstance(fit_seconds, (int, float))
            or not isinstance(transform_seconds, (int, float))
            or not np.isfinite(explained_variance_ratios).all()
            or not np.isfinite(cumulative_variance_ratios).all()
            or not np.isfinite((fit_seconds, transform_seconds)).all()
        ):
            raise ValueError(f"{name} SVD metadata contains invalid dimensions or metrics.")
        scores = np.load(
            artifact_dir / "transformed_matrix.npy",
            mmap_mode="r",
            allow_pickle=False,
        )
        source_lines = np.load(
            artifact_dir / "source_line_numbers.npy",
            mmap_mode="r",
            allow_pickle=False,
        )
        if shared_source_lines is None:
            shared_source_lines = source_lines
        elif not np.array_equal(shared_source_lines, source_lines):
            raise ValueError("Selected SVD representations do not share source-row order.")
        representations[name] = RepresentationArtifact(
            name=name,
            artifact_dir=artifact_dir,
            scores=scores,
            source_line_numbers=source_lines,
            artifact_manifest_sha256=_sha256_file(
                artifact_dir / "artifact_manifest.json"
            ),
            source_artifact_matrix_sha256=str(output["sha256"]),
            source_mapping_sha256=str(
                metadata["source_line_numbers"]["array_sha256"]
            ),
            component_count=100,
            original_feature_count=int(input_metadata["columns"]),
            explained_variance_ratio=float(sum(explained_variance_ratios)),
            cumulative_explained_variance_ratio=float(
                cumulative_variance_ratios[-1]
            ),
            processing_duration_seconds=float(fit_seconds + transform_seconds),
            method="TruncatedSVD",
            source_representation_id=name,
        )
    return representations


def load_selected_pca_representations(
    component_count: int | None = 100,
) -> dict[str, RepresentationArtifact]:
    """Verify and memory-map PCA artifacts; ``None`` discovers all fitted sizes."""
    if component_count is not None and (
        not isinstance(component_count, int)
        or isinstance(component_count, bool)
        or component_count < 1
    ):
        raise ValueError("component_count must be a positive integer or None.")

    representations: dict[str, RepresentationArtifact] = {}
    shared_source_lines: np.ndarray | None = None
    for source_name in _PCA_REPRESENTATION_NAMES:
        source_root = DEFAULT_PCA_REPRESENTATION_ROOT / source_name
        if not source_root.is_dir():
            continue
        for artifact_dir in sorted(source_root.iterdir()):
            if not artifact_dir.is_dir() or not artifact_dir.name.endswith(
                "_components"
            ):
                continue
            component_text = artifact_dir.name.removesuffix("_components")
            if not component_text.isdecimal():
                continue
            artifact_components = int(component_text)
            if component_count is not None and artifact_components != component_count:
                continue
            metadata = verify_pca_artifact_directory(artifact_dir)
            output = metadata.get("output")
            input_metadata = metadata.get("input")
            input_reference = metadata.get("input_reference")
            configuration = metadata.get("configuration")
            if (
                not isinstance(output, dict)
                or not isinstance(input_metadata, dict)
                or not isinstance(input_reference, dict)
                or not isinstance(configuration, dict)
            ):
                raise ValueError(f"{source_name} PCA artifact lacks input/output identity.")
            if (
                output.get("columns") != artifact_components
                or configuration.get("n_components") != artifact_components
                or input_reference.get("representation") != source_name
            ):
                raise ValueError(
                    f"{source_name} is not a validated {artifact_components}-component PCA."
                )
            representation_id = f"{source_name}_pca_{artifact_components}"
            scores = np.load(
                artifact_dir / "pca_transformed_matrix.npy",
                mmap_mode="r",
                allow_pickle=False,
            )
            source_lines = np.load(
                artifact_dir / "source_line_numbers.npy",
                mmap_mode="r",
                allow_pickle=False,
            )
            if shared_source_lines is None:
                shared_source_lines = source_lines
            elif not np.array_equal(shared_source_lines, source_lines):
                raise ValueError("Selected PCA representations do not share source-row order.")
            variance_ratios = metadata["explained_variance_ratio"]
            cumulative_ratios = metadata["cumulative_explained_variance_ratio"]
            representations[representation_id] = RepresentationArtifact(
                name=representation_id,
                artifact_dir=artifact_dir,
                scores=scores,
                source_line_numbers=source_lines,
                artifact_manifest_sha256=_sha256_file(
                    artifact_dir / "artifact_manifest.json"
                ),
                source_artifact_matrix_sha256=str(output["sha256"]),
                source_mapping_sha256=str(
                    metadata["source_line_numbers"]["array_sha256"]
                ),
                component_count=artifact_components,
                original_feature_count=int(input_metadata["columns"]),
                explained_variance_ratio=float(sum(variance_ratios)),
                cumulative_explained_variance_ratio=float(cumulative_ratios[-1]),
                processing_duration_seconds=float(
                    metadata["processing_duration_seconds"]
                ),
                method="PCA",
                source_representation_id=source_name,
            )
    if not representations:
        requested = "any" if component_count is None else str(component_count)
        raise NoApprovedPCARepresentationsError(
            f"No approved PCA representations are available for {requested} components."
        )
    return representations


def calibrate_dbscan_eps(
    reference_matrix: np.ndarray,
) -> dict[str, dict[str, dict[str, float]]]:
    """Derive bounded DBSCAN eps values from label-free reference k-distances."""
    if (
        not isinstance(reference_matrix, np.ndarray)
        or reference_matrix.ndim != 2
        or reference_matrix.shape[0] != SHARED_SAMPLE_SIZE
        or reference_matrix.shape[1] < 1
        or not np.isfinite(reference_matrix).all()
    ):
        raise ValueError("DBSCAN calibration requires the finite shared reference subset.")
    calibration: dict[str, dict[str, dict[str, float]]] = {}
    with threadpool_limits(limits=1):
        for metric in ("euclidean", "cosine"):
            neighbor_count = max(DBSCAN_MIN_SAMPLES) + 1
            distances, _ = NearestNeighbors(
                n_neighbors=neighbor_count,
                metric=metric,
                algorithm="brute",
                n_jobs=1,
            ).fit(reference_matrix).kneighbors(reference_matrix)
            metric_values: dict[str, dict[str, float]] = {}
            for min_samples in DBSCAN_MIN_SAMPLES:
                # The query point is counted as a neighbor, matching DBSCAN's
                # min_samples convention.
                kth_distances = distances[:, min_samples - 1]
                metric_values[str(min_samples)] = {}
                for quantile in DBSCAN_DISTANCE_QUANTILES:
                    eps = float(np.quantile(kth_distances, quantile))
                    if not np.isfinite(eps) or eps <= 0:
                        raise ValueError(
                            f"Reference k-distance quantile {quantile} for "
                            f"{metric}/{min_samples} did not yield positive eps."
                        )
                    metric_values[str(min_samples)][str(quantile)] = eps
            calibration[metric] = metric_values
    return calibration


def build_shared_subset_plan(
    dbscan_eps: dict[str, dict[str, dict[str, float]]],
) -> list[list[ExperimentSpec]]:
    """Create the intentionally small, predeclared five-algorithm config plan."""
    groups: list[list[ExperimentSpec]] = []
    for algorithm, config_type in (
        ("kmeans", KMeansConfig),
        ("minibatch_kmeans", MiniBatchKMeansConfig),
    ):
        for n_clusters in KMEANS_CLUSTER_COUNTS:
            comparison_group = f"{algorithm}_k{n_clusters}"
            groups.append(
                [
                    ExperimentSpec(
                        experiment_key=f"{algorithm}_k{n_clusters}_seed{seed}",
                        config=config_type(n_clusters=n_clusters, random_state=seed),
                        parameter_basis=(
                            "k=8 is the engine default; k=2 is a coarse baseline and "
                            "k=5 an intermediate granularity. Other settings retain "
                            "the Phase 7.1 defaults."
                        ),
                        comparison_group=comparison_group,
                    )
                    for seed in REPRODUCIBILITY_SEEDS
                ]
            )

    for metric, per_min_samples in dbscan_eps.items():
        for min_samples_text, quantile_values in per_min_samples.items():
            min_samples_value = int(min_samples_text)
            for quantile, eps in quantile_values.items():
                groups.append(
                    [
                        ExperimentSpec(
                            experiment_key=(
                                f"dbscan_m{min_samples_value}_{metric}_q"
                                f"{quantile.replace('.', '')}"
                            ),
                            config=DBSCANConfig(
                                eps=eps,
                                min_samples=min_samples_value,
                                metric=metric,
                            ),
                            parameter_basis=(
                                f"eps is the {float(quantile):.0%} quantile of "
                                f"min_samples={min_samples_value} reference k-distances "
                                "on the shared TF-IDF subset; no labels were used."
                            ),
                            repetition_mode=(
                                "exact_repeat"
                                if metric == "euclidean"
                                and min_samples_value == 5
                                and float(quantile) == 0.90
                                else None
                            ),
                        )
                    ]
                )

    for linkage, metric in (("ward", "euclidean"), ("average", "cosine")):
        for n_clusters in KMEANS_CLUSTER_COUNTS:
            spec = ExperimentSpec(
                experiment_key=f"agglomerative_k{n_clusters}_{linkage}_{metric}",
                config=AgglomerativeConfig(
                    n_clusters=n_clusters,
                    linkage=linkage,
                    metric=metric,
                ),
                parameter_basis=(
                    "The Ward/euclidean engine default and average/cosine alternative "
                    "are compared at k=2, 5, and 8; all other combinations are omitted."
                ),
                repetition_mode=(
                    "exact_repeat"
                    if n_clusters == 2 and linkage == "ward"
                    else None
                ),
            )
            groups.append([spec])

    for metric in ("euclidean", "cosine"):
        for min_cluster_size in HDBSCAN_MIN_CLUSTER_SIZES:
            for min_samples in DBSCAN_MIN_SAMPLES:
                spec = ExperimentSpec(
                    experiment_key=(
                        f"hdbscan_c{min_cluster_size}_m{min_samples}_{metric}"
                    ),
                    config=HDBSCANConfig(
                        min_cluster_size=min_cluster_size,
                        min_samples=min_samples,
                        metric=metric,
                    ),
                    parameter_basis=(
                        "min_cluster_size=5 retains the engine default; 20 tests a "
                        "larger minimum, while min_samples=5/10 and euclidean/cosine "
                        "are a bounded density sensitivity grid."
                    ),
                    repetition_mode=(
                        "exact_repeat"
                        if metric == "euclidean"
                        and min_cluster_size == 5
                        and min_samples == 5
                        else None
                    ),
                )
                groups.append([spec])
    return groups


def run_controlled_experiments(
    *,
    run_root: Path | None = None,
    run_full_scale_reference: bool = True,
) -> Path:
    """Run and persist the approved shared-subset study and optional K-Means scale check."""
    representations = load_selected_pca_representations()
    reference = representations["tfidf_reference_pca_100"]
    shared_indices = deterministic_shared_row_indices(reference.scores.shape[0])
    shared_reference = np.asarray(reference.scores[shared_indices])
    eps_calibration = calibrate_dbscan_eps(shared_reference)
    if run_root is None:
        stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
        run_root = CLUSTERING_ARTIFACT_ROOT / f"phase72_controlled_{stamp}"
    run_root = run_root.resolve()
    run_root.mkdir(parents=True, exist_ok=False)

    selection_metadata = _persist_shared_selection(
        run_root / "shared_subset_selection",
        shared_indices,
        np.asarray(reference.source_line_numbers[shared_indices]),
        reference,
    )
    experiment_records: list[dict[str, Any]] = []
    shared_groups = build_shared_subset_plan(eps_calibration)
    for representation in representations.values():
        matrix = np.asarray(representation.scores[shared_indices])
        source_lines = np.asarray(representation.source_line_numbers[shared_indices])
        if not np.array_equal(
            source_lines,
            np.asarray(reference.source_line_numbers[shared_indices]),
        ):
            raise RuntimeError("Shared subset source-row alignment changed.")
        for group in shared_groups:
            repeated_group = (
                len(group) == 1
                and group[0].repetition_mode == "exact_repeat"
                and representation.source_representation_id == "tfidf_reference"
            )
            repeat_specs = [*group, group[0]] if repeated_group else group
            experiment_records.extend(
                _run_and_persist_group(
                    run_root,
                    representation,
                    matrix,
                    source_lines,
                    shared_indices,
                    "shared_subset_2000",
                    repeat_specs,
                )
            )

    if run_full_scale_reference:
        full_indices = np.arange(reference.scores.shape[0], dtype=np.int64)
        full_matrix = reference.scores
        full_source_lines = reference.source_line_numbers
        for algorithm, config_type in (
            ("kmeans", KMeansConfig),
            ("minibatch_kmeans", MiniBatchKMeansConfig),
        ):
            group = [
                ExperimentSpec(
                    experiment_key=f"{algorithm}_full_k8_seed{seed}",
                    config=config_type(n_clusters=8, random_state=seed),
                    parameter_basis=(
                        "Single larger-scale reference-only run at the engine default "
                        "k=8; the same defaults and paired seeds as the subset study."
                    ),
                    comparison_group=f"{algorithm}_full_k8",
                )
                for seed in REPRODUCIBILITY_SEEDS
            ]
            experiment_records.extend(
                _run_and_persist_group(
                    run_root,
                    reference,
                    full_matrix,
                    full_source_lines,
                    full_indices,
                    "full_reference_300000",
                    group,
                )
            )

    _write_json(
        run_root / "run_manifest.json",
        {
            "artifact_format_version": 1,
            "run_id": run_root.name,
            "created_at_utc": datetime.now(UTC).isoformat(),
            "shared_subset": selection_metadata,
            "dbscan_eps_calibration": eps_calibration,
            "representation_names": list(representations),
            "reduction_method": "PCA",
            "component_count": reference.component_count,
            "shared_subset_group_count": len(shared_groups),
            "shared_subset_experiment_count": sum(
                len(group)
                for group in shared_groups
                for _ in representations
            )
            + sum(
                1
                for group in shared_groups
                if len(group) == 1 and group[0].repetition_mode == "exact_repeat"
            ),
            "full_scale_experiment_count": (
                4 if run_full_scale_reference else 0
            ),
            "experiment_artifacts": experiment_records,
            "failed_experiment_count": sum(
                record["status"] == "failed" for record in experiment_records
            ),
            "skipped_resource_count": sum(
                record["status"] == "skipped_resource"
                for record in experiment_records
            ),
            "anomaly_labels_used": False,
            "source_line_numbers_used_as_features": False,
            "peak_process_memory_measured": False,
        },
    )
    return run_root


def verify_experiment_artifact_directory(artifact_dir: Path) -> dict[str, Any]:
    """Verify experiment envelope hashes and delegated clustering artifacts."""
    artifact_dir = artifact_dir.resolve()
    manifest = _read_json_object(artifact_dir / "artifact_manifest.json")
    experiment = _read_json_object(artifact_dir / "experiment.json")
    files = manifest.get("files")
    if not isinstance(files, dict) or "experiment.json" not in files:
        raise ValueError("Experiment manifest is missing experiment metadata.")
    for relative_name, expected_hash in files.items():
        relative_path = Path(relative_name)
        if relative_path.is_absolute() or ".." in relative_path.parts:
            raise ValueError("Experiment manifest contains an invalid relative path.")
        if (
            not isinstance(expected_hash, str)
            or _sha256_file(artifact_dir / relative_path) != expected_hash
        ):
            raise ValueError(
                f"Experiment artifact checksum mismatch: {relative_name}."
            )
    if experiment.get("anomaly_labels_used") is not False:
        raise ValueError("Experiment metadata does not exclude anomaly labels.")
    if experiment.get("status") not in {"completed", "failed", "skipped_resource"}:
        raise ValueError("Experiment status is invalid.")
    if experiment.get("status") == "completed":
        required = {
            "fit_source_row_indices.npy",
            "evaluation_sample_indices.npy",
            "clustering/artifact_manifest.json",
        }
        if not required.issubset(files):
            raise ValueError("Completed experiment is missing required artifacts.")
        clustering_metadata = verify_clustering_artifact_directory(
            artifact_dir / "clustering"
        )
        row_indices = np.load(
            artifact_dir / "fit_source_row_indices.npy",
            allow_pickle=False,
        )
        evaluation_indices = np.load(
            artifact_dir / "evaluation_sample_indices.npy",
            allow_pickle=False,
        )
        labels = np.load(
            artifact_dir / "clustering" / "cluster_labels.npy",
            mmap_mode="r",
            allow_pickle=False,
        )
        source_lines = np.load(
            artifact_dir / "clustering" / "source_line_numbers.npy",
            mmap_mode="r",
            allow_pickle=False,
        )
        expected_rows = experiment.get("fit_sample_count")
        total_rows = experiment.get("representation", {}).get("row_count")
        if (
            not isinstance(expected_rows, int)
            or isinstance(expected_rows, bool)
            or not isinstance(total_rows, int)
            or isinstance(total_rows, bool)
            or total_rows < expected_rows
            or row_indices.shape != (expected_rows,)
            or source_lines.size != expected_rows
            or labels.size != expected_rows
            or row_indices.dtype.kind not in {"i", "u"}
            or evaluation_indices.ndim != 1
            or evaluation_indices.dtype.kind not in {"i", "u"}
            or np.any(row_indices < 0)
            or np.any(row_indices >= int(total_rows))
            or np.any(evaluation_indices < 0)
            or np.any(evaluation_indices >= expected_rows)
            or np.unique(row_indices).size != row_indices.size
            or np.unique(evaluation_indices).size != evaluation_indices.size
        ):
            raise ValueError("Experiment row mappings are invalid or misaligned.")
        representation = experiment.get("representation")
        evaluation = experiment.get("evaluation")
        if not isinstance(representation, dict) or not isinstance(evaluation, dict):
            raise ValueError("Experiment metadata is missing representation/evaluation.")
        source_map_path = Path(str(representation.get("artifact_path", "")))
        source_map = np.load(
            source_map_path / "source_line_numbers.npy",
            mmap_mode="r",
            allow_pickle=False,
        )
        if (
            source_map.shape != (total_rows,)
            or not np.array_equal(source_lines, source_map[row_indices])
            or _array_sha256(row_indices)
            != experiment.get("fit_source_row_indices_sha256")
            or _array_sha256(evaluation_indices)
            != evaluation.get("evaluation_sample_positions_sha256")
            or evaluation.get("evaluation_sample_count")
            != evaluation_indices.size
        ):
            raise ValueError("Experiment mappings or metric sample identity do not match.")
        if (
            clustering_metadata.get("source_row_mapping", {}).get("array_sha256")
            != experiment.get("fit_source_line_numbers_sha256")
        ):
            raise ValueError("Experiment source-row mapping checksum does not match.")
    return experiment


def verify_shared_selection_artifact_directory(artifact_dir: Path) -> dict[str, Any]:
    """Verify the immutable shared subset positions and their source-line mapping."""
    artifact_dir = artifact_dir.resolve()
    manifest = _read_json_object(artifact_dir / "artifact_manifest.json")
    selection = _read_json_object(artifact_dir / "selection.json")
    files = manifest.get("files")
    expected_files = {
        "selection.json",
        "source_row_indices.npy",
        "source_line_numbers.npy",
    }
    if not isinstance(files, dict) or set(files) != expected_files:
        raise ValueError("Shared subset manifest has missing or unexpected entries.")
    for filename, expected_hash in files.items():
        if not isinstance(expected_hash, str) or _sha256_file(
            artifact_dir / filename
        ) != expected_hash:
            raise ValueError(f"Shared subset artifact checksum mismatch: {filename}.")
    row_indices = np.load(
        artifact_dir / "source_row_indices.npy",
        allow_pickle=False,
    )
    source_lines = np.load(
        artifact_dir / "source_line_numbers.npy",
        allow_pickle=False,
    )
    sample_count = selection.get("sample_count")
    total_rows = selection.get("total_source_rows")
    if (
        not isinstance(sample_count, int)
        or isinstance(sample_count, bool)
        or not isinstance(total_rows, int)
        or isinstance(total_rows, bool)
        or total_rows < sample_count
    ):
        raise ValueError("Shared subset metadata has invalid row counts.")
    if (
        row_indices.ndim != 1
        or source_lines.ndim != 1
        or row_indices.size != sample_count
        or source_lines.size != row_indices.size
        or row_indices.dtype.kind not in {"i", "u"}
        or source_lines.dtype.kind not in {"i", "u"}
        or np.any(row_indices < 0)
        or np.any(row_indices >= total_rows)
        or np.any(source_lines < 1)
        or np.unique(row_indices).size != row_indices.size
        or np.unique(source_lines).size != source_lines.size
        or not np.array_equal(row_indices, np.sort(row_indices))
        or selection.get("source_row_indices_sha256") != _array_sha256(row_indices)
        or selection.get("source_line_numbers_sha256") != _array_sha256(source_lines)
        or selection.get("anomaly_labels_used") is not False
    ):
        raise ValueError("Shared subset positions or source mapping failed validation.")
    return selection


def _run_and_persist_group(
    run_root: Path,
    representation: RepresentationArtifact,
    matrix: np.ndarray,
    source_lines: np.ndarray,
    row_indices: np.ndarray,
    population: str,
    specs: list[ExperimentSpec],
) -> list[dict[str, Any]]:
    outcomes: list[ExperimentOutcome] = []
    for repetition_index, spec in enumerate(specs, start=1):
        repetition_suffix = (
            f"_repeat{repetition_index}"
            if len(specs) > 1 and spec.repetition_mode == "exact_repeat"
            else ""
        )
        experiment_id = f"{spec.experiment_key}{repetition_suffix}"
        outcome = _execute_experiment(
            experiment_id,
            spec,
            representation,
            matrix,
            source_lines,
            row_indices,
            population,
        )
        outcomes.append(outcome)

    successful = [outcome for outcome in outcomes if outcome.model is not None]
    if len(outcomes) == 2 and len(successful) == 2:
        first, second = successful
        assert first.model is not None and second.model is not None
        ari = compare_clustering_stability(first.model.labels, second.model.labels)
        if first.spec.repetition_mode == "exact_repeat":
            identical = bool(np.array_equal(first.model.labels, second.model.labels))
            repeatability = {
                "comparison": "same configuration repeated",
                "measured": True,
                "labels_identical": identical,
                "adjusted_rand_index": ari,
                "repeat_count": 2,
            }
        else:
            identical = None
            repeatability = {
                "comparison": "different configured random seeds",
                "measured": True,
                "labels_identical": identical,
                "adjusted_rand_index": ari,
                "seed_values": [
                    first.model.metadata["random_seed"],
                    second.model.metadata["random_seed"],
                ],
                "repeat_count": 2,
                "interpretation": (
                    "Adjusted Rand agreement across these seeds is a measured "
                    "stability observation for this sample/configuration only."
                ),
            }
        for outcome in successful:
            outcome.repeatability = repeatability
    else:
        for outcome in outcomes:
            outcome.repeatability = {
                "measured": False,
                "reason": (
                    "A complete pair of successful runs was unavailable."
                    if len(outcomes) > 1
                    else "This configuration was run once; stability is not inferred."
                ),
            }

    experiment_records: list[dict[str, Any]] = []
    for outcome in outcomes:
        artifact_dir = (
            run_root
            / population
            / representation.name
            / outcome.experiment_id
        )
        persist_experiment_outcome(outcome, artifact_dir)
        experiment_records.append(
            {
                "experiment_id": outcome.experiment_id,
                "status": outcome.status,
                "relative_path": str(artifact_dir.relative_to(run_root)),
                "algorithm": outcome.model.algorithm
                if outcome.model is not None
                else _algorithm_name(outcome.spec.config),
                "artifact_manifest_sha256": _sha256_file(
                    artifact_dir / "artifact_manifest.json"
                ),
                "input_matrix_sha256": (
                    outcome.model.metadata["input"]["sha256"]
                    if outcome.model is not None
                    else None
                ),
                "failure": outcome.failure,
            }
        )
    outcomes.clear()
    return experiment_records


def _execute_experiment(
    experiment_id: str,
    spec: ExperimentSpec,
    representation: RepresentationArtifact,
    matrix: np.ndarray,
    source_lines: np.ndarray,
    row_indices: np.ndarray,
    population: str,
) -> ExperimentOutcome:
    if matrix.shape[0] != source_lines.size or matrix.shape[0] != row_indices.size:
        raise ValueError("Experiment matrix, source mapping, and row indices must align.")
    resource = estimate_experiment_resources(
        matrix,
        spec.config,
        evaluation_sample_size=min(
            matrix.shape[0],
            SHARED_SAMPLE_SIZE
            if population == "shared_subset_2000"
            else FULL_SCALE_EVALUATION_SAMPLE_SIZE,
        ),
    )
    allowed, reason = resource_gate(resource)
    started = time.perf_counter()
    if not allowed:
        return ExperimentOutcome(
            experiment_id=experiment_id,
            spec=spec,
            population=population,
            representation=representation,
            row_indices=np.asarray(row_indices, dtype=np.int64),
            source_lines=np.asarray(source_lines),
            input_matrix=matrix,
            resource_preflight=resource,
            model=None,
            evaluation=None,
            status="skipped_resource",
            duration_seconds=0.0,
            failure={"type": "ResourcePreflightError", "message": reason},
        )

    reference = {
        "artifact_path": str(representation.artifact_dir),
        "artifact_manifest_sha256": representation.artifact_manifest_sha256,
        "representation": representation.name,
        "source_artifact_matrix_sha256": (
            representation.source_artifact_matrix_sha256
        ),
        "source_line_numbers_array_sha256": representation.source_mapping_sha256,
    }
    try:
        with threadpool_limits(limits=1):
            model = fit_clustering(
                matrix,
                spec.config,
                source_line_numbers=np.asarray(source_lines),
                input_representation=representation.name,
                input_artifact_reference=reference,
            )
            evaluation = evaluate_clustering(
                matrix,
                model.labels,
                random_state=EVALUATION_SAMPLE_SEED,
                max_samples=(
                    SHARED_SAMPLE_SIZE
                    if population == "shared_subset_2000"
                    else FULL_SCALE_EVALUATION_SAMPLE_SIZE
                ),
            )
        return ExperimentOutcome(
            experiment_id=experiment_id,
            spec=spec,
            population=population,
            representation=representation,
            row_indices=np.asarray(row_indices, dtype=np.int64),
            source_lines=np.asarray(source_lines),
            input_matrix=matrix,
            resource_preflight=resource,
            model=model,
            evaluation=evaluation,
            status="completed",
            duration_seconds=time.perf_counter() - started,
        )
    except (
        ValueError,
        TypeError,
        MemoryError,
        RuntimeError,
        FloatingPointError,
        np.linalg.LinAlgError,
        OSError,
    ) as error:
        return ExperimentOutcome(
            experiment_id=experiment_id,
            spec=spec,
            population=population,
            representation=representation,
            row_indices=np.asarray(row_indices, dtype=np.int64),
            source_lines=np.asarray(source_lines),
            input_matrix=matrix,
            resource_preflight=resource,
            model=None,
            evaluation=None,
            status="failed",
            duration_seconds=time.perf_counter() - started,
            failure={"type": type(error).__name__, "message": str(error)},
        )


def estimate_experiment_resources(
    matrix: np.ndarray,
    config: ClusteringConfig,
    *,
    evaluation_sample_size: int,
) -> dict[str, Any]:
    """Estimate working/output bytes before a fit; this is not a peak bound."""
    return estimate_experiment_resources_for_shape(
        sample_count=matrix.shape[0],
        feature_count=matrix.shape[1],
        dtype=matrix.dtype,
        config=config,
        evaluation_sample_size=evaluation_sample_size,
        input_memory_mapped=isinstance(matrix, np.memmap),
    )


def estimate_experiment_resources_for_shape(
    *,
    sample_count: int,
    feature_count: int,
    dtype: np.dtype[Any] | str,
    config: ClusteringConfig,
    evaluation_sample_size: int,
    input_memory_mapped: bool = False,
) -> dict[str, Any]:
    """Estimate resources from shape and dtype without materializing input rows."""
    if (
        not isinstance(sample_count, int)
        or isinstance(sample_count, bool)
        or sample_count < 2
        or not isinstance(feature_count, int)
        or isinstance(feature_count, bool)
        or feature_count < 1
        or not isinstance(evaluation_sample_size, int)
        or isinstance(evaluation_sample_size, bool)
        or not 2 <= evaluation_sample_size <= sample_count
    ):
        raise ValueError("Resource estimates require valid sample, feature, and metric sizes.")
    try:
        data_type = np.dtype(dtype)
    except TypeError as error:
        raise ValueError("Resource estimate dtype is invalid.") from error
    if not np.issubdtype(data_type, np.number) or np.issubdtype(
        data_type, np.complexfloating
    ):
        raise ValueError("Resource estimates require a real numeric dtype.")

    rows = sample_count
    columns = feature_count
    input_bytes = int(rows * columns * data_type.itemsize)
    pairwise_bytes = (
        rows * rows * np.dtype(np.float64).itemsize
        if isinstance(config, (DBSCANConfig, AgglomerativeConfig, HDBSCANConfig))
        else 0
    )
    evaluation_pairwise_bytes = (
        evaluation_sample_size
        * evaluation_sample_size
        * np.dtype(np.float64).itemsize
    )
    estimated_model_bytes = max(1_048_576, columns * 8 * 64)
    estimated_output_bytes = (
        rows * np.dtype(np.int64).itemsize * 2
        + evaluation_sample_size * np.dtype(np.int64).itemsize
        + estimated_model_bytes
    )
    estimated_working_bytes = (
        3 * input_bytes
        + 2 * pairwise_bytes
        + evaluation_pairwise_bytes
        + estimated_output_bytes
        + _DENSE_WORKING_MEMORY_RESERVE
    )
    try:
        available_memory = _available_physical_memory_bytes()
        disk_path = CLUSTERING_ARTIFACT_ROOT
        while not disk_path.exists() and disk_path != disk_path.parent:
            disk_path = disk_path.parent
        disk = shutil.disk_usage(disk_path)
        available_disk = int(disk.free)
    except (AttributeError, OSError, RuntimeError) as error:
        available_memory = None
        available_disk = None
        preflight_error: str | None = f"{type(error).__name__}: {error}"
    else:
        preflight_error = None
    return {
        "input_matrix_bytes": input_bytes,
        "input_memory_mapped": input_memory_mapped,
        "estimated_pairwise_bytes": int(pairwise_bytes),
        "estimated_metric_pairwise_bytes": int(evaluation_pairwise_bytes),
        "estimated_model_bytes": int(estimated_model_bytes),
        "estimated_output_bytes": int(estimated_output_bytes),
        "estimated_working_bytes": int(estimated_working_bytes),
        "required_free_memory_reserve_bytes": int(_MINIMUM_FREE_MEMORY_RESERVE),
        "available_physical_memory_bytes": available_memory,
        "available_output_disk_bytes": available_disk,
        "required_free_disk_reserve_bytes": int(_MINIMUM_FREE_DISK_RESERVE),
        "peak_process_memory_measured": False,
        "preflight_error": preflight_error,
    }


def persist_experiment_outcome(
    outcome: ExperimentOutcome,
    artifact_dir: Path,
) -> dict[str, Any]:
    """Persist one result or explicit failure with an independent manifest."""
    artifact_dir = artifact_dir.resolve()
    if artifact_dir.exists():
        raise FileExistsError(f"Experiment artifact already exists: {artifact_dir}")
    artifact_dir.parent.mkdir(parents=True, exist_ok=True)
    stage_dir = Path(
        tempfile.mkdtemp(prefix=f".{artifact_dir.name}-", dir=artifact_dir.parent)
    )
    try:
        files: dict[str, str] = {}
        evaluation_record: dict[str, Any] | None = None
        if outcome.status == "completed":
            if outcome.model is None or outcome.evaluation is None:
                raise ValueError("Completed experiment outcome lacks model/evaluation.")
            cluster_dir = stage_dir / "clustering"
            persist_clustering_result(outcome.model, cluster_dir)
            fit_indices_path = stage_dir / "fit_source_row_indices.npy"
            evaluation_indices_path = stage_dir / "evaluation_sample_indices.npy"
            np.save(fit_indices_path, outcome.row_indices, allow_pickle=False)
            np.save(
                evaluation_indices_path,
                outcome.evaluation.evaluation_sample_indices,
                allow_pickle=False,
            )
            files["fit_source_row_indices.npy"] = _sha256_file(fit_indices_path)
            files["evaluation_sample_indices.npy"] = _sha256_file(
                evaluation_indices_path
            )
            files["clustering/artifact_manifest.json"] = _sha256_file(
                cluster_dir / "artifact_manifest.json"
            )
            evaluation_record = {
                **outcome.evaluation.to_dict(),
                "evaluation_sample_indices_file": evaluation_indices_path.name,
                "evaluation_sample_indices_sha256": _sha256_file(
                    evaluation_indices_path
                ),
                "evaluation_sample_positions_sha256": _array_sha256(
                    outcome.evaluation.evaluation_sample_indices
                ),
                "metric_noise_policy": (
                    "Rows labeled -1 are excluded from silhouette, "
                    "Davies-Bouldin, Calinski-Harabasz, and cluster-size statistics."
                ),
            }

        experiment = {
            "artifact_format_version": 1,
            "experiment_id": outcome.experiment_id,
            "status": outcome.status,
            "population": outcome.population,
            "algorithm": outcome.model.algorithm
            if outcome.model is not None
            else _algorithm_name(outcome.spec.config),
            "configuration": asdict(outcome.spec.config),
            "random_seed": asdict(outcome.spec.config).get("random_state"),
            "parameter_basis": outcome.spec.parameter_basis,
            "representation": {
                "name": outcome.representation.name,
                "method": outcome.representation.method,
                "source_representation_id": (
                    outcome.representation.source_representation_id
                ),
                "component_count": outcome.representation.component_count,
                "original_feature_count": (
                    outcome.representation.original_feature_count
                ),
                "explained_variance_ratio": (
                    outcome.representation.explained_variance_ratio
                ),
                "cumulative_explained_variance_ratio": (
                    outcome.representation.cumulative_explained_variance_ratio
                ),
                "processing_duration_seconds": (
                    outcome.representation.processing_duration_seconds
                ),
                "artifact_path": str(outcome.representation.artifact_dir),
                "artifact_manifest_sha256": (
                    outcome.representation.artifact_manifest_sha256
                ),
                "source_artifact_matrix_sha256": (
                    outcome.representation.source_artifact_matrix_sha256
                ),
                "source_mapping_sha256": (
                    outcome.representation.source_mapping_sha256
                ),
                "row_count": int(outcome.representation.scores.shape[0]),
                "feature_count": int(outcome.representation.scores.shape[1]),
            },
            "fit_sample_count": int(outcome.row_indices.size),
            "fit_source_row_indices_sha256": _array_sha256(outcome.row_indices),
            "fit_source_line_numbers_sha256": (
                outcome.model.metadata["source_row_mapping"]["array_sha256"]
                if outcome.model is not None
                else _array_sha256(outcome.source_lines)
            ),
            "input_matrix_sha256": (
                outcome.model.metadata["input"]["sha256"]
                if outcome.model is not None
                else None
            ),
            "fit_duration_seconds": (
                outcome.model.metadata["execution"]["duration_seconds"]
                if outcome.model is not None
                else None
            ),
            "total_execution_duration_seconds": outcome.duration_seconds,
            "resource_preflight": outcome.resource_preflight,
            "evaluation": evaluation_record,
            "repeatability": outcome.repeatability,
            "failure": outcome.failure,
            "anomaly_labels_used": False,
            "source_line_numbers_used_as_model_features": False,
            "peak_process_memory_measured": False,
        }
        experiment_path = stage_dir / "experiment.json"
        _write_json(experiment_path, experiment)
        files["experiment.json"] = _sha256_file(experiment_path)
        _write_json(stage_dir / "artifact_manifest.json", {"files": files})
        os.replace(stage_dir, artifact_dir)
    finally:
        if stage_dir.exists():
            shutil.rmtree(stage_dir)
    return verify_experiment_artifact_directory(artifact_dir)


def _persist_shared_selection(
    artifact_dir: Path,
    row_indices: np.ndarray,
    source_lines: np.ndarray,
    representation: RepresentationArtifact,
) -> dict[str, Any]:
    if artifact_dir.exists():
        raise FileExistsError(f"Shared selection artifact already exists: {artifact_dir}")
    artifact_dir.mkdir(parents=True, exist_ok=False)
    indices_path = artifact_dir / "source_row_indices.npy"
    source_path = artifact_dir / "source_line_numbers.npy"
    np.save(indices_path, row_indices, allow_pickle=False)
    np.save(source_path, source_lines, allow_pickle=False)
    selection = {
        "sample_count": int(row_indices.size),
        "total_source_rows": int(representation.scores.shape[0]),
        "seed": SHARED_SAMPLE_SEED,
        "selection": "sorted NumPy default_rng(seed).choice(..., replace=False)",
        "source_row_indices_sha256": _array_sha256(row_indices),
        "source_line_numbers_sha256": _array_sha256(source_lines),
        "representation_artifact_path": str(representation.artifact_dir),
        "representation_artifact_manifest_sha256": (
            representation.artifact_manifest_sha256
        ),
        "representation_matrix_sha256": (
            representation.source_artifact_matrix_sha256
        ),
        "anomaly_labels_used": False,
    }
    selection_path = artifact_dir / "selection.json"
    _write_json(selection_path, selection)
    _write_json(
        artifact_dir / "artifact_manifest.json",
        {
            "files": {
                path.name: _sha256_file(path)
                for path in (indices_path, source_path, selection_path)
            }
        },
    )
    verify_shared_selection_artifact_directory(artifact_dir)
    return selection


def resource_gate(resource: dict[str, Any]) -> tuple[bool, str]:
    """Apply the experiment runner's measured-memory, disk, and pairwise limits."""
    if resource["preflight_error"] is not None:
        return False, str(resource["preflight_error"])
    available_memory = resource["available_physical_memory_bytes"]
    available_disk = resource["available_output_disk_bytes"]
    if not isinstance(available_memory, int) or not isinstance(available_disk, int):
        return False, "Reliable available-memory or output-disk preflight is unavailable."
    minimum_memory = (
        resource["estimated_working_bytes"]
        + resource["required_free_memory_reserve_bytes"]
    )
    if available_memory < minimum_memory:
        return (
            False,
            f"Available physical memory {available_memory} bytes is below "
            f"estimated work plus reserve {minimum_memory} bytes.",
        )
    minimum_disk = (
        resource["estimated_output_bytes"]
        + resource["required_free_disk_reserve_bytes"]
    )
    if available_disk < minimum_disk:
        return (
            False,
            f"Available output disk {available_disk} bytes is below "
            f"estimated output plus reserve {minimum_disk} bytes.",
        )
    if resource["estimated_pairwise_bytes"] > BOUNDED_CLUSTERING_PAIRWISE_BYTES:
        return False, "Estimated dense pairwise storage exceeds the engine safeguard."
    return True, "resource preflight passed"


def _available_physical_memory_bytes() -> int:
    status = _MemoryStatusEx()
    status.dwLength = ctypes.sizeof(_MemoryStatusEx)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    function = kernel32.GlobalMemoryStatusEx
    function.argtypes = [ctypes.POINTER(_MemoryStatusEx)]
    function.restype = ctypes.c_int
    if not function(ctypes.byref(status)):
        raise OSError(ctypes.get_last_error(), "GlobalMemoryStatusEx failed.")
    return int(status.ullAvailPhys)


def _algorithm_name(config: object) -> str:
    if isinstance(config, KMeansConfig):
        return "kmeans"
    if isinstance(config, MiniBatchKMeansConfig):
        return "minibatch_kmeans"
    if isinstance(config, DBSCANConfig):
        return "dbscan"
    if isinstance(config, AgglomerativeConfig):
        return "agglomerative"
    if isinstance(config, HDBSCANConfig):
        return "hdbscan"
    raise TypeError("Unsupported clustering configuration.")


def _write_json(path: Path, value: dict[str, Any]) -> None:
    path.write_text(
        json.dumps(value, indent=2, sort_keys=True, allow_nan=False) + "\n",
        encoding="utf-8",
    )


def _read_json_object(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"Expected a JSON object in {path}.")
    return value


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _array_sha256(values: np.ndarray) -> str:
    digest = hashlib.sha256()
    digest.update(str(values.dtype).encode("ascii"))
    digest.update(np.asarray(values.shape, dtype="<i8").tobytes())
    digest.update(np.asarray(values).tobytes(order="C"))
    return digest.hexdigest()
