"""Reproducible sparse TF-IDF vectorization for processed HDFS v1 messages."""

import hashlib
import json
import os
import platform
import shutil
import tempfile
import time
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

import joblib  # type: ignore[import-untyped]
import numpy as np
import scipy  # type: ignore[import-untyped]
import sklearn  # type: ignore[import-untyped]
from scipy.sparse import csr_matrix, load_npz, save_npz  # type: ignore[import-untyped]
from sklearn.feature_extraction.text import TfidfVectorizer  # type: ignore[import-untyped]

from log_cluster.config.paths import (
    DEFAULT_FINAL_DATASET_METADATA_PATH,
    DEFAULT_FINAL_DATASET_PATH,
    PROJECT_ROOT,
)
from log_cluster.features.extraction import FEATURE_SCHEMA_VERSION
from log_cluster.features.tokenization import TOKENIZER_VERSION, tokenize_normalized_message

DEFAULT_TFIDF_ARTIFACT_DIR = PROJECT_ROOT / "storage" / "artifacts" / "tfidf_hdfs_v1"


@dataclass(frozen=True, slots=True)
class TfidfConfig:
    """Explicit parameters for one deterministic TF-IDF fit."""

    ngram_range: tuple[int, int] = (1, 2)
    min_df: int | float = 2
    max_df: int | float = 1.0
    max_features: int | None = None


@dataclass(frozen=True, slots=True)
class ExperimentMetrics:
    """Comparable sparse-matrix and artifact measurements for one fit."""

    config: TfidfConfig
    fit_seconds: float
    vocabulary_size: int
    rows: int
    columns: int
    nonzero_elements: int
    sparsity_percent: float
    density: float
    csr_storage_size_bytes: int
    compressed_matrix_size_bytes: int
    vectorizer_artifact_size_bytes: int
    vocabulary_sha256: str
    matrix_sha256: str


@dataclass(slots=True)
class _DatasetStream:
    """Facts collected while one processed JSONL pass is consumed."""

    expected_record_count: int
    source_line_numbers: np.ndarray
    record_count: int = 0
    empty_message_count: int = 0


@dataclass(frozen=True, slots=True)
class _DatasetIdentity:
    dataset_sha256: str
    record_count: int
    schema_version: str
    sample_sha256: str
    sample_record_count: int
    source_line_numbers_sha256: str
    sampling_algorithm: str
    random_seed: int


def build_tfidf_vectorizer(config: TfidfConfig = TfidfConfig()) -> TfidfVectorizer:
    """Build a vectorizer using the project tokenizer without sklearn retokenizing."""
    _validate_config(config)
    return TfidfVectorizer(
        analyzer="word",
        binary=False,
        dtype=np.float32,
        input="content",
        lowercase=False,
        max_df=config.max_df,
        max_features=config.max_features,
        min_df=config.min_df,
        ngram_range=config.ngram_range,
        norm="l2",
        preprocessor=None,
        smooth_idf=True,
        stop_words=None,
        strip_accents=None,
        sublinear_tf=False,
        token_pattern=None,
        tokenizer=tokenize_normalized_message,
        use_idf=True,
    )


def fit_transform_messages(
    messages: Iterable[str],
    config: TfidfConfig = TfidfConfig(),
) -> tuple[TfidfVectorizer, csr_matrix]:
    """Fit on message strings and return the vectorizer and sparse CSR matrix."""
    vectorizer = build_tfidf_vectorizer(config)
    matrix = vectorizer.fit_transform(_validated_messages(messages)).tocsr()
    matrix.sort_indices()
    return vectorizer, matrix


def transform_messages(
    vectorizer: TfidfVectorizer,
    messages: Iterable[str],
) -> csr_matrix:
    """Transform future message batches with a previously fitted vectorizer."""
    matrix = vectorizer.transform(_validated_messages(messages)).tocsr()
    matrix.sort_indices()
    return matrix


def save_vectorizer(vectorizer: TfidfVectorizer, path: Path) -> None:
    """Persist a fitted vectorizer for trusted, later transform-only use."""
    if not hasattr(vectorizer, "vocabulary_"):
        raise ValueError("Cannot persist an unfitted TF-IDF vectorizer.")
    path.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(vectorizer, path, compress=3)


