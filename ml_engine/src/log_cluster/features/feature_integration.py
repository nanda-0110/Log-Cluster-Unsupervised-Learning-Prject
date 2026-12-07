"""Sparse integration experiments for HDFS v1 TF-IDF and structured features."""

import hashlib
import json
import math
import os
import platform
import shutil
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import joblib  # type: ignore[import-untyped]
import numpy as np
import scipy  # type: ignore[import-untyped]
import sklearn  # type: ignore[import-untyped]
from scipy.sparse import csr_matrix, hstack, load_npz, save_npz  # type: ignore[import-untyped]
from sklearn.preprocessing import OneHotEncoder, StandardScaler  # type: ignore[import-untyped]

from log_cluster.config.paths import (
    DEFAULT_FINAL_DATASET_METADATA_PATH,
    DEFAULT_FINAL_DATASET_PATH,
    PROJECT_ROOT,
)
from log_cluster.features.extraction import FEATURE_SCHEMA_VERSION
from log_cluster.features.vectorization import (
    DEFAULT_TFIDF_ARTIFACT_DIR,
    _csr_storage_size,
    _json_sha256,
    _matrix_sha256,
    _numpy_array_sha256,
    _read_json_object,
    _sha256_file,
    _write_json,
    verify_artifact_directory,
)

DEFAULT_INTEGRATION_ARTIFACT_DIR = (
    PROJECT_ROOT / "storage" / "artifacts" / "feature_integration_hdfs_v1"
)

CATEGORICAL_FIELD_PATHS = {
    "severity": ("parsed", "severity"),
    "logger": ("parsed", "logger"),
    "event_category": ("categorical", "event_category"),
    "operation": ("categorical", "operation_name"),
}
NUMERIC_FIELD_PATHS = {
    "message_length": ("numeric", "message_character_length"),
    "token_count": ("numeric", "whitespace_token_count"),
    "block_id_count": ("numeric", "block_id_count"),
    "endpoint_count": ("numeric", "ip_endpoint_count"),
}
_EVENT_CATEGORIES = {
    "block_reception",
    "block_deletion",
    "block_allocation",
    "block_verification",
    "block_storage_update",
    "block_offset_update",
    "packet_response",
    "packet_handling",
    "data_transfer",
    "replication",
    "other_unclassified",
}
_MISSING_CATEGORY = "<MISSING>"
_EXPECTED_SEVERITIES = {"INFO", "WARN"}


@dataclass(frozen=True, slots=True)
class IntegrationConfig:
    """Selected structured fields and relative block weights."""

    text_weight: float = 1.0
    categorical_weight: float = 0.5
    numeric_weight: float = 0.25


@dataclass(frozen=True, slots=True)
class IntegrationMetrics:
    """Sparse resource and block measurements for one representation."""

    name: str
    rows: int
    columns: int
    nonzero_elements: int
    density: float
    sparsity_percent: float
    csr_storage_size_bytes: int
    compressed_matrix_size_bytes: int
    feature_blocks: dict[str, dict[str, Any]]
    matrix_sha256: str
    execution_seconds: float


@dataclass(slots=True)
class _StructuredRows:
    """Compact row-aligned categorical codes and numeric feature values."""

    source_line_numbers: np.ndarray
    categorical_codes: dict[str, np.ndarray]
    category_values: dict[str, list[str | None]]
    numeric_values: np.ndarray
    missing_counts: dict[str, int]
    unknown_counts: dict[str, int]
    record_count: int


@dataclass(slots=True)
class _FittedStructuredBlocks:
    categorical_matrices: dict[str, csr_matrix]
    categorical_names: dict[str, list[str]]
    categorical_encoders: dict[str, OneHotEncoder]
    category_values: dict[str, list[str | None]]
    numeric_matrices: dict[str, csr_matrix]
    numeric_names: dict[str, list[str]]
    numeric_matrix: csr_matrix
    numeric_names_all: list[str]
    scaler: StandardScaler
    numeric_distributions: dict[str, dict[str, float | int]]


