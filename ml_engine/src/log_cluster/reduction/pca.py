"""Sparse-input Incremental PCA with versioned, checksummed artifacts."""

from __future__ import annotations

import ctypes
import hashlib
import importlib
import os
import platform
import shutil
import tempfile
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import joblib  # type: ignore[import-untyped]
import numpy as np
import scipy  # type: ignore[import-untyped]
import sklearn  # type: ignore[import-untyped]
from scipy.sparse import csr_matrix, load_npz  # type: ignore[import-untyped]
from sklearn.decomposition import IncrementalPCA  # type: ignore[import-untyped]

from log_cluster.config.paths import PROJECT_ROOT
from log_cluster.features.vectorization import (
    DEFAULT_TFIDF_ARTIFACT_DIR,
    _json_sha256,
    _matrix_sha256,
    _numpy_array_sha256,
    _read_json_array,
    _read_json_object,
    _sha256_file,
    _write_json,
    verify_artifact_directory,
)

DEFAULT_PCA_ARTIFACT_ROOT = (
    PROJECT_ROOT / "storage" / "artifacts" / "pca_hdfs_v1"
)
DEFAULT_PCA_REPRESENTATION_ROOT = (
    DEFAULT_PCA_ARTIFACT_ROOT / "representation_comparison"
)
DEFAULT_PCA_ARTIFACT_DIR = (
    DEFAULT_PCA_REPRESENTATION_ROOT / "tfidf_reference" / "100_components"
)
_PCA_ARTIFACT_FORMAT_VERSION = 1
_PCA_REDUCER_NAME = "sklearn.decomposition.IncrementalPCA"


@dataclass(frozen=True, slots=True)
class PCAConfig:
    """Reproducible Incremental PCA settings; batches follow source-row order."""

    n_components: int = 100
    batch_size: int = 1_024
    data_order: str = "source_row"


@dataclass(slots=True)
class PCAModelBundle:
    """Fitted PCA reducer plus feature ordering required for compatible transforms."""

    estimator: IncrementalPCA
    config: PCAConfig
    feature_names_sha256: str
    n_features_in: int

    def transform(
        self,
        matrix: csr_matrix,
        feature_names: list[str] | tuple[str, ...],
    ) -> np.ndarray:
        """Transform CSR rows in batches after checking fitted feature identity."""
        _validate_input(matrix, feature_names, require_signal=False)
        if matrix.shape[1] != self.n_features_in:
            raise ValueError(
                f"Input has {matrix.shape[1]} columns; expected {self.n_features_in}."
            )
        if _json_sha256(list(feature_names)) != self.feature_names_sha256:
            raise ValueError("Input feature names or column ordering do not match the fit.")
        return _transform_in_batches(matrix, self.estimator, self.config)


@dataclass(slots=True)
class PCAFitResult:
    """Fitted reducer, dense low-dimensional scores, and measured run metadata."""

    model: PCAModelBundle
    scores: np.ndarray
    metadata: dict[str, Any]