def load_vectorizer(path: Path) -> TfidfVectorizer:
    """Load a trusted fitted vectorizer artifact."""
    vectorizer = joblib.load(path)
    if not isinstance(vectorizer, TfidfVectorizer) or not hasattr(
        vectorizer, "vocabulary_"
    ):
        raise ValueError("The artifact is not a fitted TfidfVectorizer.")
    return vectorizer


def measure_processed_dataset(
    dataset_path: Path = DEFAULT_FINAL_DATASET_PATH,
    metadata_path: Path = DEFAULT_FINAL_DATASET_METADATA_PATH,
    config: TfidfConfig = TfidfConfig(),
) -> ExperimentMetrics:
    """Fit and measure one configuration without retaining its output artifacts."""
    dataset_path = dataset_path.resolve()
    identity = _load_dataset_identity(metadata_path)
    stream = _new_dataset_stream(identity.record_count)
    started = time.perf_counter()
    vectorizer, matrix = fit_transform_messages(
        _iter_processed_messages(dataset_path, identity, stream),
        config,
    )
    fit_seconds = time.perf_counter() - started
    _verify_dataset_unchanged(dataset_path, identity)
    metrics = _matrix_metrics(config, fit_seconds, vectorizer, matrix)

    with tempfile.TemporaryDirectory(prefix="tfidf-measure-") as temp_name:
        temp_dir = Path(temp_name)
        matrix_path = temp_dir / "matrix.npz"
        vectorizer_path = temp_dir / "vectorizer.joblib"
        save_npz(matrix_path, matrix, compressed=True)
        save_vectorizer(vectorizer, vectorizer_path)
        metrics = replace(
            metrics,
            compressed_matrix_size_bytes=matrix_path.stat().st_size,
            vectorizer_artifact_size_bytes=vectorizer_path.stat().st_size,
        )
    return metrics


