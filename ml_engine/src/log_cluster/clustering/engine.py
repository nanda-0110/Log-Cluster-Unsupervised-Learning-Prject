"""Validated, bounded clustering adapters for the independent ML engine."""

from __future__ import annotations

import hashlib
import json
import os
import platform
import time
from dataclasses import asdict, dataclass
from typing import Any

import numpy as np
import scipy  # type: ignore[import-untyped]
import sklearn  # type: ignore[import-untyped]
from scipy.sparse import csr_matrix  # type: ignore[import-untyped]
from sklearn.cluster import (  # type: ignore[import-untyped]
    DBSCAN,
    HDBSCAN,
    AgglomerativeClustering,
    KMeans,
    MiniBatchKMeans,
)

type ClusteringInput = np.ndarray | csr_matrix
SUPPORTED_DENSE_METRICS = frozenset(
    {"euclidean", "manhattan", "cityblock", "l1", "l2", "cosine", "minkowski"}
    | {"chebyshev"}
)
SUPPORTED_SPARSE_METRICS = frozenset(
    {"euclidean", "manhattan", "cityblock", "l1", "l2", "cosine"}
)
BOUNDED_CLUSTERING_SAMPLE_LIMIT = 5_000
AGGLOMERATIVE_SAMPLE_LIMIT = 2_000
BOUNDED_CLUSTERING_PAIRWISE_BYTES = 256_000_000
_INPUT_REFERENCE_KEYS = frozenset(
    {
        "artifact_path",
        "artifact_manifest_sha256",
        "matrix_sha256",
        "input_sha256",
        "feature_names_sha256",
        "source_artifact_matrix_sha256",
        "source_line_numbers_array_sha256",
        "representation",
    }
)


@dataclass(frozen=True, slots=True)
class KMeansConfig:
    """Reproducible K-Means settings."""

    n_clusters: int = 8
    random_state: int = 42
    init: str = "k-means++"
    n_init: int = 10
    max_iter: int = 300
    tol: float = 1e-4


@dataclass(frozen=True, slots=True)
class MiniBatchKMeansConfig:
    """Reproducible MiniBatch K-Means settings."""

    n_clusters: int = 8
    random_state: int = 42
    init: str = "k-means++"
    n_init: int = 10
    max_iter: int = 100
    batch_size: int = 1024
    max_no_improvement: int = 10
    tol: float = 0.0


@dataclass(frozen=True, slots=True)
class DBSCANConfig:
    """DBSCAN settings; execution is restricted to bounded sample sizes."""

    eps: float = 0.5
    min_samples: int = 5
    metric: str = "euclidean"


@dataclass(frozen=True, slots=True)
class AgglomerativeConfig:
    """Agglomerative settings; dense input and a strict sample cap are required."""

    n_clusters: int = 2
    linkage: str = "ward"
    metric: str = "euclidean"


@dataclass(frozen=True, slots=True)
class HDBSCANConfig:
    """scikit-learn HDBSCAN settings; execution is bounded."""

    min_cluster_size: int = 5
    min_samples: int | None = None
    metric: str = "euclidean"
    cluster_selection_method: str = "eom"


ClusteringConfig = (
    KMeansConfig
    | MiniBatchKMeansConfig
    | DBSCANConfig
    | AgglomerativeConfig
    | HDBSCANConfig
)