def integrate_processed_dataset(
    dataset_path: Path = DEFAULT_FINAL_DATASET_PATH,
    metadata_path: Path = DEFAULT_FINAL_DATASET_METADATA_PATH,
    tfidf_artifact_dir: Path = DEFAULT_TFIDF_ARTIFACT_DIR,
    output_dir: Path = DEFAULT_INTEGRATION_ARTIFACT_DIR,
    config: IntegrationConfig = IntegrationConfig(),
) -> dict[str, Any]:
    """Evaluate sparse structured-feature combinations without changing TF-IDF artifacts."""
    _validate_config(config)
    dataset_path = dataset_path.resolve()
    metadata_path = metadata_path.resolve()
    tfidf_artifact_dir = tfidf_artifact_dir.resolve()
    output_dir = output_dir.resolve()
    if output_dir.exists():
        raise FileExistsError(f"Integration artifact directory already exists: {output_dir}")

    total_started = time.perf_counter()
    tfidf_manifest_before = _manifest_hash(tfidf_artifact_dir)
    baseline_metadata = verify_artifact_directory(tfidf_artifact_dir)
    baseline = load_npz(tfidf_artifact_dir / "tfidf_matrix.npz")
    if not isinstance(baseline, csr_matrix):
        raise ValueError("Reference TF-IDF matrix is not CSR.")
    baseline_features = _read_json_array(tfidf_artifact_dir / "feature_names.json")
    baseline_line_numbers = np.load(
        tfidf_artifact_dir / "source_line_numbers.npy",
        allow_pickle=False,
    )
    expected_dataset = baseline_metadata.get("dataset")
    if not isinstance(expected_dataset, dict):
        raise ValueError("Reference TF-IDF metadata is missing dataset identity.")
    _verify_processed_metadata(metadata_path, expected_dataset)
    if len(baseline_features) != baseline.shape[1]:
        raise ValueError("TF-IDF feature names do not align with reference columns.")
    if baseline_line_numbers.size != baseline.shape[0]:
        raise ValueError("TF-IDF source-line mapping does not align with matrix rows.")

    rows = _read_structured_rows(
        dataset_path,
        expected_dataset,
        baseline_line_numbers,
    )
    blocks = _fit_structured_blocks(rows)
    output_dir.parent.mkdir(parents=True, exist_ok=True)
    stage_dir = Path(
        tempfile.mkdtemp(prefix=f".{output_dir.name}-", dir=output_dir.parent)
    )
    try:
        block_dir = stage_dir / "structured_blocks"
        block_dir.mkdir()
        block_manifest: dict[str, str] = {}
        for field_name, matrix in blocks.categorical_matrices.items():
            path = block_dir / f"categorical_{field_name}.npz"
            save_npz(path, matrix, compressed=True)
            block_manifest[str(path.relative_to(stage_dir))] = _sha256_file(path)
        for field_name, matrix in blocks.numeric_matrices.items():
            path = block_dir / f"numeric_{field_name}.npz"
            save_npz(path, matrix, compressed=True)
            block_manifest[str(path.relative_to(stage_dir))] = _sha256_file(path)
        numeric_all_path = block_dir / "numeric_all_standardized.npz"
        save_npz(numeric_all_path, blocks.numeric_matrix, compressed=True)
        block_manifest[str(numeric_all_path.relative_to(stage_dir))] = _sha256_file(
            numeric_all_path
        )
        joblib.dump(blocks.scaler, block_dir / "numeric_scaler.joblib", compress=3)
        block_manifest["structured_blocks/numeric_scaler.joblib"] = _sha256_file(
            block_dir / "numeric_scaler.joblib"
        )
        _write_json(block_dir / "categorical_values.json", blocks.category_values)
        block_manifest["structured_blocks/categorical_values.json"] = _sha256_file(
            block_dir / "categorical_values.json"
        )
        joblib.dump(
            blocks.categorical_encoders,
            block_dir / "categorical_encoders.joblib",
            compress=3,
        )
        block_manifest["structured_blocks/categorical_encoders.joblib"] = _sha256_file(
            block_dir / "categorical_encoders.joblib"
        )
        _write_json(block_dir / "numeric_feature_names.json", blocks.numeric_names_all)
        block_manifest["structured_blocks/numeric_feature_names.json"] = _sha256_file(
            block_dir / "numeric_feature_names.json"
        )

        experiments = _experiment_definitions(blocks, config)
        experiment_metrics: list[IntegrationMetrics] = []
        persisted_experiments = {
            "tfidf_plus_categorical",
            "tfidf_plus_numeric",
            "tfidf_plus_combined",
            "tfidf_plus_combined_category_heavy",
            "tfidf_plus_combined_numeric_heavy",
        }
        for name, categorical_fields, numeric_fields, weights in experiments:
            if name == "tfidf_baseline":
                experiment_metrics.append(
                    _baseline_metrics(
                        name,
                        baseline,
                        len(baseline_features),
                        (tfidf_artifact_dir / "tfidf_matrix.npz").stat().st_size,
                    )
                )
                continue
            experiment_started = time.perf_counter()
            matrix, feature_names, block_metrics = _compose_matrix(
                baseline,
                baseline_features,
                blocks,
                categorical_fields,
                numeric_fields,
                weights,
            )
            metrics = _matrix_metrics(
                name,
                matrix,
                block_metrics,
                0,
                time.perf_counter() - experiment_started,
            )
            if name in persisted_experiments:
                experiment_dir = stage_dir / name
                experiment_dir.mkdir()
                matrix_path = experiment_dir / "matrix.npz"
                save_npz(matrix_path, matrix, compressed=True)
                _write_json(experiment_dir / "feature_names.json", feature_names)
                metrics = IntegrationMetrics(
                    **{
                        **_metrics_dict(metrics),
                        "compressed_matrix_size_bytes": matrix_path.stat().st_size,
                    }
                )
                details = {
                    **_metrics_dict(metrics),
                    "feature_names_sha256": _json_sha256(feature_names),
                    "configuration": {
                        "text_weight": weights.text_weight,
                        "categorical_weight": weights.categorical_weight,
                        "numeric_weight": weights.numeric_weight,
                    },
                    "feature_blocks": block_metrics,
                    "matrix": {
                        "format": "scipy_csr",
                        "dtype": str(matrix.dtype),
                        "rows": matrix.shape[0],
                        "columns": matrix.shape[1],
                        "nonzero_elements": int(matrix.nnz),
                        "density": metrics.density,
                        "sparsity_percent": metrics.sparsity_percent,
                        "csr_storage_size_bytes": _csr_storage_size(matrix),
                        "compressed_matrix_size_bytes": matrix_path.stat().st_size,
                        "sha256": metrics.matrix_sha256,
                    },
                }
                _write_json(experiment_dir / "metadata.json", details)
                for file_name in ("matrix.npz", "feature_names.json", "metadata.json"):
                    file_path = experiment_dir / file_name
                    block_manifest[str(file_path.relative_to(stage_dir))] = _sha256_file(
                        file_path
                    )
            experiment_metrics.append(metrics)
            del matrix

        source_line_sha256 = _numpy_array_sha256(rows.source_line_numbers)
        metadata_out = {
            "artifact_format_version": 1,
            "input": {
                "dataset_path": str(dataset_path),
                "dataset_sha256": expected_dataset.get("sha256"),
                "record_count": rows.record_count,
                "schema_version": FEATURE_SCHEMA_VERSION,
                "sample_sha256": expected_dataset.get("sample_sha256"),
                "source_line_numbers_sha256": expected_dataset.get(
                    "source_line_numbers_sha256"
                ),
                "source_line_numbers_array_sha256": source_line_sha256,
                "tfidf_baseline_matrix_sha256": baseline_metadata["matrix"]["sha256"],
                "tfidf_baseline_vocabulary_sha256": baseline_metadata[
                    "vocabulary_sha256"
                ],
            },
            "runtime": {
                "python": platform.python_version(),
                "scikit_learn": sklearn.__version__,
                "numpy": np.__version__,
                "scipy": scipy.__version__,
            },
            "configuration": {
                "text_weight": config.text_weight,
                "categorical_weight": config.categorical_weight,
                "numeric_weight": config.numeric_weight,
                "weighting": (
                    "Each structured block is multiplied by its configured weight "
                    "divided by sqrt(number of fields); numeric columns are "
                    "standardized across the sample before weighting."
                ),
            },
            "categorical": {
                "missing_counts": rows.missing_counts,
                "unknown_counts": rows.unknown_counts,
                "categories": blocks.category_values,
                "feature_counts": {
                    name: len(values) for name, values in blocks.category_values.items()
                },
                "unknown_transform_policy": (
                    "Unseen values map to an out-of-range category code and are "
                    "ignored by OneHotEncoder(handle_unknown='ignore'). Missing "
                    "values are tracked separately; they are represented as a "
                    "category only when that category was present during fitting."
                ),
            },
            "numeric": {
                "feature_distributions": blocks.numeric_distributions,
                "scaler": "StandardScaler(with_mean=True, with_std=True)",
                "missing_counts": {name: 0 for name in NUMERIC_FIELD_PATHS},
                "semantics_limitations": {
                    "block_id_count": "Occurrence count, not the block ID value.",
                    "endpoint_count": (
                        "Count of matched IPv4 endpoint occurrences, not raw "
                        "address or port identity."
                    ),
                    "message_length": "Codepoint count of original_message.",
                    "token_count": "Whitespace-separated count of cleaned_message.",
                },
            },
            "excluded_fields": [
                "source.line_number as a model feature",
                "source.raw_line",
                "parsed.block_ids values",
                "optional.ip_endpoints address/port/raw_token values",
                "anomaly labels",
                "date/time/timestamp magnitudes",
                "numeric.numeric_attributes",
                "original_message and cleaned_message text",
            ],
            "experiments": [_metrics_dict(item) for item in experiment_metrics],
            "persisted_experiments": sorted(persisted_experiments),
            "evaluation_scope": (
                "Sparse representation resource and alignment evaluation only; "
                "no clustering or clustering-quality claims."
            ),
            "total_execution_seconds": round(time.perf_counter() - total_started, 6),
        }
        _write_json(stage_dir / "metadata.json", metadata_out)
        np.save(
            stage_dir / "source_line_numbers.npy",
            rows.source_line_numbers,
            allow_pickle=False,
        )
        block_manifest["source_line_numbers.npy"] = _sha256_file(
            stage_dir / "source_line_numbers.npy"
        )
        block_manifest["metadata.json"] = _sha256_file(stage_dir / "metadata.json")
        _write_json(stage_dir / "artifact_manifest.json", {"files": block_manifest})
        verify_artifact_directory(tfidf_artifact_dir)
        if _manifest_hash(tfidf_artifact_dir) != tfidf_manifest_before:
            raise ValueError("Reference TF-IDF artifacts changed during integration.")
        os.replace(stage_dir, output_dir)
    finally:
        if stage_dir.exists():
            shutil.rmtree(stage_dir)

    return metadata_out