def fit_processed_dataset(
    dataset_path: Path = DEFAULT_FINAL_DATASET_PATH,
    artifact_dir: Path = DEFAULT_TFIDF_ARTIFACT_DIR,
    metadata_path: Path = DEFAULT_FINAL_DATASET_METADATA_PATH,
    config: TfidfConfig = TfidfConfig(),
) -> dict[str, Any]:
    """Fit on the validated processed sample and atomically persist sparse artifacts."""
    dataset_path = dataset_path.resolve()
    artifact_dir = artifact_dir.resolve()
    identity = _load_dataset_identity(metadata_path)
    stream = _new_dataset_stream(identity.record_count)
    started = time.perf_counter()
    vectorizer, matrix = fit_transform_messages(
        _iter_processed_messages(dataset_path, identity, stream),
        config,
    )
    fit_seconds = time.perf_counter() - started
    _verify_dataset_unchanged(dataset_path, identity)

    output_parent = artifact_dir.parent
    output_parent.mkdir(parents=True, exist_ok=True)
    if artifact_dir.exists():
        raise FileExistsError(f"TF-IDF artifact directory already exists: {artifact_dir}")
    stage_dir = Path(
        tempfile.mkdtemp(prefix=f".{artifact_dir.name}-", dir=output_parent)
    )
    try:
        feature_names = vectorizer.get_feature_names_out().tolist()
        vocabulary = vectorizer.vocabulary_
        matrix_path = stage_dir / "tfidf_matrix.npz"
        save_npz(matrix_path, matrix, compressed=True)
        save_vectorizer(vectorizer, stage_dir / "vectorizer.joblib")
        _write_json(stage_dir / "vocabulary.json", vocabulary)
        _write_json(stage_dir / "feature_names.json", feature_names)
        np.save(
            stage_dir / "source_line_numbers.npy",
            stream.source_line_numbers,
            allow_pickle=False,
        )

        matrix_metrics = _matrix_metrics(config, fit_seconds, vectorizer, matrix)
        matrix_sha256 = _matrix_sha256(matrix)
        feature_names_sha256 = _json_sha256(feature_names)
        metadata: dict[str, Any] = {
            "artifact_format_version": 1,
            "dataset": {
                "path": str(dataset_path),
                "sha256": identity.dataset_sha256,
                "record_count": identity.record_count,
                "schema_version": identity.schema_version,
                "sample_sha256": identity.sample_sha256,
                "sample_record_count": identity.sample_record_count,
                "source_line_numbers_sha256": identity.source_line_numbers_sha256,
                "sampling_algorithm": identity.sampling_algorithm,
                "random_seed": identity.random_seed,
                "empty_message_count": stream.empty_message_count,
            },
            "tokenizer": {
                "name": "tokenize_normalized_message",
                "version": TOKENIZER_VERSION,
            },
            "configuration": _configuration_dict(config),
            "runtime": {
                "python": platform.python_version(),
                "scikit_learn": sklearn.__version__,
                "numpy": np.__version__,
                "scipy": scipy.__version__,
            },
            "matrix": {
                "fit_seconds": round(fit_seconds, 6),
                "format": "scipy_csr",
                "dtype": str(matrix.dtype),
                "rows": matrix.shape[0],
                "columns": matrix.shape[1],
                "nonzero_elements": int(matrix.nnz),
                "sparsity_percent": matrix_metrics.sparsity_percent,
                "density": matrix_metrics.density,
                "csr_storage_size_bytes": _csr_storage_size(matrix),
                "compressed_matrix_size_bytes": matrix_path.stat().st_size,
                "sha256": matrix_sha256,
            },
            "vocabulary_size": len(vocabulary),
            "vocabulary_sha256": matrix_metrics.vocabulary_sha256,
            "feature_names_sha256": feature_names_sha256,
            "source_line_numbers_array_sha256": _numpy_array_sha256(
                stream.source_line_numbers
            ),
            "feature_order": "TfidfVectorizer feature index order",
            "fit_scope": (
                "Fitted once on all 300,000 ordered records in the validated "
                "HDFS v1 initial sample; future batches must use transform()."
            ),
        }
        metadata_path_out = stage_dir / "metadata.json"
        _write_json(metadata_path_out, metadata)

        manifest_files = (
            "tfidf_matrix.npz",
            "vectorizer.joblib",
            "vocabulary.json",
            "feature_names.json",
            "source_line_numbers.npy",
            "metadata.json",
        )
        manifest = {
            "files": {
                name: _sha256_file(stage_dir / name)
                for name in manifest_files
            }
        }
        _write_json(stage_dir / "artifact_manifest.json", manifest)
        os.replace(stage_dir, artifact_dir)
    finally:
        if stage_dir.exists():
            shutil.rmtree(stage_dir)

    return metadata