@dataclass(slots=True)
class ClusteringModel:
    """Fitted cluster labels, model, provenance, and explicit capabilities."""

    algorithm: str
    config: dict[str, Any]
    estimator: Any
    labels: np.ndarray
    source_line_numbers: np.ndarray
    input_feature_count: int
    metadata: dict[str, Any]

    @property
    def supports_prediction(self) -> bool:
        return bool(self.metadata["prediction_supported"])

    @property
    def cluster_info(self) -> dict[str, Any]:
        unique_labels, counts = np.unique(self.labels, return_counts=True)
        sizes = {
            int(label): int(count)
            for label, count in zip(unique_labels, counts, strict=True)
            if label != -1
        }
        return {
            "cluster_count": len(sizes),
            "cluster_sizes": sizes,
            "noise_count": int(np.count_nonzero(self.labels == -1)),
            "sample_count": int(self.labels.size),
        }

    def predict(self, matrix: ClusteringInput) -> np.ndarray:
        """Predict labels only for algorithms with a defined predict operation."""
        if not self.supports_prediction:
            raise NotImplementedError(
                f"{self.algorithm} does not support prediction for unseen rows."
            )
        _validate_matrix(matrix)
        if matrix.shape[1] != self.input_feature_count:
            raise ValueError(
                f"Input has {matrix.shape[1]} features; "
                f"expected {self.input_feature_count}."
            )
        if not isinstance(self.estimator, (KMeans, MiniBatchKMeans)):
            raise RuntimeError("Prediction capability metadata does not match the model.")
        return np.asarray(self.estimator.predict(matrix), dtype=np.int64)


def fit_clustering(
    matrix: ClusteringInput,
    config: ClusteringConfig,
    *,
    source_line_numbers: np.ndarray,
    input_representation: str,
    input_artifact_reference: dict[str, Any] | None = None,
) -> ClusteringModel:
    """Fit one configured clustering algorithm without using row IDs as features."""
    _validate_matrix(matrix)
    if not isinstance(input_representation, str) or not input_representation.strip():
        raise ValueError("input_representation must be a nonempty string.")
    source_lines = _validate_source_line_numbers(source_line_numbers, matrix.shape[0])
    _validate_config(config, matrix)
    config_dict = asdict(config)

    input_sha256 = _matrix_sha256(matrix)
    reference = dict(input_artifact_reference or {})
    if set(reference).difference(_INPUT_REFERENCE_KEYS):
        raise ValueError(
            "Input artifact reference contains unsupported fields; labels and "
            "unrelated metadata are not accepted."
        )
    if any(
        not isinstance(value, str) or not value
        for key, value in reference.items()
        if key != "artifact_path"
    ):
        raise ValueError("Input artifact reference values must be nonempty strings.")
    if reference.get("artifact_path") is not None and not isinstance(
        reference["artifact_path"], str
    ):
        raise ValueError("artifact_path must be a string or None.")
    for key in ("input_sha256", "matrix_sha256"):
        if key in reference and reference[key] != input_sha256:
            raise ValueError(f"Input reference {key} does not match the fitted matrix.")
    try:
        json.dumps(reference, allow_nan=False)
    except (TypeError, ValueError) as error:
        raise ValueError(
            "Input artifact reference must contain JSON-serializable values."
        ) from error
    reference.setdefault("artifact_path", None)
    reference["input_sha256"] = input_sha256

    estimator, algorithm, prediction_supported = _build_estimator(config)
    started = time.perf_counter()
    estimator.fit(matrix)
    duration = time.perf_counter() - started
    labels = np.asarray(estimator.labels_, dtype=np.int64)
    if labels.shape != (matrix.shape[0],):
        raise RuntimeError("Clustering estimator returned labels with an invalid shape.")
    if not np.isfinite(labels).all():
        raise RuntimeError("Clustering estimator returned non-finite labels.")
    if _matrix_sha256(matrix) != input_sha256:
        raise RuntimeError("Clustering estimator modified its input matrix.")

    unique_labels, counts = np.unique(labels, return_counts=True)
    cluster_sizes = {
        str(int(label)): int(count)
        for label, count in zip(unique_labels, counts, strict=True)
        if label != -1
    }
    noise_count = int(np.count_nonzero(labels == -1))
    config_seed = config_dict.get("random_state")
    metadata: dict[str, Any] = {
        "algorithm": algorithm,
        "configuration": config_dict,
        "random_seed": config_seed,
        "input": {
            "representation": input_representation,
            "format": "scipy_csr" if isinstance(matrix, csr_matrix) else "numpy_dense",
            "dtype": str(matrix.dtype),
            "sample_count": int(matrix.shape[0]),
            "feature_count": int(matrix.shape[1]),
            "sha256": input_sha256,
            "artifact_reference": reference,
        },
        "source_row_mapping": {
            "sample_count": int(source_lines.size),
            "array_sha256": _array_sha256(source_lines),
            "used_as_model_feature": False,
        },
        "clusters": {
            "cluster_count": len(cluster_sizes),
            "cluster_sizes": cluster_sizes,
            "noise_count": noise_count,
        },
        "execution": {
            "duration_seconds": duration,
            "python": platform.python_version(),
            "scikit_learn": sklearn.__version__,
            "numpy": np.__version__,
            "scipy": scipy.__version__,
            "platform": platform.platform(),
            "cpu_count": os.cpu_count(),
        },
        "prediction_supported": prediction_supported,
        "anomaly_labels_used": False,
        "resource_safeguard": _resource_metadata(matrix.shape[0], config),
    }
    return ClusteringModel(
        algorithm=algorithm,
        config=config_dict,
        estimator=estimator,
        labels=labels,
        source_line_numbers=source_lines,
        input_feature_count=int(matrix.shape[1]),
        metadata=metadata,
    )