def verify_integration_artifacts(output_dir: Path) -> dict[str, Any]:
    """Verify generated experiment files, sparse dimensions, hashes, and feature names."""
    output_dir = output_dir.resolve()
    manifest = _read_json_object(output_dir / "artifact_manifest.json")
    files = manifest.get("files")
    if not isinstance(files, dict) or not files:
        raise ValueError("Integration artifact manifest is missing its files mapping.")
    if "metadata.json" not in files or "source_line_numbers.npy" not in files:
        raise ValueError("Integration manifest must cover metadata and source-line mapping.")
    for relative_name, expected_hash in files.items():
        if not isinstance(relative_name, str) or not isinstance(expected_hash, str):
            raise ValueError("Integration artifact manifest contains an invalid entry.")
        path = (output_dir / relative_name).resolve()
        if output_dir not in path.parents:
            raise ValueError("Integration artifact manifest path escapes artifact directory.")
        if _sha256_file(path) != expected_hash:
            raise ValueError(f"Integration artifact checksum mismatch: {relative_name}.")

    metadata = _read_json_object(output_dir / "metadata.json")
    source_line_numbers = np.load(
        output_dir / "source_line_numbers.npy",
        allow_pickle=False,
    )
    input_metadata = metadata.get("input")
    if not isinstance(input_metadata, dict):
        raise ValueError("Integration metadata is missing its input identity.")
    if (
        source_line_numbers.ndim != 1
        or source_line_numbers.dtype.kind not in ("i", "u")
        or source_line_numbers.size != input_metadata.get("record_count")
        or source_line_numbers.size == 0
        or source_line_numbers[0] < 1
        or np.any(np.diff(source_line_numbers) <= 0)
        or _numpy_array_sha256(source_line_numbers)
        != input_metadata.get("source_line_numbers_array_sha256")
    ):
        raise ValueError("Persisted source-line mapping is invalid or misaligned.")
    block_dir = output_dir / "structured_blocks"
    categorical_metadata = metadata.get("categorical")
    if not isinstance(categorical_metadata, dict):
        raise ValueError("Integration metadata is missing categorical details.")
    category_values = _read_json_object(block_dir / "categorical_values.json")
    if set(category_values) != set(CATEGORICAL_FIELD_PATHS):
        raise ValueError("Persisted categorical fields do not match the candidate set.")
    encoders = joblib.load(block_dir / "categorical_encoders.joblib")
    if not isinstance(encoders, dict) or set(encoders) != set(CATEGORICAL_FIELD_PATHS):
        raise ValueError("Persisted categorical encoders do not match candidate fields.")
    for field_name in CATEGORICAL_FIELD_PATHS:
        values = category_values[field_name]
        if not isinstance(values, list):
            raise ValueError(f"Persisted categories are invalid: {field_name}.")
        categorical_matrix = load_npz(
            block_dir / f"categorical_{field_name}.npz"
        )
        if (
            not isinstance(categorical_matrix, csr_matrix)
            or categorical_matrix.shape != (source_line_numbers.size, len(values))
            or not isinstance(encoders[field_name], OneHotEncoder)
            or len(encoders[field_name].categories_[0]) != len(values)
        ):
            raise ValueError(f"Categorical block dimensions are invalid: {field_name}.")

    numeric_all = load_npz(block_dir / "numeric_all_standardized.npz")
    numeric_names = _read_json_array(block_dir / "numeric_feature_names.json")
    scaler = joblib.load(block_dir / "numeric_scaler.joblib")
    if (
        not isinstance(numeric_all, csr_matrix)
        or numeric_all.shape != (source_line_numbers.size, len(NUMERIC_FIELD_PATHS))
        or len(numeric_names) != len(NUMERIC_FIELD_PATHS)
        or not isinstance(scaler, StandardScaler)
        or scaler.n_features_in_ != len(NUMERIC_FIELD_PATHS)
    ):
        raise ValueError("Persisted numeric block dimensions or scaler are invalid.")
    for field_name in NUMERIC_FIELD_PATHS:
        numeric_matrix = load_npz(block_dir / f"numeric_{field_name}.npz")
        if not isinstance(numeric_matrix, csr_matrix) or numeric_matrix.shape != (
            source_line_numbers.size,
            1,
        ):
            raise ValueError(f"Numeric block dimensions are invalid: {field_name}.")

    experiments = metadata.get("experiments")
    if not isinstance(experiments, list):
        raise ValueError("Integration metadata is missing experiment results.")
    for experiment in experiments:
        if not isinstance(experiment, dict):
            raise ValueError("Integration metadata contains an invalid experiment.")
        name = experiment.get("name")
        if not isinstance(name, str) or name == "tfidf_baseline":
            continue
        if name not in metadata.get("persisted_experiments", []):
            continue
        experiment_dir = output_dir / name
        experiment_metadata = _read_json_object(experiment_dir / "metadata.json")
        matrix = load_npz(experiment_dir / "matrix.npz")
        feature_names = _read_json_array(experiment_dir / "feature_names.json")
        if not isinstance(matrix, csr_matrix):
            raise ValueError(f"Integrated matrix is not CSR: {name}.")
        matrix_meta = experiment_metadata.get("matrix")
        if not isinstance(matrix_meta, dict):
            raise ValueError(f"Integrated matrix metadata is missing: {name}.")
        if (
            list(matrix.shape)
            != [matrix_meta.get("rows"), matrix_meta.get("columns")]
            or matrix.shape[0] != source_line_numbers.size
        ):
            raise ValueError(f"Integrated matrix shape mismatch: {name}.")
        if matrix.shape[1] != len(feature_names):
            raise ValueError(f"Integrated feature names do not align: {name}.")
        if _matrix_sha256(matrix) != matrix_meta.get("sha256"):
            raise ValueError(f"Integrated matrix hash mismatch: {name}.")
        if _json_sha256(feature_names) != experiment_metadata.get(
            "feature_names_sha256"
        ):
            raise ValueError(f"Integrated feature-name hash mismatch: {name}.")
    return metadata


