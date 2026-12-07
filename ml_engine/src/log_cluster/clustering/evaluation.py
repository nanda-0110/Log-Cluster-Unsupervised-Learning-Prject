"""Bounded internal clustering metrics with an explicit DBSCAN-noise policy."""

from __future__ import annotations

import time
from dataclasses import asdict, dataclass
from typing import Any

import numpy as np
from scipy.sparse import csr_matrix  # type: ignore[import-untyped]
from sklearn.metrics import (  # type: ignore[import-untyped]
    adjusted_rand_score,
    calinski_harabasz_score,
    davies_bouldin_score,
    silhouette_score,
)


@dataclass(frozen=True, slots=True)
class MetricResult:
    """Value or reason a bounded metric could not be calculated."""

    value: float | None
    reason: str | None
    sample_count: int
    duration_seconds: float


@dataclass(frozen=True, slots=True)
class ClusteringEvaluation:
    """Internal scores and cluster-size statistics for one label assignment."""

    metrics: dict[str, MetricResult]
    cluster_summary: dict[str, Any]
    evaluation_sample_indices: np.ndarray
    duration_seconds: float

    def to_dict(self) -> dict[str, Any]:
        """Return JSON-compatible metrics and summary, excluding the index array."""
        return {
            "metrics": {
                name: asdict(result) for name, result in self.metrics.items()
            },
            "cluster_summary": self.cluster_summary,
            "duration_seconds": self.duration_seconds,
            "evaluation_sample_count": int(self.evaluation_sample_indices.size),
        }


_METRIC_NAMES = (
    "silhouette",
    "davies_bouldin",
    "calinski_harabasz",
)


def evaluate_clustering(
    matrix: np.ndarray | csr_matrix,
    labels: np.ndarray,
    *,
    random_state: int = 42,
    max_samples: int = 2_000,
) -> ClusteringEvaluation:
    """Calculate bounded internal metrics, excluding noise label ``-1``.

    A deterministic, label-stratified sample is used only when there are more
    non-noise rows than ``max_samples``. All internal metrics use that same
    sample. Noise rows never count as a cluster or enter any score.
    """
    _validate_matrix(matrix)
    if isinstance(matrix, csr_matrix):
        raise TypeError("Cluster metrics require dense NumPy representations.")
    if not isinstance(labels, np.ndarray):
        raise TypeError("labels must be a NumPy array.")
    if (
        labels.ndim != 1
        or labels.size != matrix.shape[0]
        or labels.dtype.kind not in {"i", "u"}
    ):
        raise ValueError("labels must be a one-dimensional integer array matching rows.")
    if labels.size < 2:
        raise ValueError("Cluster metrics require at least two samples.")
    if labels.dtype.kind == "i" and np.any(labels < -1):
        raise ValueError("Only -1 may be used as a negative noise label.")
    if (
        not isinstance(random_state, int)
        or isinstance(random_state, bool)
        or random_state < 0
        or random_state > 2**32 - 1
    ):
        raise ValueError("random_state must be between 0 and 2**32 - 1.")
    if (
        not isinstance(max_samples, int)
        or isinstance(max_samples, bool)
        or max_samples < 2
    ):
        raise ValueError("max_samples must be an integer of at least two.")

    started = time.perf_counter()
    summary = cluster_summary(labels)
    valid_indices = np.flatnonzero(labels != -1).astype(np.int64)
    valid_labels = labels[valid_indices]
    unique_labels = np.unique(valid_labels)
    if valid_indices.size <= max_samples:
        sample_indices = valid_indices
    elif unique_labels.size > max_samples:
        sample_indices = np.empty(0, dtype=np.int64)
    else:
        sample_indices = _stratified_sample_indices(
            valid_indices,
            valid_labels,
            max_samples,
            random_state,
        )

    insufficient_reason = _metric_input_reason(
        valid_labels,
        sample_indices,
        labels[sample_indices] if sample_indices.size else np.empty(0, dtype=labels.dtype),
    )
    metrics: dict[str, MetricResult] = {}
    if insufficient_reason is not None:
        for name in _METRIC_NAMES:
            metrics[name] = MetricResult(
                value=None,
                reason=insufficient_reason,
                sample_count=int(sample_indices.size),
                duration_seconds=0.0,
            )
    else:
        metric_matrix = np.asarray(matrix[sample_indices])
        metric_labels = labels[sample_indices]
        scorers = {
            "silhouette": silhouette_score,
            "davies_bouldin": davies_bouldin_score,
            "calinski_harabasz": calinski_harabasz_score,
        }
        for name, scorer in scorers.items():
            metric_started = time.perf_counter()
            try:
                score = float(scorer(metric_matrix, metric_labels))
                if not np.isfinite(score):
                    metrics[name] = MetricResult(
                        value=None,
                        reason="metric returned a non-finite value",
                        sample_count=int(sample_indices.size),
                        duration_seconds=time.perf_counter() - metric_started,
                    )
                else:
                    metrics[name] = MetricResult(
                        value=score,
                        reason=None,
                        sample_count=int(sample_indices.size),
                        duration_seconds=time.perf_counter() - metric_started,
                    )
            except ValueError as error:
                metrics[name] = MetricResult(
                    value=None,
                    reason=f"{type(error).__name__}: {error}",
                    sample_count=int(sample_indices.size),
                    duration_seconds=time.perf_counter() - metric_started,
                )

    return ClusteringEvaluation(
        metrics=metrics,
        cluster_summary=summary,
        evaluation_sample_indices=sample_indices,
        duration_seconds=time.perf_counter() - started,
    )