def fit_transform_sparse(
    matrix: csr_matrix,
    feature_names: list[str] | tuple[str, ...],
    config: PCAConfig = PCAConfig(),
) -> PCAFitResult:
    """Fit Incremental PCA on CSR batches and transform all rows in batches.

    Only one CSR slice at a time is converted to a dense array. The source matrix
    remains sparse and is checksummed before and after the operation.
    """
    _validate_input(matrix, feature_names)
    _validate_config(config, matrix.shape)
    feature_names_list = list(feature_names)
    feature_names_sha256 = _json_sha256(feature_names_list)
    input_matrix_sha256 = _matrix_sha256(matrix)
    input_shape = tuple(int(value) for value in matrix.shape)
    input_nnz = int(matrix.nnz)
    input_dtype = str(matrix.dtype)
    input_csr_bytes = _csr_storage_size(matrix)
    batch_ranges = _batch_ranges(matrix.shape[0], config)
    process_memory_before = _process_memory_snapshot()
    peak_dense_batch_bytes = 0

    estimator = IncrementalPCA(n_components=config.n_components)
    fit_started = time.perf_counter()
    for start, end in batch_ranges:
        dense_batch = _dense_batch(matrix, start, end)
        peak_dense_batch_bytes = max(peak_dense_batch_bytes, int(dense_batch.nbytes))
        estimator.partial_fit(dense_batch)
        del dense_batch
    fit_seconds = time.perf_counter() - fit_started

    transform_started = time.perf_counter()
    scores = _transform_in_batches(matrix, estimator, config)
    transform_seconds = time.perf_counter() - transform_started
    _validate_scores(scores, matrix.shape[0], config.n_components)
    if _matrix_sha256(matrix) != input_matrix_sha256:
        raise RuntimeError("IncrementalPCA modified its input CSR matrix.")

    process_memory_after = _process_memory_snapshot()
    variance = [float(value) for value in estimator.explained_variance_]
    variance_ratio = [float(value) for value in estimator.explained_variance_ratio_]
    cumulative_variance_ratio = np.cumsum(
        np.asarray(variance_ratio, dtype=np.float64)
    ).tolist()
    model = PCAModelBundle(
        estimator=estimator,
        config=config,
        feature_names_sha256=feature_names_sha256,
        n_features_in=matrix.shape[1],
    )
    metadata: dict[str, Any] = {
        "configuration": asdict(config),
        "input": {
            "format": "scipy_csr",
            "rows": input_shape[0],
            "columns": input_shape[1],
            "dtype": input_dtype,
            "nonzero_elements": input_nnz,
            "csr_storage_size_bytes": input_csr_bytes,
            "sha256": input_matrix_sha256,
            "feature_names_sha256": feature_names_sha256,
        },
        "output": {
            "format": "numpy_dense",
            "rows": int(scores.shape[0]),
            "columns": int(scores.shape[1]),
            "dtype": str(scores.dtype),
            "storage_size_bytes": int(scores.nbytes),
            "sha256": _array_sha256(scores),
        },
        "explained_variance": variance,
        "explained_variance_ratio": variance_ratio,
        "cumulative_explained_variance_ratio": [
            float(value) for value in cumulative_variance_ratio
        ],
        "fit_seconds": fit_seconds,
        "transform_seconds": transform_seconds,
        "processing_duration_seconds": fit_seconds + transform_seconds,
        "batching": {
            "batch_size": config.batch_size,
            "batch_count": len(batch_ranges),
            "largest_batch_rows": max(end - start for start, end in batch_ranges),
            "dense_batch_conversion": True,
            "full_input_densified": False,
            "data_order": config.data_order,
        },
        "memory_usage": _memory_metadata(
            process_memory_before,
            process_memory_after,
            peak_dense_batch_bytes,
        ),
        "runtime": {
            "python": platform.python_version(),
            "scikit_learn": sklearn.__version__,
            "numpy": np.__version__,
            "scipy": scipy.__version__,
        },
    }
    return PCAFitResult(model=model, scores=scores, metadata=metadata)