def _read_structured_rows(
    dataset_path: Path,
    expected_dataset: dict[str, Any],
    baseline_line_numbers: np.ndarray,
) -> _StructuredRows:
    record_count = _metadata_integer(expected_dataset, "record_count")
    if record_count != 300_000 or baseline_line_numbers.size != record_count:
        raise ValueError("Expected 300,000 records aligned to the reference matrix.")
    category_names = tuple(CATEGORICAL_FIELD_PATHS)
    numeric_names = tuple(NUMERIC_FIELD_PATHS)
    category_codes = {
        name: np.empty(record_count, dtype=np.int32) for name in category_names
    }
    categories: dict[str, list[str | None]] = {name: [] for name in category_names}
    category_indices: dict[str, dict[str | None, int]] = {
        name: {} for name in category_names
    }
    numeric_values = np.empty((record_count, len(numeric_names)), dtype=np.float64)
    source_line_numbers = np.empty(record_count, dtype=np.int64)
    missing_counts = {name: 0 for name in category_names}
    unknown_counts = {name: 0 for name in category_names}
    dataset_digest = hashlib.sha256()
    source_digest = hashlib.sha256()
    previous_line_number = 0

    with dataset_path.open("rb") as source:
        for row_index, raw_record in enumerate(source):
            if row_index >= record_count:
                raise ValueError("Processed dataset contains more rows than metadata.")
            if not raw_record.strip():
                raise ValueError(f"Blank processed JSONL row at row {row_index + 1}.")
            dataset_digest.update(raw_record)
            try:
                record = json.loads(raw_record)
            except (UnicodeDecodeError, json.JSONDecodeError) as error:
                raise ValueError(
                    f"Processed row {row_index + 1} is not valid UTF-8 JSON."
                ) from error
            if not isinstance(record, dict):
                raise ValueError(f"Processed row {row_index + 1} must be an object.")
            if record.get("schema_version") != FEATURE_SCHEMA_VERSION:
                raise ValueError(f"Unexpected feature schema at row {row_index + 1}.")
            source_group = _required_group(record, "source", row_index)
            parsed_group = _required_group(record, "parsed", row_index)
            categorical_group = _required_group(record, "categorical", row_index)
            _required_group(record, "numeric", row_index)
            line_number = source_group.get("line_number")
            if (
                not isinstance(line_number, int)
                or isinstance(line_number, bool)
                or line_number <= previous_line_number
            ):
                raise ValueError(
                    f"Invalid or reordered source line number at row {row_index + 1}."
                )
            if line_number != int(baseline_line_numbers[row_index]):
                raise ValueError(
                    f"TF-IDF and processed source-line alignment mismatch at row "
                    f"{row_index + 1}."
                )
            previous_line_number = line_number
            source_line_numbers[row_index] = line_number
            source_digest.update(f"{line_number}\n".encode("ascii"))

            groups = {
                "parsed": parsed_group,
                "categorical": categorical_group,
            }
            for name in category_names:
                group_name, field_name = CATEGORICAL_FIELD_PATHS[name]
                value = groups[group_name].get(field_name)
                if value is not None and not isinstance(value, str):
                    raise ValueError(
                        f"Categorical field {name!r} must be a string or null "
                        f"at row {row_index + 1}."
                    )
                if value is None:
                    missing_counts[name] += 1
                if name == "severity" and value is not None and value not in _EXPECTED_SEVERITIES:
                    unknown_counts[name] += 1
                if (
                    name == "event_category"
                    and value is not None
                    and value not in _EVENT_CATEGORIES
                ):
                    unknown_counts[name] += 1
                mapping = category_indices[name]
                if value not in mapping:
                    mapping[value] = len(categories[name])
                    categories[name].append(value)
                category_codes[name][row_index] = mapping[value]

            for column, name in enumerate(numeric_names):
                group_name, field_name = NUMERIC_FIELD_PATHS[name]
                value = _required_group(record, group_name, row_index).get(field_name)
                if (
                    not isinstance(value, (int, float))
                    or isinstance(value, bool)
                    or not math.isfinite(float(value))
                    or value < 0
                ):
                    raise ValueError(
                        f"Numeric feature {name!r} must be a finite nonnegative "
                        f"number at row {row_index + 1}."
                    )
                numeric_values[row_index, column] = float(value)

    if row_index + 1 != record_count:
        raise ValueError(
            f"Processed record count mismatch: expected {record_count}, "
            f"got {row_index + 1}."
        )
    if dataset_digest.hexdigest() != expected_dataset.get("sha256"):
        raise ValueError("Processed dataset checksum does not match TF-IDF metadata.")
    if source_digest.hexdigest() != expected_dataset.get("source_line_numbers_sha256"):
        raise ValueError("Processed source-line hash does not match TF-IDF metadata.")
    if _numpy_array_sha256(source_line_numbers) != _numpy_array_sha256(
        baseline_line_numbers
    ):
        raise ValueError("Processed and TF-IDF source-line mappings do not match.")

    return _StructuredRows(
        source_line_numbers=source_line_numbers,
        categorical_codes=category_codes,
        category_values=categories,
        numeric_values=numeric_values,
        missing_counts=missing_counts,
        unknown_counts=unknown_counts,
        record_count=record_count,
    )


