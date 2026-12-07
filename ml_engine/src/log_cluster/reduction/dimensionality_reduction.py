"""Sparse-input Truncated SVD for reproducible feature representations."""

import hashlib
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
from sklearn.decomposition import TruncatedSVD  # type: ignore[import-untyped]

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

DEFAULT_SVD_ARTIFACT_DIR = (
    PROJECT_ROOT
    / "storage"
    / "artifacts"
    / "svd_hdfs_v1"
    / "tfidf_reference_100_components"
)


@dataclass(frozen=True, slots=True)
class SVDConfig:
    """Explicit, versioned parameters for the randomized SVD fit."""

    n_components: int = 100
    random_state: int = 42
    algorithm: str = "randomized"
    n_iter: int = 7
    n_oversamples: int = 10
    power_iteration_normalizer: str = "QR"
    tol: float = 0.0


@dataclass(slots=True)
class SVDModelBundle:
    """Fitted reducer plus the feature-order identity required for transforms."""

    estimator: TruncatedSVD
    config: SVDConfig
    feature_names_sha256: str
    n_features_in: int

    def transform(
        self,
        matrix: csr_matrix,
        feature_names: list[str] | tuple[str, ...],
    ) -> np.ndarray:
        """Transform CSR rows only when columns match the fitted feature order."""
        _validate_input(matrix, feature_names, require_signal=False)
        if matrix.shape[1] != self.n_features_in:
            raise ValueError(
                f"Input has {matrix.shape[1]} columns; expected {self.n_features_in}."
            )
        if _json_sha256(list(feature_names)) != self.feature_names_sha256:
            raise ValueError("Input feature names or column ordering do not match the fit.")
        scores = np.asarray(self.estimator.transform(matrix))
        _validate_scores(scores, matrix.shape[0], self.config.n_components)
        return scores


@dataclass(slots=True)
class SVDFitResult:
    """Reducer, dense scores, and measurements from one sparse-input fit."""

    model: SVDModelBundle
    scores: np.ndarray
    metadata: dict[str, Any]