def persist_pca_result(
    result: PCAFitResult,
    artifact_dir: Path,
    feature_names: list[str] | tuple[str, ...],
    source_line_numbers: np.ndarray,
    input_reference: dict[str, Any],
) -> dict[str, Any]:
    """Persist PCA model, transformed rows, and provenance without overwriting."""
    artifact_dir = artifact_dir.resolve()
    if artifact_dir.exists():
        raise FileExistsError(f"PCA artifact directory already exists: {artifact_dir}")
    _validate_input_reference(input_reference)
    names = list(feature_names)
    if _json_sha256(names) != result.model.feature_names_sha256:
        raise ValueError("Feature names do not match the fitted PCA model.")
    if result.model.n_features_in != len(names):
        raise ValueError("Fitted PCA feature count does not match feature names.")
    _validate_scores(
        result.scores,
        int(result.metadata["input"]["rows"]),
        result.model.config.n_components,
    )
    _validate_source_line_numbers(source_line_numbers, result.scores.shape[0])
    if input_reference["matrix_sha256"] != result.metadata["input"]["sha256"]:
        raise ValueError("Input reference matrix hash does not match the fitted matrix.")
    if input_reference["feature_names_sha256"] != result.model.feature_names_sha256:
        raise ValueError("Input reference feature hash does not match the fitted model.")
    if input_reference["source_line_numbers_array_sha256"] != _numpy_array_sha256(
        source_line_numbers
    ):
        raise ValueError("Input reference source-line mapping does not match.")

    output_parent = artifact_dir.parent
    output_parent.mkdir(parents=True, exist_ok=True)
    stage_dir = Path(
        tempfile.mkdtemp(prefix=f".{artifact_dir.name}-", dir=output_parent)
    )
    try:
        model_path = stage_dir / "pca_model.joblib"
        scores_path = stage_dir / "pca_transformed_matrix.npy"
        feature_names_path = stage_dir / "pca_feature_names.json"
        source_lines_path = stage_dir / "source_line_numbers.npy"
        joblib.dump(result.model, model_path, compress=3)
        np.save(scores_path, result.scores, allow_pickle=False)
        _write_json(feature_names_path, names)
        np.save(source_lines_path, source_line_numbers, allow_pickle=False)
        metadata = {
            "artifact_format_version": _PCA_ARTIFACT_FORMAT_VERSION,
            "reducer": _PCA_REDUCER_NAME,
            **result.metadata,
            "input_reference": input_reference,
            "feature_names_sha256": result.model.feature_names_sha256,
            "source_line_numbers": {
                "rows": int(source_line_numbers.size),
                "array_sha256": _numpy_array_sha256(source_line_numbers),
                "file_sha256": _sha256_file(source_lines_path),
            },
            "artifacts": {
                "model_file_size_bytes": model_path.stat().st_size,
                "transformed_matrix_file_size_bytes": scores_path.stat().st_size,
                "feature_names_file_size_bytes": feature_names_path.stat().st_size,
                "source_line_numbers_file_size_bytes": source_lines_path.stat().st_size,
            },
        }
        _write_json(stage_dir / "metadata.json", metadata)
        manifest_files = (
            "pca_model.joblib",
            "pca_transformed_matrix.npy",
            "pca_feature_names.json",
            "source_line_numbers.npy",
            "metadata.json",
        )
        _write_json(
            stage_dir / "artifact_manifest.json",
            {
                "files": {
                    name: _sha256_file(stage_dir / name) for name in manifest_files
                }
            },
        )
        os.replace(stage_dir, artifact_dir)
    finally:
        if stage_dir.exists():
            shutil.rmtree(stage_dir)
    return verify_pca_artifact_directory(artifact_dir)


def fit_tfidf_reference(
    artifact_dir: Path = DEFAULT_PCA_ARTIFACT_DIR,
    tfidf_artifact_dir: Path = DEFAULT_TFIDF_ARTIFACT_DIR,
    config: PCAConfig = PCAConfig(),
) -> dict[str, Any]:
    """Fit and persist PCA for the canonical TF-IDF artifact."""
    tfidf_artifact_dir = tfidf_artifact_dir.resolve()
    source_metadata = verify_artifact_directory(tfidf_artifact_dir)
    matrix = load_npz(tfidf_artifact_dir / "tfidf_matrix.npz")
    if not isinstance(matrix, csr_matrix):
        raise ValueError("TF-IDF reference matrix is not CSR.")
    feature_names = _read_json_array(tfidf_artifact_dir / "feature_names.json")
    source_lines = np.load(
        tfidf_artifact_dir / "source_line_numbers.npy",
        allow_pickle=False,
    )
    input_reference = {
        "representation": "tfidf_reference",
        "artifact_dir": str(tfidf_artifact_dir),
        "artifact_manifest_sha256": _sha256_file(
            tfidf_artifact_dir / "artifact_manifest.json"
        ),
        "matrix_sha256": str(source_metadata["matrix"]["sha256"]),
        "feature_names_sha256": str(source_metadata["feature_names_sha256"]),
        "source_line_numbers_array_sha256": str(
            source_metadata["source_line_numbers_array_sha256"]
        ),
    }
    result = fit_transform_sparse(matrix, feature_names, config)
    return persist_pca_result(
        result,
        artifact_dir,
        feature_names,
        source_lines,
        input_reference,
    )