def _fit_structured_blocks(rows: _StructuredRows) -> _FittedStructuredBlocks:
    categorical_matrices: dict[str, csr_matrix] = {}
    categorical_names: dict[str, list[str]] = {}
    categorical_encoders: dict[str, OneHotEncoder] = {}
    for field_name, codes in rows.categorical_codes.items():
        values = rows.category_values[field_name]
        category_codes = np.arange(len(values), dtype=np.int32)
        encoder = OneHotEncoder(
            categories=[category_codes],
            dtype=np.float32,
            handle_unknown="ignore",
            sparse_output=True,
        )
        matrix = encoder.fit_transform(codes.reshape(-1, 1)).tocsr()
        matrix.sort_indices()
        categorical_matrices[field_name] = matrix
        categorical_encoders[field_name] = encoder
        categorical_names[field_name] = [
            f"structured:{field_name}={_category_label(value)}" for value in values
        ]

    scaler = StandardScaler(with_mean=True, with_std=True)
    scaled_values = scaler.fit_transform(rows.numeric_values).astype(np.float32)
    numeric_matrix = csr_matrix(scaled_values, dtype=np.float32)
    numeric_matrix.eliminate_zeros()
    numeric_matrix.sort_indices()
    numeric_names_all = [
        f"structured:{field_name}:zscore"
        for field_name in NUMERIC_FIELD_PATHS
    ]
    numeric_matrices: dict[str, csr_matrix] = {}
    numeric_names: dict[str, list[str]] = {}
    for index, field_name in enumerate(NUMERIC_FIELD_PATHS):
        numeric_matrices[field_name] = numeric_matrix[:, index].tocsr()
        numeric_names[field_name] = [numeric_names_all[index]]
        numeric_matrices[field_name].sort_indices()
    if any(
        matrix.shape[0] != rows.record_count
        or matrix.shape[1] != len(categorical_names[field_name])
        for field_name, matrix in categorical_matrices.items()
    ):
        raise ValueError("Categorical block rows and feature names are misaligned.")
    if (
        numeric_matrix.shape != (rows.record_count, len(NUMERIC_FIELD_PATHS))
        or len(numeric_names_all) != numeric_matrix.shape[1]
    ):
        raise ValueError("Numeric block rows and feature names are misaligned.")

    distributions = {
        name: {
            "minimum": float(np.min(rows.numeric_values[:, index])),
            "maximum": float(np.max(rows.numeric_values[:, index])),
            "mean": float(np.mean(rows.numeric_values[:, index])),
            "standard_deviation": float(np.std(rows.numeric_values[:, index])),
            "unique_values": int(np.unique(rows.numeric_values[:, index]).size),
            "nonzero_values": int(np.count_nonzero(rows.numeric_values[:, index])),
            "standardized_mean": float(np.mean(scaled_values[:, index])),
            "standardized_standard_deviation": float(
                np.std(scaled_values[:, index])
            ),
        }
        for index, name in enumerate(NUMERIC_FIELD_PATHS)
    }
    return _FittedStructuredBlocks(
        categorical_matrices=categorical_matrices,
        categorical_names=categorical_names,
        categorical_encoders=categorical_encoders,
        category_values=rows.category_values,
        numeric_matrices=numeric_matrices,
        numeric_names=numeric_names,
        numeric_matrix=numeric_matrix,
        numeric_names_all=numeric_names_all,
        scaler=scaler,
        numeric_distributions=distributions,
    )


