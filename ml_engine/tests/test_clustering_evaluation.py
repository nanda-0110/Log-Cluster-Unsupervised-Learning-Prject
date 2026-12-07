"""Tests for bounded clustering evaluation and explicit noise handling."""

import numpy as np
import pytest
from scipy.sparse import csr_matrix

from log_cluster.clustering.evaluation import (
    cluster_summary,
    compare_clustering_stability,
    evaluate_clustering,
)


def _two_groups() -> np.ndarray:
    return np.array(
        [
            [0.0, 0.0],
            [0.1, 0.0],
            [0.0, 0.1],
            [5.0, 5.0],
            [5.1, 5.0],
            [5.0, 5.1],
            [100.0, 100.0],
        ],
        dtype=np.float64,
    )


def test_noise_is_excluded_from_scores_and_cluster_size_statistics() -> None:
    labels = np.array([4, 4, 4, 9, 9, 9, -1], dtype=np.int64)

    result = evaluate_clustering(_two_groups(), labels, max_samples=20)
    summary = result.cluster_summary

    assert summary["cluster_count"] == 2
    assert summary["cluster_sizes"] == {"4": 3, "9": 3}
    assert summary["noise_count"] == 1
    assert summary["noise_ratio"] == pytest.approx(1 / 7)
    assert summary["minimum_cluster_size"] == 3
    assert summary["maximum_cluster_size"] == 3
    assert summary["average_cluster_size"] == 3.0
    assert 6 not in result.evaluation_sample_indices
    assert all(metric.value is not None for metric in result.metrics.values())


def test_sample_is_deterministic_stratified_and_bounded() -> None:
    matrix = np.arange(120, dtype=np.float64).reshape(40, 3)
    labels = np.repeat(np.array([2, 5, 8, 11], dtype=np.int64), 10)

    first = evaluate_clustering(matrix, labels, random_state=17, max_samples=12)
    second = evaluate_clustering(matrix, labels, random_state=17, max_samples=12)

    assert np.array_equal(
        first.evaluation_sample_indices,
        second.evaluation_sample_indices,
    )
    assert first.evaluation_sample_indices.size == 12
    assert set(labels[first.evaluation_sample_indices]) == {2, 5, 8, 11}
    assert all(metric.sample_count == 12 for metric in first.metrics.values())


@pytest.mark.parametrize(
    ("labels", "expected_reason"),
    [
        (np.array([-1, -1, -1, -1, -1, -1, -1]), "no non-noise samples"),
        (
            np.array([2, 2, 2, 2, 2, 2, -1]),
            "at least two non-noise clusters are required",
        ),
    ],
)
def test_insufficient_clusters_return_reasons(
    labels: np.ndarray,
    expected_reason: str,
) -> None:
    result = evaluate_clustering(_two_groups(), labels)

    assert all(metric.value is None for metric in result.metrics.values())
    assert all(metric.reason == expected_reason for metric in result.metrics.values())


def test_too_many_clusters_for_bound_returns_reason() -> None:
    matrix = np.arange(60, dtype=np.float64).reshape(20, 3)
    labels = np.arange(20, dtype=np.int64)

    result = evaluate_clustering(matrix, labels, max_samples=5)

    assert result.evaluation_sample_indices.size == 0
    assert all(
        metric.reason == "too many clusters for the configured deterministic sample"
        for metric in result.metrics.values()
    )


def test_cluster_summary_for_all_noise_has_null_cluster_sizes() -> None:
    summary = cluster_summary(np.array([-1, -1], dtype=np.int64))

    assert summary["cluster_count"] == 0
    assert summary["cluster_sizes"] == {}
    assert summary["noise_ratio"] == 1.0
    assert summary["minimum_cluster_size"] is None
    assert summary["maximum_cluster_size"] is None
    assert summary["average_cluster_size"] is None


def test_rejects_invalid_metric_inputs() -> None:
    with pytest.raises(TypeError, match="dense NumPy"):
        evaluate_clustering(
            csr_matrix(_two_groups()),
            np.array([0, 0, 0, 1, 1, 1, -1], dtype=np.int64),  # type: ignore[arg-type]
        )
    with pytest.raises(ValueError, match="matching rows"):
        evaluate_clustering(_two_groups(), np.array([0, 0]))
    with pytest.raises(ValueError, match="integer array"):
        evaluate_clustering(_two_groups(), np.array([0.0, 0.0, 0, 1, 1, 1, -1]))
    with pytest.raises(ValueError, match="finite"):
        evaluate_clustering(
            np.array([[0.0], [np.inf]]),
            np.array([0, 1], dtype=np.int64),
        )
    with pytest.raises(ValueError, match="negative noise"):
        cluster_summary(np.array([-2, 0], dtype=np.int64))
    with pytest.raises(ValueError, match="max_samples"):
        evaluate_clustering(_two_groups(), np.arange(7, dtype=np.int64), max_samples=1)


def test_stability_uses_adjusted_rand_and_accepts_label_permutations() -> None:
    first = np.array([0, 0, 1, 1, -1], dtype=np.int64)
    permuted = np.array([7, 7, 3, 3, -1], dtype=np.int64)
    changed = np.array([0, 1, 1, 0, -1], dtype=np.int64)

    assert compare_clustering_stability(first, permuted) == 1.0
    assert compare_clustering_stability(first, changed) < 1.0
    with pytest.raises(ValueError, match="matching integer"):
        compare_clustering_stability(first, first[:-1])