def cluster_summary(labels: np.ndarray) -> dict[str, Any]:
    """Summarize non-noise cluster sizes and the fraction of noise rows."""
    if not isinstance(labels, np.ndarray) or labels.ndim != 1:
        raise TypeError("labels must be a one-dimensional NumPy array.")
    if labels.size == 0 or labels.dtype.kind not in {"i", "u"}:
        raise ValueError("labels must be a nonempty integer array.")
    if labels.dtype.kind == "i" and np.any(labels < -1):
        raise ValueError("Only -1 may be used as a negative noise label.")

    unique_labels, counts = np.unique(labels, return_counts=True)
    cluster_sizes = {
        str(int(label)): int(count)
        for label, count in zip(unique_labels, counts, strict=True)
        if label != -1
    }
    sizes = list(cluster_sizes.values())
    noise_count = int(np.count_nonzero(labels == -1))
    return {
        "sample_count": int(labels.size),
        "cluster_count": len(cluster_sizes),
        "cluster_sizes": cluster_sizes,
        "noise_count": noise_count,
        "noise_ratio": float(noise_count / labels.size),
        "minimum_cluster_size": min(sizes) if sizes else None,
        "maximum_cluster_size": max(sizes) if sizes else None,
        "average_cluster_size": float(np.mean(sizes)) if sizes else None,
    }


def compare_clustering_stability(
    first_labels: np.ndarray,
    second_labels: np.ndarray,
) -> float:
    """Return adjusted Rand agreement between two runs on identical rows."""
    if (
        not isinstance(first_labels, np.ndarray)
        or not isinstance(second_labels, np.ndarray)
        or first_labels.ndim != 1
        or second_labels.ndim != 1
        or first_labels.size != second_labels.size
        or first_labels.size < 2
        or first_labels.dtype.kind not in {"i", "u"}
        or second_labels.dtype.kind not in {"i", "u"}
    ):
        raise ValueError("Stability comparison requires matching integer label arrays.")
    if (
        first_labels.dtype.kind == "i"
        and np.any(first_labels < -1)
        or second_labels.dtype.kind == "i"
        and np.any(second_labels < -1)
    ):
        raise ValueError("Only -1 may be used as a negative noise label.")
    return float(adjusted_rand_score(first_labels, second_labels))


def _validate_matrix(matrix: np.ndarray | csr_matrix) -> None:
    if isinstance(matrix, csr_matrix):
        return
    if not isinstance(matrix, np.ndarray):
        raise TypeError("Cluster metrics accept dense NumPy arrays only.")
    if matrix.ndim != 2 or matrix.shape[0] < 2 or matrix.shape[1] < 1:
        raise ValueError("Metric input must have at least two rows and one feature.")
    if not np.issubdtype(matrix.dtype, np.number) or np.iscomplexobj(matrix):
        raise TypeError("Metric input must contain real numeric values.")
    if not np.isfinite(matrix).all():
        raise ValueError("Metric input must contain only finite values.")


def _metric_input_reason(
    all_valid_labels: np.ndarray,
    sampled_indices: np.ndarray,
    sampled_labels: np.ndarray,
) -> str | None:
    if all_valid_labels.size == 0:
        return "no non-noise samples"
    if np.unique(all_valid_labels).size < 2:
        return "at least two non-noise clusters are required"
    if sampled_indices.size == 0:
        return "too many clusters for the configured deterministic sample"
    cluster_count = np.unique(sampled_labels).size
    if cluster_count < 2:
        return "the evaluation sample contains fewer than two non-noise clusters"
    if cluster_count >= sampled_labels.size:
        return "the evaluation sample must contain more samples than clusters"
    return None


def _stratified_sample_indices(
    valid_indices: np.ndarray,
    valid_labels: np.ndarray,
    sample_size: int,
    random_state: int,
) -> np.ndarray:
    unique_labels, counts = np.unique(valid_labels, return_counts=True)
    if unique_labels.size > sample_size:
        return np.empty(0, dtype=np.int64)

    allocations = np.ones(unique_labels.size, dtype=np.int64)
    remaining = sample_size - int(allocations.sum())
    capacities = counts - allocations
    while remaining > 0 and np.any(capacities > 0):
        available = int(capacities.sum())
        expected = remaining * capacities / available
        additions = np.minimum(np.floor(expected).astype(np.int64), capacities)
        added = int(additions.sum())
        allocations += additions
        capacities -= additions
        remaining -= added
        if remaining == 0 or not np.any(capacities > 0):
            break
        fractional = expected - np.floor(expected)
        order = np.argsort(-fractional, kind="stable")
        for index in order:
            if remaining == 0:
                break
            if capacities[index] > 0:
                allocations[index] += 1
                capacities[index] -= 1
                remaining -= 1

    rng = np.random.default_rng(random_state)
    selected: list[np.ndarray] = []
    for label, allocation in zip(unique_labels, allocations, strict=True):
        cluster_indices = valid_indices[valid_labels == label]
        chosen = rng.choice(cluster_indices, size=int(allocation), replace=False)
        selected.append(np.asarray(chosen, dtype=np.int64))
    return np.sort(np.concatenate(selected))