def verify_artifact_directory(artifact_dir: Path) -> dict[str, Any]:
    """Verify persisted checksums, CSR shape, and feature/vocabulary alignment."""
    artifact_dir = artifact_dir.resolve()
    manifest = _read_json_object(artifact_dir / "artifact_manifest.json")
    metadata = _read_json_object(artifact_dir / "metadata.json")
    files = manifest.get("files")
    if not isinstance(files, dict):
        raise ValueError("Artifact manifest is missing its files mapping.")
    required_files = {
        "tfidf_matrix.npz",
        "vectorizer.joblib",
        "vocabulary.json",
        "feature_names.json",
        "source_line_numbers.npy",
        "metadata.json",
    }
    if not required_files.issubset(files):
        raise ValueError("Artifact manifest does not cover every required artifact.")
    for name, expected_hash in files.items():
        if not isinstance(name, str) or not isinstance(expected_hash, str):
            raise ValueError("Artifact manifest contains an invalid entry.")
        if _sha256_file(artifact_dir / name) != expected_hash:
            raise ValueError(f"Artifact checksum mismatch: {name}.")

    matrix = load_npz(artifact_dir / "tfidf_matrix.npz")
    if not isinstance(matrix, csr_matrix):
        raise ValueError("Persisted TF-IDF matrix is not CSR.")
    matrix_metadata = metadata.get("matrix")
    if not isinstance(matrix_metadata, dict):
        raise ValueError("Vectorization metadata is missing matrix details.")
    if list(matrix.shape) != [
        matrix_metadata.get("rows"),
        matrix_metadata.get("columns"),
    ]:
        raise ValueError("Persisted matrix dimensions do not match metadata.")
    if (
        str(matrix.dtype) != matrix_metadata.get("dtype")
        or matrix.nnz != matrix_metadata.get("nonzero_elements")
        or _csr_storage_size(matrix) != matrix_metadata.get("csr_storage_size_bytes")
    ):
        raise ValueError("Persisted matrix measurements do not match metadata.")
    if _matrix_sha256(matrix) != matrix_metadata.get("sha256"):
        raise ValueError("Persisted matrix content hash does not match metadata.")

    feature_names = _read_json_array(artifact_dir / "feature_names.json")
    vocabulary = _read_json_object(artifact_dir / "vocabulary.json")
    if len(feature_names) != matrix.shape[1] or len(vocabulary) != matrix.shape[1]:
        raise ValueError("Feature names, vocabulary, and matrix columns do not align.")
    if any(not isinstance(name, str) for name in feature_names):
        raise ValueError("Feature names must all be strings.")
    if any(
        not isinstance(token, str)
        or not isinstance(index, int)
        or isinstance(index, bool)
        for token, index in vocabulary.items()
    ):
        raise ValueError("Vocabulary entries must map strings to integer columns.")
    persisted_vectorizer = load_vectorizer(artifact_dir / "vectorizer.joblib")
    if persisted_vectorizer.vocabulary_ != vocabulary:
        raise ValueError("Persisted vectorizer and vocabulary file do not match.")
    if persisted_vectorizer.get_feature_names_out().tolist() != feature_names:
        raise ValueError("Persisted vectorizer and feature names do not match.")
    if _json_sha256(feature_names) != metadata.get("feature_names_sha256"):
        raise ValueError("Feature-name hash does not match metadata.")
    if _json_sha256(
        [token for token, _ in sorted(vocabulary.items(), key=lambda item: item[1])]
    ) != metadata.get("vocabulary_sha256"):
        raise ValueError("Vocabulary hash does not match metadata.")
    source_line_numbers = np.load(
        artifact_dir / "source_line_numbers.npy",
        allow_pickle=False,
    )
    if source_line_numbers.ndim != 1 or source_line_numbers.size != matrix.shape[0]:
        raise ValueError("Source-line mapping does not align with matrix rows.")
    if (
        source_line_numbers.dtype.kind not in ("i", "u")
        or source_line_numbers[0] < 1
        or np.any(np.diff(source_line_numbers) <= 0)
    ):
        raise ValueError("Source-line mapping must be strictly increasing integers.")
    if _numpy_array_sha256(source_line_numbers) != metadata.get(
        "source_line_numbers_array_sha256"
    ):
        raise ValueError("Source-line mapping hash does not match metadata.")
    return metadata


def _validate_config(config: TfidfConfig) -> None:
    minimum, maximum = config.ngram_range
    if (
        not isinstance(minimum, int)
        or isinstance(minimum, bool)
        or not isinstance(maximum, int)
        or isinstance(maximum, bool)
        or minimum < 1
        or maximum < minimum
    ):
        raise ValueError("ngram_range must contain positive increasing integers.")
    for name, value in (("min_df", config.min_df), ("max_df", config.max_df)):
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError(f"{name} must be a positive count or a fraction in (0, 1].")
        if value <= 0 or (isinstance(value, float) and value > 1):
            raise ValueError(f"{name} must be a positive count or a fraction in (0, 1].")
    if config.max_features is not None and (
        not isinstance(config.max_features, int)
        or isinstance(config.max_features, bool)
        or config.max_features < 1
    ):
        raise ValueError("max_features must be a positive integer or None.")


def _validated_messages(messages: Iterable[str]) -> Iterator[str]:
    for index, message in enumerate(messages, start=1):
        if not isinstance(message, str):
            raise TypeError(f"Message {index} must be a string.")
        yield message


