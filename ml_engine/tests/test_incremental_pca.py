"""Tests for batched sparse-input Incremental PCA."""

import os
from pathlib import Path

import numpy as np
import pytest
from scipy.sparse import csr_matrix

from log_cluster.features.vectorization import (
    _json_sha256,
    _matrix_sha256,
    _numpy_array_sha256,
)
from log_cluster.reduction.dimensionality_reduction import (
    SVDConfig,
    persist_svd_result,
)
from log_cluster.reduction.dimensionality_reduction import (
    fit_transform_sparse as fit_transform_svd,
)
from log_cluster.reduction.pca import (
    PCAConfig,
    PCAModelBundle,
    _process_memory_snapshot,
    fit_transform_sparse,
    load_pca_model,
    persist_pca_result,
    verify_pca_artifact_directory,
)


def _small_input() -> tuple[csr_matrix, list[str]]:
    values = np.array(
        [
            [1.0, 0.0, 2.0, 0.0, 0.0],
            [0.0, 1.0, 0.0, 2.0, 0.0],
            [1.0, 1.0, 0.0, 0.0, 1.0],
            [0.0, 0.0, 1.0, 1.0, 2.0],
            [2.0, 0.0, 1.0, 0.0, 1.0],
            [0.0, 2.0, 0.0, 1.0, 2.0],
            [1.0, 0.0, 1.0, 1.0, 0.0],
            [0.0, 1.0, 2.0, 0.0, 1.0],
            [2.0, 1.0, 0.0, 1.0, 0.0],
            [1.0, 2.0, 1.0, 0.0, 2.0],
        ],
        dtype=np.float32,
    )
    return csr_matrix(values), ["one", "two", "three", "four", "five"]


def _input_reference(
    matrix: csr_matrix,
    feature_names: list[str],
    source_lines: np.ndarray,
) -> dict[str, str]:
    return {
        "representation": "synthetic",
        "artifact_dir": "synthetic",
        "artifact_manifest_sha256": "manifest",
        "matrix_sha256": _matrix_sha256(matrix),
        "feature_names_sha256": _json_sha256(feature_names),
        "source_line_numbers_array_sha256": _numpy_array_sha256(source_lines),
    }