def fit_representation_comparison(
    *,
    n_components: int = 100,
    batch_size: int = 1_024,
    artifact_root: Path = DEFAULT_PCA_REPRESENTATION_ROOT,
) -> dict[str, dict[str, Any]]:
    """Fit PCA for each active sparse feature representation, preserving row order."""
    from log_cluster.features.feature_integration import (
        DEFAULT_INTEGRATION_ARTIFACT_DIR,
        verify_integration_artifacts,
    )

    tfidf_metadata = verify_artifact_directory(DEFAULT_TFIDF_ARTIFACT_DIR)
    integration_metadata = verify_integration_artifacts(
        DEFAULT_INTEGRATION_ARTIFACT_DIR
    )
    tfidf_manifest_path = DEFAULT_TFIDF_ARTIFACT_DIR / "artifact_manifest.json"
    integration_manifest_path = (
        DEFAULT_INTEGRATION_ARTIFACT_DIR / "artifact_manifest.json"
    )
    tfidf_manifest_sha256 = _sha256_file(tfidf_manifest_path)
    integration_manifest_sha256 = _sha256_file(integration_manifest_path)
    tfidf_source_lines = np.load(
        DEFAULT_TFIDF_ARTIFACT_DIR / "source_line_numbers.npy",
        allow_pickle=False,
    )
    integration_source_lines = np.load(
        DEFAULT_INTEGRATION_ARTIFACT_DIR / "source_line_numbers.npy",
        allow_pickle=False,
    )
    if not np.array_equal(tfidf_source_lines, integration_source_lines):
        raise ValueError("TF-IDF and integrated feature representations are misaligned.")

    sources: dict[str, tuple[Path, Path, Path, str, str, str]] = {}
    tfidf_matrix_path = DEFAULT_TFIDF_ARTIFACT_DIR / "tfidf_matrix.npz"
    tfidf_names_path = DEFAULT_TFIDF_ARTIFACT_DIR / "feature_names.json"
    sources["tfidf_reference"] = (
        tfidf_matrix_path,
        tfidf_names_path,
        DEFAULT_TFIDF_ARTIFACT_DIR / "source_line_numbers.npy",
        tfidf_manifest_sha256,
        str(tfidf_metadata["matrix"]["sha256"]),
        str(tfidf_metadata["feature_names_sha256"]),
    )
    integration_experiments = integration_metadata.get("experiments")
    persisted_experiments = integration_metadata.get("persisted_experiments")
    if not isinstance(integration_experiments, list) or not isinstance(
        persisted_experiments, list
    ):
        raise ValueError("Integration artifact metadata is missing its representations.")
    for name in (
        "tfidf_plus_categorical",
        "tfidf_plus_numeric",
        "tfidf_plus_combined",
    ):
        if name not in persisted_experiments:
            raise ValueError(f"Integrated representation is not persisted: {name}.")
        source_dir = DEFAULT_INTEGRATION_ARTIFACT_DIR / name
        source_meta = _read_json_object(source_dir / "metadata.json")
        source_matrix = source_meta.get("matrix")
        if not isinstance(source_matrix, dict):
            raise ValueError(f"Integrated matrix metadata is missing: {name}.")
        sources[name] = (
            source_dir / "matrix.npz",
            source_dir / "feature_names.json",
            DEFAULT_INTEGRATION_ARTIFACT_DIR / "source_line_numbers.npy",
            integration_manifest_sha256,
            str(source_matrix["sha256"]),
            str(source_meta["feature_names_sha256"]),
        )

    config = PCAConfig(n_components=n_components, batch_size=batch_size)
    results: dict[str, dict[str, Any]] = {}
    for name, (
        matrix_path,
        names_path,
        source_lines_path,
        manifest_sha256,
        expected_matrix_sha256,
        expected_names_sha256,
    ) in sources.items():
        matrix = load_npz(matrix_path)
        if not isinstance(matrix, csr_matrix):
            raise ValueError(f"Input representation is not CSR: {name}.")
        feature_names = _read_json_array(names_path)
        source_lines = np.load(source_lines_path, allow_pickle=False)
        if (
            _matrix_sha256(matrix) != expected_matrix_sha256
            or _json_sha256(feature_names) != expected_names_sha256
            or not np.array_equal(source_lines, tfidf_source_lines)
        ):
            raise ValueError(f"Input artifact identity or row order changed: {name}.")
        target_dir = artifact_root / name / f"{n_components}_components"
        input_reference = {
            "representation": name,
            "artifact_dir": str(
                DEFAULT_TFIDF_ARTIFACT_DIR
                if name == "tfidf_reference"
                else DEFAULT_INTEGRATION_ARTIFACT_DIR
            ),
            "artifact_manifest_sha256": manifest_sha256,
            "matrix_sha256": expected_matrix_sha256,
            "feature_names_sha256": expected_names_sha256,
            "source_line_numbers_array_sha256": _numpy_array_sha256(source_lines),
        }
        fitted = fit_transform_sparse(matrix, feature_names, config)
        results[name] = persist_pca_result(
            fitted,
            target_dir,
            feature_names,
            source_lines,
            input_reference,
        )
        del fitted, matrix

    if (
        _sha256_file(tfidf_manifest_path) != tfidf_manifest_sha256
        or _sha256_file(integration_manifest_path) != integration_manifest_sha256
    ):
        raise RuntimeError("A source feature artifact changed during PCA fitting.")
    return results