def _load_dataset_identity(metadata_path: Path) -> _DatasetIdentity:
    metadata = _read_json_object(metadata_path)
    if metadata.get("dataset") != "LogHub HDFS v1 canonical processed dataset":
        raise ValueError("Processed dataset metadata is not the canonical HDFS v1 dataset.")
    input_metadata = metadata.get("input")
    output_metadata = metadata.get("output")
    if not isinstance(input_metadata, dict) or not isinstance(output_metadata, dict):
        raise ValueError("Processed dataset metadata is missing input/output identity.")
    identity = _DatasetIdentity(
        dataset_sha256=_required_string(output_metadata, "sha256"),
        record_count=_required_positive_integer(output_metadata, "record_count"),
        schema_version=_required_string(metadata, "schema_version"),
        sample_sha256=_required_string(input_metadata, "sample_sha256"),
        sample_record_count=_required_positive_integer(
            input_metadata, "sample_record_count"
        ),
        source_line_numbers_sha256=_required_string(
            input_metadata, "selected_line_numbers_sha256"
        ),
        sampling_algorithm=_required_string(input_metadata, "sampling_algorithm"),
        random_seed=_required_positive_integer(input_metadata, "random_seed"),
    )
    if identity.schema_version != FEATURE_SCHEMA_VERSION:
        raise ValueError("Processed dataset metadata has an unsupported schema version.")
    if identity.record_count != identity.sample_record_count:
        raise ValueError("Processed dataset and source sample record counts differ.")
    if (
        identity.record_count != 300_000
        or identity.sampling_algorithm != "Algorithm R"
        or identity.random_seed != 42
    ):
        raise ValueError("Expected the canonical 300,000-row HDFS v1 seed-42 sample.")
    return identity


def _new_dataset_stream(record_count: int) -> _DatasetStream:
    return _DatasetStream(
        expected_record_count=record_count,
        source_line_numbers=np.empty(record_count, dtype=np.int64),
    )


def _iter_processed_messages(
    dataset_path: Path,
    identity: _DatasetIdentity,
    stream: _DatasetStream,
) -> Iterator[str]:
    dataset_digest = hashlib.sha256()
    source_line_digest = hashlib.sha256()
    previous_line_number = 0
    with dataset_path.open("rb") as dataset:
        for row_number, raw_record in enumerate(dataset, start=1):
            if not raw_record.strip():
                raise ValueError(f"Blank processed JSONL row at row {row_number}.")
            dataset_digest.update(raw_record)
            try:
                record = json.loads(raw_record)
            except (UnicodeDecodeError, json.JSONDecodeError) as error:
                raise ValueError(
                    f"Processed row {row_number} is not valid UTF-8 JSON."
                ) from error
            if not isinstance(record, dict):
                raise ValueError(f"Processed row {row_number} must be a JSON object.")
            if record.get("schema_version") != identity.schema_version:
                raise ValueError(f"Unexpected feature schema version at row {row_number}.")
            text = record.get("text")
            source = record.get("source")
            if not isinstance(text, dict) or not isinstance(source, dict):
                raise ValueError(f"Processed row {row_number} is missing text/source groups.")
            message = text.get("normalized_message")
            line_number = source.get("line_number")
            if not isinstance(message, str):
                raise ValueError(
                    f"Processed row {row_number} has no normalized message string."
                )
            if (
                not isinstance(line_number, int)
                or isinstance(line_number, bool)
                or line_number <= previous_line_number
            ):
                raise ValueError(
                    f"Source line numbers are invalid or reordered at row {row_number}."
                )
            if row_number > stream.expected_record_count:
                raise ValueError("Processed dataset contains more rows than metadata.")
            stream.source_line_numbers[row_number - 1] = line_number
            if not message:
                stream.empty_message_count += 1
            previous_line_number = line_number
            source_line_digest.update(f"{line_number}\n".encode("ascii"))
            stream.record_count = row_number
            yield message

    if stream.record_count != stream.expected_record_count:
        raise ValueError(
            "Processed record count mismatch: "
            f"expected {stream.expected_record_count}, got {stream.record_count}."
        )
    if dataset_digest.hexdigest() != identity.dataset_sha256:
        raise ValueError("Processed dataset checksum does not match metadata.")
    if source_line_digest.hexdigest() != identity.source_line_numbers_sha256:
        raise ValueError("Source line number hash does not match processed metadata.")