def test_fits_sparse_batches_without_densifying_the_complete_matrix(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    matrix, feature_names = _small_input()
    before = matrix.copy()
    original_toarray = csr_matrix.toarray
    dense_batch_rows: list[int] = []

    def bounded_toarray(
        self: csr_matrix,
        *args: object,
        **kwargs: object,
    ) -> np.ndarray:
        dense_batch_rows.append(self.shape[0])
        assert self.shape[0] < matrix.shape[0]
        return original_toarray(self, *args, **kwargs)

    monkeypatch.setattr(csr_matrix, "toarray", bounded_toarray)
    result = fit_transform_sparse(
        matrix,
        feature_names,
        PCAConfig(n_components=2, batch_size=4),
    )

    assert result.scores.shape == (10, 2)
    assert matrix.has_canonical_format
    assert result.metadata["input"]["format"] == "scipy_csr"
    assert result.metadata["output"]["format"] == "numpy_dense"
    assert result.metadata["output"]["storage_size_bytes"] == result.scores.nbytes
    assert result.metadata["batching"]["full_input_densified"] is False
    assert result.metadata["batching"]["batch_count"] == 3
    assert dense_batch_rows
    assert max(dense_batch_rows) <= 4
    assert np.array_equal(matrix.indptr, before.indptr)
    assert np.array_equal(matrix.indices, before.indices)
    assert np.array_equal(matrix.data, before.data)


def test_fit_and_transform_report_variance_and_preserve_row_alignment() -> None:
    matrix, feature_names = _small_input()
    config = PCAConfig(n_components=2, batch_size=4)

    result = fit_transform_sparse(matrix, feature_names, config)
    transformed_again = result.model.transform(matrix, feature_names)

    assert transformed_again.shape == (matrix.shape[0], config.n_components)
    assert np.allclose(result.scores, transformed_again, atol=1e-6)
    assert len(result.metadata["explained_variance_ratio"]) == 2
    assert len(result.metadata["cumulative_explained_variance_ratio"]) == 2
    assert result.metadata["cumulative_explained_variance_ratio"] == pytest.approx(
        np.cumsum(result.metadata["explained_variance_ratio"]).tolist()
    )
    assert result.metadata["fit_seconds"] >= 0
    assert result.metadata["transform_seconds"] >= 0
    assert result.metadata["memory_usage"]["peak_dense_batch_bytes"] > 0


@pytest.mark.skipif(os.name != "nt", reason="Windows process counters are platform-specific.")
def test_process_memory_snapshot_reads_windows_counters() -> None:
    snapshot = _process_memory_snapshot()

    assert snapshot is not None
    assert snapshot["working_set_bytes"] > 0
    assert snapshot["peak_working_set_bytes"] >= snapshot["working_set_bytes"]


def test_repeated_fits_are_deterministic() -> None:
    matrix, feature_names = _small_input()
    config = PCAConfig(n_components=2, batch_size=4)

    first = fit_transform_sparse(matrix, feature_names, config)
    second = fit_transform_sparse(matrix, feature_names, config)

    assert np.array_equal(first.scores, second.scores)
    assert first.metadata["explained_variance"] == second.metadata["explained_variance"]
    assert first.metadata["explained_variance_ratio"] == second.metadata[
        "explained_variance_ratio"
    ]


@pytest.mark.parametrize(
    "config",
    [
        PCAConfig(n_components=0),
        PCAConfig(n_components=6),
        PCAConfig(n_components=True),  # type: ignore[arg-type]
        PCAConfig(n_components=3, batch_size=2),
        PCAConfig(data_order="random"),
    ],
)
def test_rejects_invalid_pca_configuration(config: PCAConfig) -> None:
    matrix, feature_names = _small_input()

    with pytest.raises(ValueError):
        fit_transform_sparse(matrix, feature_names, config)


def test_rejects_insufficient_rows_non_csr_and_misaligned_feature_names() -> None:
    matrix, feature_names = _small_input()
    with pytest.raises(ValueError, match="input dimensions"):
        fit_transform_sparse(
            matrix[:1],
            feature_names,
            PCAConfig(n_components=2, batch_size=2),
        )
    with pytest.raises(TypeError, match="csr_matrix"):
        fit_transform_sparse(
            matrix.toarray(),
            feature_names,
            PCAConfig(n_components=2, batch_size=4),  # type: ignore[arg-type]
        )
    with pytest.raises(ValueError, match="feature names"):
        fit_transform_sparse(
            matrix,
            feature_names[:-1],
            PCAConfig(n_components=2, batch_size=4),
        )


def test_persists_reloads_and_checksums_model_scores_and_source_rows(
    tmp_path: Path,
) -> None:
    matrix, feature_names = _small_input()
    result = fit_transform_sparse(
        matrix,
        feature_names,
        PCAConfig(n_components=2, batch_size=4),
    )
    source_lines = np.arange(101, 111, dtype=np.int64)
    artifact_dir = tmp_path / "pca_hdfs_v1" / "synthetic" / "2_components"

    persisted = persist_pca_result(
        result,
        artifact_dir,
        feature_names,
        source_lines,
        _input_reference(matrix, feature_names, source_lines),
    )
    loaded_model = load_pca_model(artifact_dir)
    transformed = loaded_model.transform(matrix, feature_names)

    assert isinstance(loaded_model, PCAModelBundle)
    assert transformed.shape == (10, 2)
    assert np.allclose(transformed, result.scores, atol=1e-6)
    assert np.array_equal(
        np.load(artifact_dir / "source_line_numbers.npy", allow_pickle=False),
        source_lines,
    )
    assert persisted["input_reference"] == _input_reference(
        matrix,
        feature_names,
        source_lines,
    )
    assert verify_pca_artifact_directory(artifact_dir) == persisted
    with pytest.raises(FileExistsError):
        persist_pca_result(
            result,
            artifact_dir,
            feature_names,
            source_lines,
            _input_reference(matrix, feature_names, source_lines),
        )


def test_rejects_changed_feature_order(tmp_path: Path) -> None:
    matrix, feature_names = _small_input()
    result = fit_transform_sparse(
        matrix,
        feature_names,
        PCAConfig(n_components=2, batch_size=4),
    )
    source_lines = np.arange(1, 11, dtype=np.int64)
    artifact_dir = tmp_path / "pca"
    persist_pca_result(
        result,
        artifact_dir,
        feature_names,
        source_lines,
        _input_reference(matrix, feature_names, source_lines),
    )

    with pytest.raises(ValueError, match="ordering"):
        load_pca_model(artifact_dir).transform(matrix, list(reversed(feature_names)))


def test_legacy_svd_artifacts_cannot_be_loaded_as_pca(tmp_path: Path) -> None:
    matrix, feature_names = _small_input()
    source_lines = np.arange(1, 11, dtype=np.int64)
    result = fit_transform_svd(
        matrix,
        feature_names,
        SVDConfig(n_components=2),
    )
    legacy_artifact = tmp_path / "svd_hdfs_v1"
    persist_svd_result(
        result,
        legacy_artifact,
        feature_names,
        source_lines,
        {
            "artifact_dir": "legacy",
            "artifact_manifest_sha256": "manifest",
            "matrix_sha256": _matrix_sha256(matrix),
            "feature_names_sha256": _json_sha256(feature_names),
            "source_line_numbers_array_sha256": _numpy_array_sha256(source_lines),
        },
    )

    with pytest.raises(ValueError, match="PCA manifest"):
        verify_pca_artifact_directory(legacy_artifact)