def fit_transform_sparse(
    matrix: csr_matrix,
    feature_names: list[str] | tuple[str, ...],
    config: SVDConfig = SVDConfig(),
) -> SVDFitResult:
    """Fit TruncatedSVD on CSR input and return dense component scores.

    The source matrix is validated and hashed before and after fitting to
    detect mutation. It is never converted to a dense array.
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

    estimator = TruncatedSVD(
        algorithm=config.algorithm,
        n_components=config.n_components,
        n_iter=config.n_iter,
        n_oversamples=config.n_oversamples,
        power_iteration_normalizer=config.power_iteration_normalizer,
        random_state=config.random_state,
        tol=config.tol,
    )
    fit_started = time.perf_counter()
    estimator.fit(matrix)
    fit_seconds = time.perf_counter() - fit_started

    transform_started = time.perf_counter()
    scores = np.asarray(estimator.transform(matrix))
    transform_seconds = time.perf_counter() - transform_started
    _validate_scores(scores, matrix.shape[0], config.n_components)
    if _matrix_sha256(matrix) != input_matrix_sha256:
        raise RuntimeError("TruncatedSVD modified its input CSR matrix.")

    explained_variance = [float(value) for value in estimator.explained_variance_]
    explained_variance_ratio = [
        float(value) for value in estimator.explained_variance_ratio_
    ]
    cumulative_explained_variance_ratio = np.cumsum(
        np.asarray(explained_variance_ratio, dtype=np.float64)
    ).tolist()
    model = SVDModelBundle(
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
        "explained_variance": explained_variance,
        "explained_variance_ratio": explained_variance_ratio,
        "cumulative_explained_variance_ratio": [
            float(value) for value in cumulative_explained_variance_ratio
        ],
        "fit_seconds": fit_seconds,
        "transform_seconds": transform_seconds,
        "runtime": {
            "python": platform.python_version(),
            "scikit_learn": sklearn.__version__,
            "numpy": np.__version__,
            "scipy": scipy.__version__,
        },
        "peak_memory": None,
    }
    return SVDFitResult(model=model, scores=scores, metadata=metadata)


def persist_svd_result(
    result: SVDFitResult,
    artifact_dir: Path,
    feature_names: list[str] | tuple[str, ...],
    source_line_numbers: np.ndarray,
    input_reference: dict[str, Any],
) -> dict[str, Any]:
    """Persist an SVD result atomically without replacing an existing artifact."""
    artifact_dir = artifact_dir.resolve()
    if artifact_dir.exists():
        raise FileExistsError(f"SVD artifact directory already exists: {artifact_dir}")
    _validate_input_reference(input_reference)
    names = list(feature_names)
    if _json_sha256(names) != result.model.feature_names_sha256:
        raise ValueError("Feature names do not match the fitted SVD model.")
    if result.model.n_features_in != len(names):
        raise ValueError("Fitted SVD feature count does not match feature names.")
    _validate_scores(
        result.scores,
        int(result.metadata["input"]["rows"]),
        result.model.config.n_components,
    )
    if source_line_numbers.ndim != 1 or source_line_numbers.size != result.scores.shape[0]:
        raise ValueError("Source-line mapping does not align with SVD output rows.")
    if (
        source_line_numbers.dtype.kind not in ("i", "u")
        or source_line_numbers.size == 0
        or source_line_numbers[0] < 1
        or np.any(np.diff(source_line_numbers) <= 0)
    ):
        raise ValueError("Source-line mapping must be strictly increasing positive integers.")
    if result.metadata["input"]["rows"] != source_line_numbers.size:
        raise ValueError("Input rows and source-line mapping length do not match.")
    if input_reference["matrix_sha256"] != result.metadata["input"]["sha256"]:
        raise ValueError("Input reference matrix hash does not match the fitted matrix.")
    if (
        input_reference["feature_names_sha256"]
        != result.model.feature_names_sha256
    ):
        raise ValueError("Input reference feature hash does not match the fitted model.")
    if (
        input_reference["source_line_numbers_array_sha256"]
        != _numpy_array_sha256(source_line_numbers)
    ):
        raise ValueError("Input reference source-line mapping does not match.")
    if (
        input_reference.get("record_count") is not None
        and input_reference["record_count"] != source_line_numbers.size
    ):
        raise ValueError("Input reference record count does not match source rows.")

    output_parent = artifact_dir.parent
    output_parent.mkdir(parents=True, exist_ok=True)
    stage_dir = Path(
        tempfile.mkdtemp(prefix=f".{artifact_dir.name}-", dir=output_parent)
    )
    try:
        model_path = stage_dir / "svd_model.joblib"
        scores_path = stage_dir / "transformed_matrix.npy"
        feature_names_path = stage_dir / "feature_names.json"
        source_lines_path = stage_dir / "source_line_numbers.npy"
        joblib.dump(result.model, model_path, compress=3)
        np.save(scores_path, result.scores, allow_pickle=False)
        _write_json(feature_names_path, names)
        np.save(source_lines_path, source_line_numbers, allow_pickle=False)

        metadata = {
            "artifact_format_version": 1,
            "reducer": "sklearn.decomposition.TruncatedSVD",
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
        metadata_path = stage_dir / "metadata.json"
        _write_json(metadata_path, metadata)
        manifest_files = (
            "svd_model.joblib",
            "transformed_matrix.npy",
            "feature_names.json",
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

    return verify_svd_artifact_directory(artifact_dir)


def fit_tfidf_reference(
    artifact_dir: Path = DEFAULT_SVD_ARTIFACT_DIR,
    tfidf_artifact_dir: Path = DEFAULT_TFIDF_ARTIFACT_DIR,
    config: SVDConfig = SVDConfig(),
) -> dict[str, Any]:
    """Fit and persist the approved initial SVD check on the TF-IDF reference."""
    artifact_dir = artifact_dir.resolve()
    tfidf_artifact_dir = tfidf_artifact_dir.resolve()
    if artifact_dir.exists():
        raise FileExistsError(f"SVD artifact directory already exists: {artifact_dir}")

    tfidf_metadata = verify_artifact_directory(tfidf_artifact_dir)
    tfidf_manifest_path = tfidf_artifact_dir / "artifact_manifest.json"
    tfidf_manifest = _read_json_object(tfidf_manifest_path)
    manifest_entries = tfidf_manifest.get("files")
    if not isinstance(manifest_entries, dict):
        raise ValueError("TF-IDF artifact manifest is missing its files mapping.")
    before_manifest_files = _snapshot_manifest_files(
        tfidf_artifact_dir,
        manifest_entries,
    )
    before_manifest_sha256 = _sha256_file(tfidf_manifest_path)

    matrix = load_npz(tfidf_artifact_dir / "tfidf_matrix.npz")
    if not isinstance(matrix, csr_matrix):
        raise ValueError("TF-IDF reference matrix is not CSR.")
    feature_names = _read_json_array(tfidf_artifact_dir / "feature_names.json")
    source_line_numbers = np.load(
        tfidf_artifact_dir / "source_line_numbers.npy",
        allow_pickle=False,
    )
    input_matrix_metadata = tfidf_metadata.get("matrix")
    dataset_metadata = tfidf_metadata.get("dataset")
    if not isinstance(input_matrix_metadata, dict) or not isinstance(
        dataset_metadata, dict
    ):
        raise ValueError("TF-IDF metadata is missing matrix or dataset identity.")
    if input_matrix_metadata.get("sha256") != _matrix_sha256(matrix):
        raise ValueError("TF-IDF matrix content does not match its metadata.")
    if source_line_numbers.size != matrix.shape[0]:
        raise ValueError("TF-IDF source-line mapping does not align with its rows.")

    dataset_path = Path(str(dataset_metadata.get("path", "")))
    if not dataset_path.is_file():
        raise FileNotFoundError(f"Processed dataset is missing: {dataset_path}")
    dataset_sha256_before = _sha256_file(dataset_path)
    if dataset_sha256_before != dataset_metadata.get("sha256"):
        raise ValueError("Processed dataset content does not match TF-IDF metadata.")

    result = fit_transform_sparse(matrix, feature_names, config)
    if _sha256_file(dataset_path) != dataset_sha256_before:
        raise RuntimeError("Processed dataset changed during the SVD experiment.")
    if _snapshot_manifest_files(tfidf_artifact_dir, manifest_entries) != (
        before_manifest_files
    ):
        raise RuntimeError("A TF-IDF artifact changed during the SVD experiment.")
    if _sha256_file(tfidf_manifest_path) != before_manifest_sha256:
        raise RuntimeError("The TF-IDF artifact manifest changed during the SVD experiment.")

    input_reference = {
        "artifact_dir": str(tfidf_artifact_dir),
        "artifact_manifest_file": "artifact_manifest.json",
        "artifact_manifest_sha256": before_manifest_sha256,
        "matrix_file": "tfidf_matrix.npz",
        "matrix_file_sha256": before_manifest_files["tfidf_matrix.npz"],
        "matrix_sha256": input_matrix_metadata["sha256"],
        "feature_names_file": "feature_names.json",
        "feature_names_file_sha256": before_manifest_files["feature_names.json"],
        "feature_names_sha256": tfidf_metadata.get("feature_names_sha256"),
        "source_line_numbers_file": "source_line_numbers.npy",
        "source_line_numbers_file_sha256": before_manifest_files[
            "source_line_numbers.npy"
        ],
        "source_line_numbers_array_sha256": tfidf_metadata.get(
            "source_line_numbers_array_sha256"
        ),
        "source_line_numbers_stream_sha256": dataset_metadata.get(
            "source_line_numbers_sha256"
        ),
        "dataset_sha256": dataset_metadata.get("sha256"),
        "sample_sha256": dataset_metadata.get("sample_sha256"),
        "record_count": dataset_metadata.get("record_count"),
        "schema_version": dataset_metadata.get("schema_version"),
    }
    return persist_svd_result(
        result,
        artifact_dir,
        feature_names,
        source_line_numbers,
        input_reference,
    )


def load_svd_model(artifact_dir: Path) -> SVDModelBundle:
    """Verify an SVD artifact directory and load its trusted fitted model."""
    verify_svd_artifact_directory(artifact_dir)
    model = joblib.load(artifact_dir / "svd_model.joblib")
    if not isinstance(model, SVDModelBundle):
        raise ValueError("Persisted artifact does not contain an SVDModelBundle.")
    return model


def verify_svd_artifact_directory(artifact_dir: Path) -> dict[str, Any]:
    """Verify checksums, model configuration, output shape, and row alignment."""
    artifact_dir = artifact_dir.resolve()
    manifest = _read_json_object(artifact_dir / "artifact_manifest.json")
    metadata = _read_json_object(artifact_dir / "metadata.json")
    files = manifest.get("files")
    required_files = {
        "svd_model.joblib",
        "transformed_matrix.npy",
        "feature_names.json",
        "source_line_numbers.npy",
        "metadata.json",
    }
    if not isinstance(files, dict) or not required_files.issubset(files):
        raise ValueError("SVD manifest is missing required artifact checksums.")
    for name, expected_hash in files.items():
        if (
            not isinstance(name, str)
            or Path(name).name != name
            or not isinstance(expected_hash, str)
        ):
            raise ValueError("SVD manifest contains an invalid entry.")
        if _sha256_file(artifact_dir / name) != expected_hash:
            raise ValueError(f"SVD artifact checksum mismatch: {name}.")

    if metadata.get("artifact_format_version") != 1:
        raise ValueError("Unsupported SVD artifact format version.")
    feature_names = _read_json_array(artifact_dir / "feature_names.json")
    if (
        not all(isinstance(name, str) for name in feature_names)
        or len(set(feature_names)) != len(feature_names)
        or _json_sha256(feature_names) != metadata.get("feature_names_sha256")
    ):
        raise ValueError("Persisted SVD feature names are invalid or misaligned.")
    model = joblib.load(artifact_dir / "svd_model.joblib")
    if not isinstance(model, SVDModelBundle):
        raise ValueError("Persisted artifact does not contain an SVDModelBundle.")
    if (
        model.n_features_in != len(feature_names)
        or model.feature_names_sha256 != metadata.get("feature_names_sha256")
        or asdict(model.config) != metadata.get("configuration")
        or model.estimator.components_.shape
        != (model.config.n_components, len(feature_names))
    ):
        raise ValueError("Persisted SVD model does not match its metadata.")
    input_metadata = metadata.get("input")
    input_reference = metadata.get("input_reference")
    if not isinstance(input_metadata, dict) or not isinstance(input_reference, dict):
        raise ValueError("SVD metadata is missing input identity.")
    if (
        input_metadata.get("columns") != len(feature_names)
        or input_metadata.get("feature_names_sha256")
        != metadata.get("feature_names_sha256")
        or input_reference.get("matrix_sha256") != input_metadata.get("sha256")
        or input_reference.get("feature_names_sha256")
        != metadata.get("feature_names_sha256")
    ):
        raise ValueError("SVD input reference does not match the fitted model.")

    scores = np.load(
        artifact_dir / "transformed_matrix.npy",
        mmap_mode="r",
        allow_pickle=False,
    )
    output_metadata = metadata.get("output")
    if not isinstance(output_metadata, dict):
        raise ValueError("SVD metadata is missing output details.")
    if (
        scores.ndim != 2
        or scores.shape
        != (input_metadata.get("rows"), model.config.n_components)
        or scores.shape[0] != output_metadata.get("rows")
        or str(scores.dtype) != output_metadata.get("dtype")
        or scores.nbytes != output_metadata.get("storage_size_bytes")
        or _array_sha256(scores) != output_metadata.get("sha256")
    ):
        raise ValueError("Persisted SVD output does not match its metadata.")
    _validate_scores(scores, scores.shape[0], model.config.n_components)

    source_line_numbers = np.load(
        artifact_dir / "source_line_numbers.npy",
        mmap_mode="r",
        allow_pickle=False,
    )
    source_metadata = metadata.get("source_line_numbers")
    if not isinstance(source_metadata, dict):
        raise ValueError("SVD metadata is missing source-line mapping details.")
    if (
        source_line_numbers.ndim != 1
        or source_line_numbers.size != scores.shape[0]
        or source_line_numbers.dtype.kind not in ("i", "u")
        or source_line_numbers.size == 0
        or source_line_numbers[0] < 1
        or np.any(np.diff(source_line_numbers) <= 0)
        or _numpy_array_sha256(source_line_numbers)
        != source_metadata.get("array_sha256")
        or source_metadata.get("array_sha256")
        != input_reference.get("source_line_numbers_array_sha256")
        or _sha256_file(artifact_dir / "source_line_numbers.npy")
        != source_metadata.get("file_sha256")
    ):
        raise ValueError("Persisted SVD source-line mapping is invalid.")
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
        raise ValueError("SVD explained-variance metadata is invalid.")
    return metadata


def _validate_input(
    matrix: csr_matrix,
    feature_names: list[str] | tuple[str, ...],
    *,
    require_signal: bool = True,
) -> None:
    if not isinstance(matrix, csr_matrix):
        raise TypeError("TruncatedSVD input must be a scipy.sparse.csr_matrix.")
    rows, columns = matrix.shape
    if rows < 1 or columns < 1 or (require_signal and matrix.nnz < 1):
        raise ValueError("TruncatedSVD input matrix must be nonempty.")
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


def _validate_config(config: SVDConfig, shape: tuple[int, int]) -> None:
    for name, value in (
        ("n_components", config.n_components),
        ("random_state", config.random_state),
        ("n_iter", config.n_iter),
        ("n_oversamples", config.n_oversamples),
    ):
        if not isinstance(value, int) or isinstance(value, bool):
            raise ValueError(f"{name} must be an integer.")
    if config.n_components < 1 or config.n_components >= min(shape):
        raise ValueError(
            "n_components must be positive and less than both input dimensions."
        )
    if config.random_state < 0 or config.random_state > 2**32 - 1:
        raise ValueError("random_state must be between 0 and 2**32 - 1.")
    if config.algorithm != "randomized":
        raise ValueError("Only the planned randomized TruncatedSVD algorithm is supported.")
    if config.n_iter < 1 or config.n_oversamples < 1:
        raise ValueError("n_iter and n_oversamples must be positive.")
    if config.power_iteration_normalizer not in ("auto", "QR", "LU", "none"):
        raise ValueError("Unsupported power_iteration_normalizer.")
    if (
        not isinstance(config.tol, (int, float))
        or isinstance(config.tol, bool)
        or not np.isfinite(config.tol)
        or config.tol < 0
    ):
        raise ValueError("tol must be a finite nonnegative number.")


def _validate_scores(scores: np.ndarray, rows: int, columns: int) -> None:
    if not isinstance(scores, np.ndarray) or scores.shape != (rows, columns):
        raise ValueError("TruncatedSVD returned an unexpected output shape.")
    chunk_rows = max(1, min(rows, 8192))
    for start in range(0, rows, chunk_rows):
        if not np.isfinite(scores[start : start + chunk_rows]).all():
            raise ValueError("TruncatedSVD output contains non-finite values.")


def _validate_input_reference(input_reference: dict[str, Any]) -> None:
    required = (
        "artifact_dir",
        "artifact_manifest_sha256",
        "matrix_sha256",
        "feature_names_sha256",
        "source_line_numbers_array_sha256",
    )
    if any(not isinstance(input_reference.get(name), str) for name in required):
        raise ValueError("Input reference is missing required artifact identities.")


def _snapshot_manifest_files(
    artifact_dir: Path,
    manifest_entries: dict[str, Any],
) -> dict[str, str]:
    snapshot: dict[str, str] = {}
    for name, expected_hash in manifest_entries.items():
        if not isinstance(name, str) or Path(name).name != name:
            raise ValueError("TF-IDF manifest contains an invalid file path.")
        actual_hash = _sha256_file(artifact_dir / name)
        if not isinstance(expected_hash, str) or actual_hash != expected_hash:
            raise ValueError(f"TF-IDF artifact checksum mismatch: {name}.")
        snapshot[name] = actual_hash
    return snapshot


def _array_sha256(values: np.ndarray) -> str:
    digest = hashlib.sha256()
    digest.update(b"numpy-array-v1\0")
    digest.update(str(values.dtype).encode("ascii"))
    digest.update(np.asarray(values.shape, dtype="<i8").tobytes())
    chunk_rows = max(1, min(values.shape[0], 8192))
    for start in range(0, values.shape[0], chunk_rows):
        digest.update(np.asarray(values[start : start + chunk_rows]).tobytes(order="C"))
    return digest.hexdigest()


def _csr_storage_size(matrix: csr_matrix) -> int:
    return int(matrix.data.nbytes + matrix.indices.nbytes + matrix.indptr.nbytes)