def validate_clustering_config(
    config: ClusteringConfig,
    sample_count: int,
    *,
    sparse_input: bool = False,
) -> None:
    """Validate algorithm settings and sample-dependent constraints."""
    if not isinstance(sample_count, int) or isinstance(sample_count, bool) or sample_count < 2:
        raise ValueError("Clustering requires at least two samples.")
    if isinstance(config, KMeansConfig):
        _validate_cluster_count(config.n_clusters, sample_count)
        _validate_seed(config.random_state)
        _validate_init(config.init)
        _positive_int(config.n_init, "n_init")
        _positive_int(config.max_iter, "max_iter")
        _nonnegative_finite(config.tol, "tol")
    elif isinstance(config, MiniBatchKMeansConfig):
        _validate_cluster_count(config.n_clusters, sample_count)
        _validate_seed(config.random_state)
        _validate_init(config.init)
        _positive_int(config.n_init, "n_init")
        _positive_int(config.max_iter, "max_iter")
        _positive_int(config.batch_size, "batch_size")
        _positive_int(config.max_no_improvement, "max_no_improvement")
        _nonnegative_finite(config.tol, "tol")
    elif isinstance(config, DBSCANConfig):
        _positive_finite(config.eps, "eps")
        _positive_int(config.min_samples, "min_samples")
        _validate_metric(config.metric, sparse_input=sparse_input)
        _enforce_bounded_resources(sample_count)
    elif isinstance(config, AgglomerativeConfig):
        _validate_cluster_count(config.n_clusters, sample_count)
        if not isinstance(config.linkage, str) or config.linkage not in {
            "ward",
            "complete",
            "average",
            "single",
        }:
            raise ValueError("linkage must be ward, complete, average, or single.")
        _validate_metric(config.metric)
        if config.linkage == "ward" and config.metric != "euclidean":
            raise ValueError("Ward linkage supports only the euclidean metric.")
        if sparse_input:
            raise TypeError("AgglomerativeClustering does not support sparse CSR input.")
        _enforce_bounded_resources(
            sample_count,
            sample_limit=AGGLOMERATIVE_SAMPLE_LIMIT,
        )
    elif isinstance(config, HDBSCANConfig):
        _positive_int(config.min_cluster_size, "min_cluster_size")
        if config.min_cluster_size < 2:
            raise ValueError("min_cluster_size must be at least 2.")
        if config.min_cluster_size > sample_count:
            raise ValueError("min_cluster_size cannot exceed the sample count.")
        if config.min_samples is not None:
            _positive_int(config.min_samples, "min_samples")
            if config.min_samples > sample_count:
                raise ValueError("min_samples cannot exceed the sample count.")
        _validate_metric(config.metric, sparse_input=sparse_input)
        if not isinstance(config.cluster_selection_method, str) or (
            config.cluster_selection_method not in {"eom", "leaf"}
        ):
            raise ValueError("cluster_selection_method must be eom or leaf.")
        _enforce_bounded_resources(sample_count)
    else:
        raise TypeError("Unsupported clustering configuration type.")


def _validate_config(config: ClusteringConfig, matrix: ClusteringInput) -> None:
    validate_clustering_config(
        config,
        matrix.shape[0],
        sparse_input=isinstance(matrix, csr_matrix),
    )