def _experiment_definitions(
    blocks: _FittedStructuredBlocks,
    config: IntegrationConfig,
) -> list[tuple[str, tuple[str, ...], tuple[str, ...], IntegrationConfig]]:
    categorical_fields = tuple(CATEGORICAL_FIELD_PATHS)
    numeric_fields = tuple(NUMERIC_FIELD_PATHS)
    experiments: list[tuple[str, tuple[str, ...], tuple[str, ...], IntegrationConfig]] = [
        ("tfidf_baseline", (), (), config)
    ]
    for field_name in categorical_fields:
        experiments.append((f"tfidf_plus_{field_name}", (field_name,), (), config))
    experiments.append(("tfidf_plus_categorical", categorical_fields, (), config))
    for field_name in numeric_fields:
        experiments.append((f"tfidf_plus_{field_name}", (), (field_name,), config))
    experiments.append(("tfidf_plus_numeric", (), numeric_fields, config))
    experiments.append(
        ("tfidf_plus_combined", categorical_fields, numeric_fields, config)
    )
    experiments.extend(
        [
            (
                "tfidf_plus_combined_category_heavy",
                categorical_fields,
                numeric_fields,
                IntegrationConfig(
                    config.text_weight,
                    config.categorical_weight * 2,
                    config.numeric_weight,
                ),
            ),
            (
                "tfidf_plus_combined_numeric_heavy",
                categorical_fields,
                numeric_fields,
                IntegrationConfig(
                    config.text_weight,
                    config.categorical_weight,
                    config.numeric_weight * 2,
                ),
            ),
        ]
    )
    return experiments


