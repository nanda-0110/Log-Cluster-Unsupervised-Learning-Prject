"""Focused tests for bounded clustering, row provenance, and persistence."""

from pathlib import Path

import numpy as np
import pytest
from scipy.sparse import csr_matrix

from log_cluster.clustering import (
    AGGLOMERATIVE_SAMPLE_LIMIT,
    BOUNDED_CLUSTERING_SAMPLE_LIMIT,
    AgglomerativeConfig,
    DBSCANConfig,
    HDBSCANConfig,
    KMeansConfig,
    MiniBatchKMeansConfig,
    fit_clustering,
    load_clustering_artifact,
    persist_clustering_result,
    validate_clustering_config,
    verify_clustering_artifact_directory,
)


def _two_groups() -> np.ndarray:
    return np.array(
        [[0.0, 0.0], [0.1, 0.0], [0.0, 0.1], [5.0, 5.0], [5.1, 5.0], [5.0, 5.1]],
        dtype=np.float64,
    )


def _source_lines(rows: int) -> np.ndarray:
    return np.arange(100, 100 + rows, dtype=np.int64)


def _fit(matrix: np.ndarray | csr_matrix, config: object):
    return fit_clustering(
        matrix,
        config,  # type: ignore[arg-type]
        source_line_numbers=_source_lines(matrix.shape[0]),
        input_representation="synthetic",
    )


def test_kmeans_repeats_and_predicts() -> None:
    values = _two_groups()
    config = KMeansConfig(n_clusters=2, random_state=23, n_init=5)

    first = _fit(values, config)
    second = _fit(values, config)

    assert np.array_equal(first.labels, second.labels)
    assert np.array_equal(first.predict(values), first.labels)
    assert first.cluster_info["cluster_count"] == 2
    assert first.metadata["random_seed"] == 23