def _build_estimator(config: ClusteringConfig) -> tuple[Any, str, bool]:
    if isinstance(config, KMeansConfig):
        return (
            KMeans(
                n_clusters=config.n_clusters,
                init=config.init,
                n_init=config.n_init,
                max_iter=config.max_iter,
                tol=config.tol,
                random_state=config.random_state,
                algorithm="lloyd",
            ),
            "kmeans",
            True,
        )
    if isinstance(config, MiniBatchKMeansConfig):
        return (
            MiniBatchKMeans(
                n_clusters=config.n_clusters,
                init=config.init,
                n_init=config.n_init,
                max_iter=config.max_iter,
                batch_size=config.batch_size,
                max_no_improvement=config.max_no_improvement,
                tol=config.tol,
                random_state=config.random_state,
                compute_labels=True,
                reassignment_ratio=0.01,
            ),
            "minibatch_kmeans",
            True,
        )
    if isinstance(config, DBSCANConfig):
        return (
            DBSCAN(
                eps=config.eps,
                min_samples=config.min_samples,
                metric=config.metric,
                n_jobs=1,
            ),
            "dbscan",
            False,
        )
    if isinstance(config, AgglomerativeConfig):
        return (
            AgglomerativeClustering(
                n_clusters=config.n_clusters,
                linkage=config.linkage,
                metric=config.metric,
                compute_full_tree=True,
            ),
            "agglomerative",
            False,
        )
    if isinstance(config, HDBSCANConfig):
        return (
            HDBSCAN(
                min_cluster_size=config.min_cluster_size,
                min_samples=config.min_samples,
                metric=config.metric,
                cluster_selection_method=config.cluster_selection_method,
                n_jobs=1,
                copy=True,
            ),
            "hdbscan",
            False,
        )
    raise TypeError("Unsupported clustering configuration type.")


def _validate_matrix(matrix: ClusteringInput) -> None:
    if isinstance(matrix, csr_matrix):
        if matrix.ndim != 2 or matrix.shape[0] < 1 or matrix.shape[1] < 1:
            raise ValueError("Clustering input must have nonempty sample and feature dimensions.")
        if not matrix.has_canonical_format or not matrix.has_sorted_indices:
            raise ValueError("CSR input must have sorted indices and canonical format.")
        values = matrix.data
    elif isinstance(matrix, np.ndarray):
        if matrix.ndim != 2 or matrix.shape[0] < 1 or matrix.shape[1] < 1:
            raise ValueError("Clustering input must have nonempty sample and feature dimensions.")
        values = matrix
    else:
        raise TypeError("Clustering input must be a dense NumPy array or scipy CSR matrix.")
    if not np.issubdtype(values.dtype, np.number) or np.iscomplexobj(values):
        raise TypeError("Clustering input must contain real numeric values.")
    if not np.isfinite(values).all():
        raise ValueError("Clustering input must contain only finite values.")


def _validate_source_line_numbers(source_line_numbers: np.ndarray, rows: int) -> np.ndarray:
    if not isinstance(source_line_numbers, np.ndarray):
        raise TypeError("source_line_numbers must be a NumPy array.")
    if (
        source_line_numbers.ndim != 1
        or source_line_numbers.size != rows
        or source_line_numbers.dtype.kind not in {"i", "u"}
        or source_line_numbers.size == 0
        or np.any(source_line_numbers < 1)
        or np.unique(source_line_numbers).size != source_line_numbers.size
    ):
        raise ValueError(
            "Source-row mapping must contain one unique positive integer per input row."
        )
    return np.array(source_line_numbers, copy=True)


def _validate_cluster_count(n_clusters: int, sample_count: int) -> None:
    _positive_int(n_clusters, "n_clusters")
    if n_clusters < 2 or n_clusters > sample_count:
        raise ValueError("n_clusters must be between 2 and the sample count.")


def _validate_seed(seed: int) -> None:
    if (
        not isinstance(seed, int)
        or isinstance(seed, bool)
        or seed < 0
        or seed > 2**32 - 1
    ):
        raise ValueError("random_state must be an integer between 0 and 2**32 - 1.")