def _compose_matrix(
    baseline: csr_matrix,
    baseline_features: list[Any],
    blocks: _FittedStructuredBlocks,
    categorical_fields: tuple[str, ...],
    numeric_fields: tuple[str, ...],
    weights: IntegrationConfig,
) -> tuple[csr_matrix, list[str], dict[str, dict[str, Any]]]:
    matrix_blocks: list[csr_matrix] = []
    feature_names = [f"tfidf:{name}" for name in baseline_features]
    block_metrics: dict[str, dict[str, Any]] = {
        "tfidf": {
            "feature_count": baseline.shape[1],
            "weight": weights.text_weight,
            "nonzero_elements": int(baseline.nnz),
            "applied_weight": weights.text_weight,
        }
    }
    text = baseline.copy()
    text.data *= np.float32(weights.text_weight)
    matrix_blocks.append(text)

    if categorical_fields:
        categorical = hstack(
            [blocks.categorical_matrices[name] for name in categorical_fields],
            format="csr",
            dtype=np.float32,
        )
        scale = weights.categorical_weight / math.sqrt(len(categorical_fields))
        categorical.data *= np.float32(scale)
        matrix_blocks.append(categorical)
        feature_count = categorical.shape[1]
        for name in categorical_fields:
            feature_names.extend(blocks.categorical_names[name])
            field_matrix = blocks.categorical_matrices[name]
            block_metrics[f"categorical:{name}"] = {
                "feature_count": field_matrix.shape[1],
                "weight": weights.categorical_weight,
                "applied_weight": scale,
                "nonzero_elements": int(field_matrix.nnz),
            }
        block_metrics["categorical"] = {
            "feature_count": feature_count,
            "weight": weights.categorical_weight,
            "applied_weight": scale,
            "nonzero_elements": int(categorical.nnz),
        }

    if numeric_fields:
        numeric_indices = [list(NUMERIC_FIELD_PATHS).index(name) for name in numeric_fields]
        numeric = blocks.numeric_matrix[:, numeric_indices].tocsr()
        scale = weights.numeric_weight / math.sqrt(len(numeric_fields))
        numeric.data *= np.float32(scale)
        matrix_blocks.append(numeric)
        for name in numeric_fields:
            field_matrix = blocks.numeric_matrices[name]
            feature_names.extend(blocks.numeric_names[name])
            block_metrics[f"numeric:{name}"] = {
                "feature_count": 1,
                "weight": weights.numeric_weight,
                "applied_weight": scale,
                "nonzero_elements": int(field_matrix.nnz),
            }
        block_metrics["numeric"] = {
            "feature_count": len(numeric_fields),
            "weight": weights.numeric_weight,
            "applied_weight": scale,
            "nonzero_elements": int(numeric.nnz),
        }

    result = hstack(matrix_blocks, format="csr", dtype=np.float32)
    result.sum_duplicates()
    result.eliminate_zeros()
    result.sort_indices()
    if result.shape[1] != len(feature_names):
        raise ValueError("Integrated feature names do not match output matrix columns.")
    return result, feature_names, block_metrics