def load_pca_model(artifact_dir: Path) -> PCAModelBundle:
    """Verify then load only a versioned Incremental PCA model artifact."""
    verify_pca_artifact_directory(artifact_dir)
    model = joblib.load(artifact_dir / "pca_model.joblib")
    if not isinstance(model, PCAModelBundle):
        raise ValueError("Persisted artifact does not contain a PCAModelBundle.")
    return model


def verify_pca_artifact_directory(artifact_dir: Path) -> dict[str, Any]:
    """Verify PCA artifact identity, checksums, dimensions, and row mapping."""
    artifact_dir = artifact_dir.resolve()
    manifest = _read_json_object(artifact_dir / "artifact_manifest.json")
    metadata = _read_json_object(artifact_dir / "metadata.json")
    expected_files = {
        "pca_model.joblib",
        "pca_transformed_matrix.npy",
        "pca_feature_names.json",
        "source_line_numbers.npy",
        "metadata.json",
    }
    files = manifest.get("files")
    if not isinstance(files, dict) or set(files) != expected_files:
        raise ValueError("PCA manifest has missing or unexpected artifact entries.")
    for name, expected_hash in files.items():
        if (
            not isinstance(name, str)
            or Path(name).name != name
            or not isinstance(expected_hash, str)
        ):
            raise ValueError("PCA manifest contains an invalid entry.")
        if _sha256_file(artifact_dir / name) != expected_hash:
            raise ValueError(f"PCA artifact checksum mismatch: {name}.")
    if (
        metadata.get("artifact_format_version") != _PCA_ARTIFACT_FORMAT_VERSION
        or metadata.get("reducer") != _PCA_REDUCER_NAME
    ):
        raise ValueError("Artifact is not a supported Incremental PCA representation.")

    feature_names = _read_json_array(artifact_dir / "pca_feature_names.json")
    if (
        not all(isinstance(name, str) and name for name in feature_names)
        or len(set(feature_names)) != len(feature_names)
        or _json_sha256(feature_names) != metadata.get("feature_names_sha256")
    ):
        raise ValueError("Persisted PCA feature names are invalid or misaligned.")
    model = joblib.load(artifact_dir / "pca_model.joblib")
    if not isinstance(model, PCAModelBundle):
        raise ValueError("Persisted artifact does not contain a PCAModelBundle.")
    if (
        model.n_features_in != len(feature_names)
        or model.feature_names_sha256 != metadata.get("feature_names_sha256")
        or asdict(model.config) != metadata.get("configuration")
        or model.estimator.components_.shape
        != (model.config.n_components, len(feature_names))
    ):
        raise ValueError("Persisted PCA model does not match its metadata.")

    input_metadata = metadata.get("input")
    input_reference = metadata.get("input_reference")
    if not isinstance(input_metadata, dict) or not isinstance(input_reference, dict):
        raise ValueError("PCA metadata is missing input identity.")
    if (
        input_metadata.get("columns") != len(feature_names)
        or input_metadata.get("feature_names_sha256")
        != metadata.get("feature_names_sha256")
        or input_reference.get("matrix_sha256") != input_metadata.get("sha256")
        or input_reference.get("feature_names_sha256")
        != metadata.get("feature_names_sha256")
    ):
        raise ValueError("PCA input reference does not match the fitted model.")

    scores = np.load(
        artifact_dir / "pca_transformed_matrix.npy",
        mmap_mode="r",
        allow_pickle=False,
    )
    output_metadata = metadata.get("output")
    if not isinstance(output_metadata, dict) or (
        scores.ndim != 2
        or scores.shape
        != (input_metadata.get("rows"), model.config.n_components)
        or scores.shape[0] != output_metadata.get("rows")
        or scores.shape[1] != output_metadata.get("columns")
        or str(scores.dtype) != output_metadata.get("dtype")
        or scores.nbytes != output_metadata.get("storage_size_bytes")
        or _array_sha256(scores) != output_metadata.get("sha256")
    ):
        raise ValueError("Persisted PCA output does not match its metadata.")
    _validate_scores(scores, scores.shape[0], model.config.n_components)

    source_lines = np.load(
        artifact_dir / "source_line_numbers.npy",
        mmap_mode="r",
        allow_pickle=False,
    )
    source_metadata = metadata.get("source_line_numbers")
    if not isinstance(source_metadata, dict):
        raise ValueError("PCA metadata is missing source-line mapping details.")
    _validate_source_line_numbers(source_lines, scores.shape[0])
    if (
        _numpy_array_sha256(source_lines) != source_metadata.get("array_sha256")
        or source_metadata.get("array_sha256")
        != input_reference.get("source_line_numbers_array_sha256")
        or _sha256_file(artifact_dir / "source_line_numbers.npy")
        != source_metadata.get("file_sha256")
    ):
        raise ValueError("Persisted PCA source-line mapping is invalid.")

    variance = metadata.get("explained_variance")
    variance_ratio = metadata.get("explained_variance_ratio")
    cumulative = metadata.get("cumulative_explained_variance_ratio")
    if (
        not isinstance(variance, list)
        or not isinstance(variance_ratio, list)
        or not isinstance(cumulative, list)
        or len(variance) != model.config.n_components
        or len(variance_ratio) != model.config.n_components
        or len(cumulative) != model.config.n_components
        or not np.isfinite(variance).all()
        or not np.isfinite(variance_ratio).all()
        or not np.isfinite(cumulative).all()
    ):
        raise ValueError("PCA explained-variance metadata is invalid.")
    return metadata