def _validate_init(init: str) -> None:
    if not isinstance(init, str) or init not in {"k-means++", "random"}:
        raise ValueError("init must be 'k-means++' or 'random'.")


def _validate_metric(metric: str, *, sparse_input: bool = False) -> None:
    supported_metrics = (
        SUPPORTED_SPARSE_METRICS if sparse_input else SUPPORTED_DENSE_METRICS
    )
    if not isinstance(metric, str) or metric not in supported_metrics:
        raise ValueError(
            f"metric must be one of: {', '.join(sorted(supported_metrics))} "
            f"for {'sparse' if sparse_input else 'dense'} input."
        )


def _positive_int(value: int, name: str) -> None:
    if not isinstance(value, int) or isinstance(value, bool) or value < 1:
        raise ValueError(f"{name} must be a positive integer.")


def _positive_finite(value: float, name: str) -> None:
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        raise ValueError(f"{name} must be a positive finite number.")
    if not np.isfinite(value) or value <= 0:
        raise ValueError(f"{name} must be a positive finite number.")


def _nonnegative_finite(value: float, name: str) -> None:
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        raise ValueError(f"{name} must be a finite nonnegative number.")
    if not np.isfinite(value) or value < 0:
        raise ValueError(f"{name} must be a finite nonnegative number.")


def _enforce_bounded_resources(
    sample_count: int,
    *,
    sample_limit: int = BOUNDED_CLUSTERING_SAMPLE_LIMIT,
) -> None:
    estimated_pairwise_bytes = sample_count * sample_count * np.dtype(np.float64).itemsize
    if sample_count > sample_limit:
        raise ValueError(
            f"This algorithm is limited to {sample_limit} samples "
            "per run; use an explicitly bounded sample."
        )
    if estimated_pairwise_bytes > BOUNDED_CLUSTERING_PAIRWISE_BYTES:
        raise ValueError(
            "Estimated dense pairwise storage exceeds the 256 MB safeguard."
        )


def _resource_metadata(sample_count: int, config: ClusteringConfig) -> dict[str, Any]:
    bounded = isinstance(config, (DBSCANConfig, AgglomerativeConfig, HDBSCANConfig))
    sample_limit = (
        AGGLOMERATIVE_SAMPLE_LIMIT
        if isinstance(config, AgglomerativeConfig)
        else BOUNDED_CLUSTERING_SAMPLE_LIMIT
    )
    return {
        "bounded_algorithm": bounded,
        "sample_limit": sample_limit if bounded else None,
        "estimated_dense_pairwise_bytes": (
            sample_count * sample_count * np.dtype(np.float64).itemsize
            if bounded
            else None
        ),
        "estimated_pairwise_budget_bytes": (
            BOUNDED_CLUSTERING_PAIRWISE_BYTES if bounded else None
        ),
        "peak_memory_measured": False,
    }


def _matrix_sha256(matrix: ClusteringInput) -> str:
    digest = hashlib.sha256()
    digest.update(b"clustering-input-v1\0")
    digest.update(str(matrix.dtype).encode("ascii"))
    digest.update(np.asarray(matrix.shape, dtype="<i8").tobytes())
    if isinstance(matrix, csr_matrix):
        digest.update(np.asarray(matrix.indptr, dtype="<i8").tobytes())
        digest.update(np.asarray(matrix.indices, dtype="<i8").tobytes())
        digest.update(np.asarray(matrix.data).tobytes(order="C"))
    else:
        for start in range(0, matrix.shape[0], 8192):
            digest.update(np.asarray(matrix[start : start + 8192]).tobytes(order="C"))
    return digest.hexdigest()


def _array_sha256(values: np.ndarray) -> str:
    digest = hashlib.sha256()
    digest.update(b"clustering-array-v1\0")
    digest.update(str(values.dtype).encode("ascii"))
    digest.update(np.asarray(values.shape, dtype="<i8").tobytes())
    digest.update(np.asarray(values).tobytes(order="C"))
    return digest.hexdigest()