def _verify_dataset_unchanged(dataset_path: Path, identity: _DatasetIdentity) -> None:
    if _sha256_file(dataset_path) != identity.dataset_sha256:
        raise ValueError("Processed dataset changed during TF-IDF vectorization.")


def _matrix_metrics(
    config: TfidfConfig,
    fit_seconds: float,
    vectorizer: TfidfVectorizer,
    matrix: csr_matrix,
) -> ExperimentMetrics:
    cell_count = matrix.shape[0] * matrix.shape[1]
    density = matrix.nnz / cell_count if cell_count else 0.0
    return ExperimentMetrics(
        config=config,
        fit_seconds=fit_seconds,
        vocabulary_size=len(vectorizer.vocabulary_),
        rows=matrix.shape[0],
        columns=matrix.shape[1],
        nonzero_elements=int(matrix.nnz),
        sparsity_percent=(1.0 - density) * 100.0,
        density=density,
        csr_storage_size_bytes=_csr_storage_size(matrix),
        compressed_matrix_size_bytes=0,
        vectorizer_artifact_size_bytes=0,
        vocabulary_sha256=_json_sha256(
            vectorizer.get_feature_names_out().tolist()
        ),
        matrix_sha256=_matrix_sha256(matrix),
    )


def _csr_storage_size(matrix: csr_matrix) -> int:
    return int(matrix.data.nbytes + matrix.indices.nbytes + matrix.indptr.nbytes)


def _matrix_sha256(matrix: csr_matrix) -> str:
    digest = hashlib.sha256()
    digest.update(b"scipy-csr-v1\0")
    digest.update(np.asarray(matrix.shape, dtype="<i8").tobytes())
    for values in (matrix.indptr, matrix.indices, matrix.data):
        normalized = np.asarray(values, dtype=values.dtype.newbyteorder("<"))
        digest.update(normalized.dtype.str.encode("ascii"))
        digest.update(normalized.tobytes(order="C"))
    return digest.hexdigest()


def _numpy_array_sha256(values: np.ndarray) -> str:
    normalized = np.asarray(values, dtype=values.dtype.newbyteorder("<"))
    return hashlib.sha256(normalized.tobytes(order="C")).hexdigest()


def _configuration_dict(config: TfidfConfig) -> dict[str, Any]:
    return {
        "analyzer": "word",
        "binary": False,
        "dtype": "float32",
        "input": "content",
        "lowercase": False,
        "max_df": config.max_df,
        "max_features": config.max_features,
        "min_df": config.min_df,
        "ngram_range": list(config.ngram_range),
        "norm": "l2",
        "preprocessor": None,
        "smooth_idf": True,
        "stop_words": None,
        "strip_accents": None,
        "sublinear_tf": False,
        "token_pattern": None,
        "tokenizer": "log_cluster.features.tokenization.tokenize_normalized_message",
        "use_idf": True,
    }


def _json_sha256(value: Any) -> str:
    encoded = json.dumps(
        value,
        ensure_ascii=False,
        separators=(",", ":"),
        sort_keys=True,
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _write_json(path: Path, value: Any) -> None:
    with path.open("w", encoding="utf-8", newline="\n") as output:
        json.dump(value, output, ensure_ascii=False, indent=2, sort_keys=True)
        output.write("\n")


def _read_json_object(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as error:
        raise ValueError(f"Could not read JSON object from {path}.") from error
    if not isinstance(value, dict):
        raise ValueError(f"Expected a JSON object in {path}.")
    return value


def _read_json_array(path: Path) -> list[Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as error:
        raise ValueError(f"Could not read JSON array from {path}.") from error
    if not isinstance(value, list):
        raise ValueError(f"Expected a JSON array in {path}.")
    return value


def _required_string(metadata: dict[str, Any], key: str) -> str:
    value = metadata.get(key)
    if not isinstance(value, str) or not value:
        raise ValueError(f"Processed dataset metadata field {key!r} must be a string.")
    return value


def _required_positive_integer(metadata: dict[str, Any], key: str) -> int:
    value = metadata.get(key)
    if not isinstance(value, int) or isinstance(value, bool) or value < 1:
        raise ValueError(
            f"Processed dataset metadata field {key!r} must be a positive integer."
        )
    return value


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()
