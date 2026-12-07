"""Tests for reusable sparse-input Truncated SVD."""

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
    SVDModelBundle,
    fit_transform_sparse,
    load_svd_model,
    persist_svd_result,
    verify_svd_artifact_directory,
)


def _small_input() -> tuple[csr_matrix, list[str]]:
    values = np.array(
        [
            [1.0, 0.0, 2.0, 0.0],
            [0.0, 1.0, 0.0, 2.0],
            [1.0, 1.0, 0.0, 0.0],
            [0.0, 0.0, 1.0, 1.0],
            [2.0, 0.0, 1.0, 0.0],
            [0.0, 2.0, 0.0, 1.0],
        ],
        dtype=np.float32,
    )
    return csr_matrix(values), ["alpha", "beta", "gamma", "delta"]


def _input_reference(
    matrix: csr_matrix,
    feature_names: list[str],
    source_line_numbers: np.ndarray,
) -> dict[str, str]:
    return {
        "artifact_dir": "synthetic",
        "artifact_manifest_sha256": "manifest-hash",
        "matrix_sha256": _matrix_sha256(matrix),
        "feature_names_sha256": _json_sha256(feature_names),
        "source_line_numbers_array_sha256": _numpy_array_sha256(source_line_numbers),
    }


def test_fits_csr_without_densifying_and_reports_output_metadata(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    matrix, feature_names = _small_input()
    before = matrix.copy()

    def reject_dense(*args: object, **kwargs: object) -> None:
        raise AssertionError("The input CSR matrix must not be densified.")

    monkeypatch.setattr(csr_matrix, "toarray", reject_dense)
    monkeypatch.setattr(csr_matrix, "todense", reject_dense)
    result = fit_transform_sparse(
        matrix,
        feature_names,
        SVDConfig(n_components=2),
    )

    assert isinstance(matrix, csr_matrix)
    assert result.scores.shape == (6, 2)
    assert result.metadata["input"]["format"] == "scipy_csr"
    assert result.metadata["input"]["rows"] == 6
    assert result.metadata["input"]["columns"] == 4
    assert result.metadata["output"]["format"] == "numpy_dense"
    assert result.metadata["output"]["storage_size_bytes"] == result.scores.nbytes
    assert len(result.metadata["explained_variance"]) == 2
    assert len(result.metadata["explained_variance_ratio"]) == 2
    assert len(result.metadata["cumulative_explained_variance_ratio"]) == 2
    assert result.metadata["fit_seconds"] >= 0
    assert result.metadata["transform_seconds"] >= 0
    assert np.array_equal(matrix.indptr, before.indptr)
    assert np.array_equal(matrix.indices, before.indices)
    assert np.array_equal(matrix.data, before.data)


def test_repeated_fits_are_deterministic() -> None:
    matrix, feature_names = _small_input()
    config = SVDConfig(n_components=2, random_state=17)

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
        SVDConfig(n_components=0),
        SVDConfig(n_components=4),
        SVDConfig(n_components=True),  # type: ignore[arg-type]
        SVDConfig(random_state=-1),
        SVDConfig(algorithm="arpack"),
        SVDConfig(n_iter=0),
    ],
)
def test_rejects_invalid_svd_configuration(config: SVDConfig) -> None:
    matrix, feature_names = _small_input()

    with pytest.raises(ValueError):
        fit_transform_sparse(matrix, feature_names, config)


def test_rejects_invalid_and_empty_inputs() -> None:
    matrix, feature_names = _small_input()
    with pytest.raises(TypeError, match="csr_matrix"):
        fit_transform_sparse(matrix.toarray(), feature_names, SVDConfig(n_components=2))  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="nonempty"):
        fit_transform_sparse(
            csr_matrix((6, 4), dtype=np.float32),
            feature_names,
            SVDConfig(n_components=2),
        )
    nonfinite = csr_matrix(
        np.array(
            [
                [np.nan, 0.0, 1.0, 0.0],
                [0.0, 1.0, 0.0, 0.0],
                [1.0, 0.0, 0.0, 1.0],
                [0.0, 1.0, 1.0, 0.0],
                [1.0, 0.0, 1.0, 0.0],
                [0.0, 1.0, 0.0, 1.0],
            ],
            dtype=np.float32,
        )
    )
    with pytest.raises(ValueError, match="finite"):
        fit_transform_sparse(nonfinite, feature_names, SVDConfig(n_components=2))
    with pytest.raises(ValueError, match="feature names"):
        fit_transform_sparse(matrix, feature_names[:-1], SVDConfig(n_components=2))


def test_persists_reloads_and_transforms_new_compatible_input(tmp_path: Path) -> None:
    matrix, feature_names = _small_input()
    result = fit_transform_sparse(
        matrix,
        feature_names,
        SVDConfig(n_components=2),
    )
    source_lines = np.array([10, 20, 30, 40, 50, 60], dtype=np.int64)
    artifact_dir = tmp_path / "svd-artifacts"

    persisted_metadata = persist_svd_result(
        result,
        artifact_dir,
        feature_names,
        source_lines,
        _input_reference(matrix, feature_names, source_lines),
    )
    loaded_model = load_svd_model(artifact_dir)
    new_input = csr_matrix(
        np.array(
            [
                [1.0, 0.0, 0.0, 1.0],
                [0.0, 0.0, 0.0, 0.0],
            ],
            dtype=np.float32,
        )
    )
    transformed = loaded_model.transform(new_input, feature_names)

    assert isinstance(loaded_model, SVDModelBundle)
    assert transformed.shape == (2, 2)
    assert np.array_equal(transformed[1], np.zeros(2, dtype=np.float32))
    assert persisted_metadata["input_reference"] == _input_reference(
        matrix,
        feature_names,
        source_lines,
    )
    assert persisted_metadata["output"]["storage_size_bytes"] == result.scores.nbytes
    assert verify_svd_artifact_directory(artifact_dir) == persisted_metadata


def test_transform_rejects_changed_feature_order(tmp_path: Path) -> None:
    matrix, feature_names = _small_input()
    result = fit_transform_sparse(matrix, feature_names, SVDConfig(n_components=2))
    artifact_dir = tmp_path / "svd-artifacts"
    source_lines = np.array([1, 2, 3, 4, 5, 6], dtype=np.int64)
    persist_svd_result(
        result,
        artifact_dir,
        feature_names,
        source_lines,
        _input_reference(matrix, feature_names, source_lines),
    )
    model = load_svd_model(artifact_dir)

    with pytest.raises(ValueError, match="ordering"):
        model.transform(matrix, list(reversed(feature_names)))


def test_manifest_detects_artifact_tampering(tmp_path: Path) -> None:
    matrix, feature_names = _small_input()
    result = fit_transform_sparse(matrix, feature_names, SVDConfig(n_components=2))
    artifact_dir = tmp_path / "svd-artifacts"
    source_lines = np.array([1, 2, 3, 4, 5, 6], dtype=np.int64)
    persist_svd_result(
        result,
        artifact_dir,
        feature_names,
        source_lines,
        _input_reference(matrix, feature_names, source_lines),
    )
    output_path = artifact_dir / "transformed_matrix.npy"
    with output_path.open("ab") as output:
        output.write(b"tampered")

    with pytest.raises(ValueError, match="checksum mismatch"):
        verify_svd_artifact_directory(artifact_dir)