def _validate_input(
    matrix: csr_matrix,
    feature_names: list[str] | tuple[str, ...],
    *,
    require_signal: bool = True,
) -> None:
    if not isinstance(matrix, csr_matrix):
        raise TypeError("IncrementalPCA input must be a scipy.sparse.csr_matrix.")
    rows, columns = matrix.shape
    if rows < 1 or columns < 1 or (require_signal and matrix.nnz < 1):
        raise ValueError("IncrementalPCA input matrix must be nonempty.")
    if not matrix.has_canonical_format or not matrix.has_sorted_indices:
        raise ValueError("CSR input must have sorted indices and canonical format.")
    if not np.issubdtype(matrix.dtype, np.number) or np.iscomplexobj(matrix.data):
        raise TypeError("CSR input must contain real numeric values.")
    if not np.isfinite(matrix.data).all() or (
        require_signal and not np.any(matrix.data != 0)
    ):
        raise ValueError("CSR input must contain finite, nonzero values.")
    if len(feature_names) != columns:
        raise ValueError(
            f"Received {len(feature_names)} feature names for {columns} columns."
        )
    if not all(isinstance(name, str) and name for name in feature_names):
        raise ValueError("Feature names must be nonempty strings.")
    if len(set(feature_names)) != len(feature_names):
        raise ValueError("Feature names must be unique.")