def _matrix_metrics(
    name: str,
    matrix: csr_matrix,
    feature_blocks: dict[str, dict[str, Any]],
    compressed_size: int,
    execution_seconds: float,
) -> IntegrationMetrics:
    cell_count = matrix.shape[0] * matrix.shape[1]
    density = matrix.nnz / cell_count if cell_count else 0.0
    return IntegrationMetrics(
        name=name,
        rows=matrix.shape[0],
        columns=matrix.shape[1],
        nonzero_elements=int(matrix.nnz),
        density=density,
        sparsity_percent=(1.0 - density) * 100.0,
        csr_storage_size_bytes=_csr_storage_size(matrix),
        compressed_matrix_size_bytes=compressed_size,
        feature_blocks=feature_blocks,
        matrix_sha256=_matrix_sha256(matrix),
        execution_seconds=execution_seconds,
    )


def _baseline_metrics(
    name: str,
    baseline: csr_matrix,
    feature_count: int,
    compressed_size: int,
) -> IntegrationMetrics:
    return _matrix_metrics(
        name,
        baseline,
        {
            "tfidf": {
                "feature_count": feature_count,
                "weight": 1.0,
                "applied_weight": 1.0,
                "nonzero_elements": int(baseline.nnz),
            }
        },
        compressed_size,
        0.0,
    )


def _metrics_dict(metrics: IntegrationMetrics) -> dict[str, Any]:
    return {
        "name": metrics.name,
        "rows": metrics.rows,
        "columns": metrics.columns,
        "nonzero_elements": metrics.nonzero_elements,
        "density": metrics.density,
        "sparsity_percent": metrics.sparsity_percent,
        "csr_storage_size_bytes": metrics.csr_storage_size_bytes,
        "compressed_matrix_size_bytes": metrics.compressed_matrix_size_bytes,
        "feature_blocks": metrics.feature_blocks,
        "matrix_sha256": metrics.matrix_sha256,
        "execution_seconds": metrics.execution_seconds,
    }


def _manifest_hash(artifact_dir: Path) -> str:
    manifest_path = artifact_dir / "artifact_manifest.json"
    return _sha256_file(manifest_path)


def _verify_processed_metadata(
    metadata_path: Path,
    baseline_dataset: dict[str, Any],
) -> None:
    metadata = _read_json_object(metadata_path)
    output = metadata.get("output")
    if not isinstance(output, dict):
        raise ValueError("Processed dataset metadata is missing output identity.")
    for field in ("sha256", "record_count"):
        if output.get(field) != baseline_dataset.get(field):
            raise ValueError(
                f"Processed metadata {field} does not match the TF-IDF baseline."
            )
    if metadata.get("schema_version") != FEATURE_SCHEMA_VERSION:
        raise ValueError("Processed metadata has an unsupported feature schema.")
    input_metadata = metadata.get("input")
    if not isinstance(input_metadata, dict):
        raise ValueError("Processed metadata is missing source sample identity.")
    if input_metadata.get("sample_sha256") != baseline_dataset.get("sample_sha256"):
        raise ValueError("Processed sample checksum differs from TF-IDF baseline.")
    if input_metadata.get("selected_line_numbers_sha256") != baseline_dataset.get(
        "source_line_numbers_sha256"
    ):
        raise ValueError("Processed source-line identity differs from TF-IDF baseline.")


def _required_group(
    record: dict[str, Any],
    group_name: str,
    row_index: int,
) -> dict[str, Any]:
    value = record.get(group_name)
    if not isinstance(value, dict):
        raise ValueError(f"Processed row {row_index + 1} is missing {group_name!r}.")
    return value


def _metadata_integer(metadata: dict[str, Any], key: str) -> int:
    value = metadata.get(key)
    if not isinstance(value, int) or isinstance(value, bool) or value < 1:
        raise ValueError(f"TF-IDF metadata field {key!r} must be a positive integer.")
    return value


def _read_json_array(path: Path) -> list[Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, list):
        raise ValueError(f"Expected a JSON array in {path}.")
    return value


def _category_label(value: str | None) -> str:
    return _MISSING_CATEGORY if value is None else value


def encode_categorical_values(
    values: list[str | None],
    categories: list[str | None],
) -> tuple[np.ndarray, int, int]:
    """Map known categories to stable codes, keeping missing separate from unknown."""
    category_to_code = {value: index for index, value in enumerate(categories)}
    codes = np.full(len(values), -1, dtype=np.int32)
    missing_count = 0
    unknown_count = 0
    for index, value in enumerate(values):
        if value is None:
            missing_count += 1
            if value in category_to_code:
                codes[index] = category_to_code[value]
            continue
        if value in category_to_code:
            codes[index] = category_to_code[value]
        else:
            unknown_count += 1
    return codes, missing_count, unknown_count


def _validate_config(config: IntegrationConfig) -> None:
    for name, value in (
        ("text_weight", config.text_weight),
        ("categorical_weight", config.categorical_weight),
        ("numeric_weight", config.numeric_weight),
    ):
        if (
            not isinstance(value, (int, float))
            or isinstance(value, bool)
            or not math.isfinite(float(value))
            or value < 0
        ):
            raise ValueError(f"{name} must be a finite nonnegative number.")