def test_sparse_algorithms_do_not_call_toarray(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    matrix = csr_matrix(_two_groups())
    converted_rows: list[int] = []
    original_toarray = csr_matrix.toarray

    def track_bounded_dense_row(
        values: csr_matrix,
        *args: object,
        **kwargs: object,
    ) -> np.ndarray:
        converted_rows.append(values.shape[0])
        if values.shape[0] > 1:
            raise AssertionError("Clustering must not densify multiple CSR rows.")
        return original_toarray(values, *args, **kwargs)

    monkeypatch.setattr(csr_matrix, "toarray", track_bounded_dense_row)
    for config in (
        KMeansConfig(n_clusters=2, n_init=5),
        MiniBatchKMeansConfig(n_clusters=2, n_init=3, batch_size=3),
        DBSCANConfig(eps=0.25, min_samples=1),
        HDBSCANConfig(min_cluster_size=2, min_samples=1),
    ):
        start = len(converted_rows)
        assert _fit(matrix, config).labels.shape == (6,)
        algorithm_conversions = converted_rows[start:]
        if isinstance(config, (KMeansConfig, MiniBatchKMeansConfig)):
            assert algorithm_conversions
            assert max(algorithm_conversions) == 1
        else:
            assert not algorithm_conversions


def test_minibatch_kmeans_predicts_for_dense_and_csr() -> None:
    values = _two_groups()
    config = MiniBatchKMeansConfig(
        n_clusters=2,
        random_state=11,
        n_init=3,
        batch_size=3,
    )

    dense_result = _fit(values, config)
    sparse_result = _fit(csr_matrix(values), config)
    repeat_result = _fit(values, config)

    assert dense_result.supports_prediction
    assert np.array_equal(dense_result.labels, repeat_result.labels)
    assert dense_result.predict(values).shape == (6,)
    assert sparse_result.predict(csr_matrix(values)).shape == (6,)


def test_dbscan_handles_noise_and_sparse_input() -> None:
    values = csr_matrix(
        np.array([[0.0], [0.1], [5.0], [5.1], [20.0]], dtype=np.float64)
    )
    result = _fit(values, DBSCANConfig(eps=0.25, min_samples=2))

    assert -1 in result.labels
    assert result.cluster_info["cluster_count"] == 2
    assert result.cluster_info["noise_count"] == 1
    assert not result.supports_prediction
    with pytest.raises(NotImplementedError, match="does not support prediction"):
        result.predict(values)


def test_agglomerative_dense_input_and_no_prediction() -> None:
    values = _two_groups()
    result = _fit(values, AgglomerativeConfig(n_clusters=2, metric="euclidean"))

    assert result.cluster_info["cluster_count"] == 2
    with pytest.raises(NotImplementedError):
        result.predict(values)
    with pytest.raises(TypeError, match="does not support sparse"):
        _fit(csr_matrix(values), AgglomerativeConfig(n_clusters=2))


def test_hdbscan_supported_without_optional_dependency() -> None:
    values = csr_matrix(_two_groups())
    result = _fit(
        values,
        HDBSCANConfig(min_cluster_size=2, min_samples=1),
    )
    repeated = _fit(
        values,
        HDBSCANConfig(min_cluster_size=2, min_samples=1),
    )

    assert result.algorithm == "hdbscan"
    assert np.array_equal(result.labels, repeated.labels)
    assert result.cluster_info["cluster_count"] >= 1
    assert not result.supports_prediction
    assert result.metadata["random_seed"] is None


@pytest.mark.parametrize(
    "config",
    [
        KMeansConfig(n_clusters=1),
        KMeansConfig(n_clusters=7),
        KMeansConfig(random_state=-1),
        KMeansConfig(n_init=0),
        MiniBatchKMeansConfig(batch_size=0),
        DBSCANConfig(eps=0),
        DBSCANConfig(metric="precomputed"),
        AgglomerativeConfig(linkage="invalid"),
        AgglomerativeConfig(linkage="ward", metric="cosine"),
        HDBSCANConfig(min_cluster_size=1),
        HDBSCANConfig(cluster_selection_method="invalid"),
    ],
)
def test_rejects_invalid_configuration(config: object) -> None:
    with pytest.raises(ValueError):
        validate_clustering_config(config, 6)  # type: ignore[arg-type]


def test_rejects_invalid_inputs_and_source_mapping() -> None:
    lines = _source_lines(6)
    with pytest.raises(ValueError, match="finite"):
        fit_clustering(
            np.array([[0.0], [np.nan]]),
            KMeansConfig(n_clusters=2),
            source_line_numbers=_source_lines(2),
            input_representation="invalid",
        )
    with pytest.raises(ValueError, match="at least two"):
        fit_clustering(
            np.array([[1.0]]),
            KMeansConfig(n_clusters=2),
            source_line_numbers=np.array([1]),
            input_representation="invalid",
        )
    with pytest.raises(ValueError, match="unique positive integer"):
        fit_clustering(
            _two_groups(),
            KMeansConfig(n_clusters=2),
            source_line_numbers=np.array([1, 2, 3, 4, 5, 5]),
            input_representation="invalid",
        )
    with pytest.raises(ValueError, match="does not match"):
        fit_clustering(
            _two_groups(),
            KMeansConfig(n_clusters=2),
            source_line_numbers=lines,
            input_representation="invalid",
            input_artifact_reference={"matrix_sha256": "wrong"},
        )
    with pytest.raises(ValueError, match="unsupported fields"):
        fit_clustering(
            _two_groups(),
            KMeansConfig(n_clusters=2),
            source_line_numbers=lines,
            input_representation="invalid",
            input_artifact_reference={"anomaly_labels": "not-accepted"},
        )
    with pytest.raises(ValueError, match="nonempty"):
        fit_clustering(
            np.empty((0, 2)),
            KMeansConfig(n_clusters=2),
            source_line_numbers=np.empty((0,), dtype=np.int64),
            input_representation="invalid",
        )


def test_rejects_incompatible_sparse_distance_metrics() -> None:
    with pytest.raises(ValueError, match="for sparse input"):
        validate_clustering_config(
            DBSCANConfig(metric="chebyshev"),
            6,
            sparse_input=True,
        )
    with pytest.raises(ValueError, match="for sparse input"):
        validate_clustering_config(
            HDBSCANConfig(metric="minkowski"),
            6,
            sparse_input=True,
        )


@pytest.mark.parametrize(
    "config",
    [
        DBSCANConfig(),
        AgglomerativeConfig(n_clusters=2),
        HDBSCANConfig(min_cluster_size=2),
    ],
)
def test_bounded_algorithms_refuse_oversized_sample(config: object) -> None:
    with pytest.raises(ValueError, match="limited to"):
        validate_clustering_config(
            config,  # type: ignore[arg-type]
            BOUNDED_CLUSTERING_SAMPLE_LIMIT + 1,
        )


def test_agglomerative_has_tighter_sample_cap() -> None:
    with pytest.raises(ValueError, match="limited to 2000 samples"):
        validate_clustering_config(
            AgglomerativeConfig(n_clusters=2),
            AGGLOMERATIVE_SAMPLE_LIMIT + 1,
        )


def test_persistence_reload_integrity_and_row_alignment(tmp_path: Path) -> None:
    values = _two_groups()
    result = _fit(values, KMeansConfig(n_clusters=2, random_state=3, n_init=5))
    artifact_dir = tmp_path / "kmeans"

    persisted = persist_clustering_result(result, artifact_dir)
    loaded = load_clustering_artifact(artifact_dir)

    assert verify_clustering_artifact_directory(artifact_dir) == persisted
    assert np.array_equal(loaded.labels, result.labels)
    assert np.array_equal(loaded.source_line_numbers, result.source_line_numbers)
    assert np.array_equal(loaded.predict(values), result.predict(values))
    assert persisted["input"]["sample_count"] == values.shape[0]
    assert persisted["source_row_mapping"]["used_as_model_feature"] is False
    assert persisted["anomaly_labels_used"] is False
    with pytest.raises(FileExistsError):
        persist_clustering_result(result, artifact_dir)


def test_persistence_detects_tampering(tmp_path: Path) -> None:
    result = _fit(_two_groups(), KMeansConfig(n_clusters=2, n_init=5))
    artifact_dir = tmp_path / "kmeans"
    persist_clustering_result(result, artifact_dir)
    with (artifact_dir / "cluster_labels.npy").open("ab") as output:
        output.write(b"tampered")

    with pytest.raises(ValueError, match="checksum mismatch"):
        verify_clustering_artifact_directory(artifact_dir)


def test_persistence_refuses_phase_5_and_6_artifact_paths(tmp_path: Path) -> None:
    result = _fit(_two_groups(), KMeansConfig(n_clusters=2, n_init=5))

    with pytest.raises(ValueError, match="cannot be written into Phase 5 or Phase 6"):
        persist_clustering_result(
            result,
            Path(__file__).parents[2]
            / "storage"
            / "artifacts"
            / "svd_hdfs_v1"
            / "new_clustering_output",
        )