def _validate_config(config: PCAConfig, shape: tuple[int, int]) -> None:
    if not isinstance(config, PCAConfig):
        raise TypeError("config must be a PCAConfig.")
    for name, value in (
        ("n_components", config.n_components),
        ("batch_size", config.batch_size),
    ):
        if not isinstance(value, int) or isinstance(value, bool):
            raise ValueError(f"{name} must be an integer.")
    if not 1 <= config.n_components <= min(shape):
        raise ValueError(
            "n_components must be positive and no greater than the input dimensions."
        )
    if config.batch_size < config.n_components:
        raise ValueError("batch_size must be at least n_components.")
    if config.data_order != "source_row":
        raise ValueError("Only deterministic source-row order is supported.")


def _batch_ranges(rows: int, config: PCAConfig) -> list[tuple[int, int]]:
    boundaries = list(range(0, rows, config.batch_size)) + [rows]
    if (
        len(boundaries) > 2
        and boundaries[-1] - boundaries[-2] < config.n_components
    ):
        boundaries.pop(-2)
    ranges = list(zip(boundaries[:-1], boundaries[1:], strict=True))
    if any(end - start < config.n_components for start, end in ranges):
        raise ValueError(
            "The input has insufficient rows for IncrementalPCA batch fitting."
        )
    return ranges


def _dense_batch(matrix: csr_matrix, start: int, end: int) -> np.ndarray:
    return np.asarray(
        matrix[start:end].astype(np.float64, copy=False).toarray(),
        dtype=np.float64,
    )


def _transform_in_batches(
    matrix: csr_matrix,
    estimator: IncrementalPCA,
    config: PCAConfig,
) -> np.ndarray:
    scores = np.empty(
        (matrix.shape[0], config.n_components),
        dtype=np.float32,
    )
    for start in range(0, matrix.shape[0], config.batch_size):
        end = min(start + config.batch_size, matrix.shape[0])
        dense_batch = _dense_batch(matrix, start, end)
        scores[start:end] = estimator.transform(dense_batch)
    return scores


def _validate_scores(scores: np.ndarray, rows: int, columns: int) -> None:
    if not isinstance(scores, np.ndarray) or scores.shape != (rows, columns):
        raise ValueError("IncrementalPCA returned an unexpected output shape.")
    for start in range(0, rows, 8_192):
        if not np.isfinite(scores[start : start + 8_192]).all():
            raise ValueError("IncrementalPCA output contains non-finite values.")


def _validate_source_line_numbers(source_lines: np.ndarray, rows: int) -> None:
    if (
        source_lines.ndim != 1
        or source_lines.size != rows
        or source_lines.dtype.kind not in ("i", "u")
        or source_lines.size == 0
        or source_lines[0] < 1
        or np.any(np.diff(source_lines) <= 0)
    ):
        raise ValueError("Source-line mapping must be aligned, unique, and increasing.")


def _validate_input_reference(input_reference: dict[str, Any]) -> None:
    required = (
        "representation",
        "artifact_dir",
        "artifact_manifest_sha256",
        "matrix_sha256",
        "feature_names_sha256",
        "source_line_numbers_array_sha256",
    )
    if any(not isinstance(input_reference.get(name), str) for name in required):
        raise ValueError("Input reference is missing required artifact identities.")


def _memory_metadata(
    before: dict[str, int] | None,
    after: dict[str, int] | None,
    peak_dense_batch_bytes: int,
) -> dict[str, int | bool | None]:
    after_peak = after.get("peak_working_set_bytes") if after else None
    current_before = before.get("working_set_bytes") if before else None
    increase = (
        max(0, int(after_peak) - int(current_before))
        if after_peak is not None and current_before is not None
        else None
    )
    return {
        "process_memory_measured": after_peak is not None,
        "process_peak_working_set_bytes": after_peak,
        "process_working_set_before_bytes": current_before,
        "process_peak_increase_bytes": increase,
        "peak_dense_batch_bytes": peak_dense_batch_bytes,
    }


def _process_memory_snapshot() -> dict[str, int] | None:
    if os.name == "nt":
        class _ProcessMemoryCounters(ctypes.Structure):
            _fields_ = [
                ("cb", ctypes.c_ulong),
                ("PageFaultCount", ctypes.c_ulong),
                ("PeakWorkingSetSize", ctypes.c_size_t),
                ("WorkingSetSize", ctypes.c_size_t),
                ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                ("PagefileUsage", ctypes.c_size_t),
                ("PeakPagefileUsage", ctypes.c_size_t),
            ]

        counters = _ProcessMemoryCounters()
        counters.cb = ctypes.sizeof(_ProcessMemoryCounters)
        kernel32 = ctypes.windll.kernel32
        psapi = ctypes.windll.psapi
        kernel32.GetCurrentProcess.restype = ctypes.c_void_p
        psapi.GetProcessMemoryInfo.argtypes = (
            ctypes.c_void_p,
            ctypes.POINTER(_ProcessMemoryCounters),
            ctypes.c_ulong,
        )
        psapi.GetProcessMemoryInfo.restype = ctypes.c_int
        process = kernel32.GetCurrentProcess()
        success = psapi.GetProcessMemoryInfo(
            process,
            ctypes.byref(counters),
            counters.cb,
        )
        if success:
            return {
                "working_set_bytes": int(counters.WorkingSetSize),
                "peak_working_set_bytes": int(counters.PeakWorkingSetSize),
            }
        return None
    try:
        resource_module = importlib.import_module("resource")
        getrusage = getattr(resource_module, "getrusage", None)
        rusage_self = getattr(resource_module, "RUSAGE_SELF", None)
        if not callable(getrusage) or rusage_self is None:
            return None
        usage = getrusage(rusage_self)
        peak = int(usage.ru_maxrss)
        if platform.system() != "Darwin":
            peak *= 1_024
        return {"working_set_bytes": peak, "peak_working_set_bytes": peak}
    except (ImportError, OSError, ValueError):
        return None


def _array_sha256(values: np.ndarray) -> str:
    digest = hashlib.sha256()
    digest.update(b"numpy-array-v1\0")
    digest.update(str(values.dtype).encode("ascii"))
    digest.update(np.asarray(values.shape, dtype="<i8").tobytes())
    chunk_rows = max(1, min(values.shape[0], 8_192))
    for start in range(0, values.shape[0], chunk_rows):
        digest.update(np.asarray(values[start : start + chunk_rows]).tobytes(order="C"))
    return digest.hexdigest()


def _csr_storage_size(matrix: csr_matrix) -> int:
    return int(matrix.data.nbytes + matrix.indices.nbytes + matrix.indptr.nbytes)
