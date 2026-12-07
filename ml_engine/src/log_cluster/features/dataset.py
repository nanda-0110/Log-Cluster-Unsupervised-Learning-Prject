"""Generate and validate the canonical HDFS v1 processed JSONL dataset."""

import argparse
import hashlib
import json
import os
import platform
import tempfile
import time
from collections import Counter
from collections.abc import Mapping
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from itertools import zip_longest
from pathlib import Path
from typing import Any

from log_cluster.config.paths import (
    DEFAULT_FINAL_DATASET_DIR,
    DEFAULT_FINAL_DATASET_METADATA_PATH,
    DEFAULT_FINAL_DATASET_PATH,
    DEFAULT_FINAL_DATASET_VALIDATION_PATH,
    DEFAULT_SAMPLE_METADATA_PATH,
)
from log_cluster.features.extraction import (
    FEATURE_SCHEMA_VERSION,
    HdfsFeatureRecord,
    extract_hdfs_features,
)
from log_cluster.parsing.hdfs import (
    PARSER_VERSION,
    ParsedHdfsRecord,
    parse_hdfs_line,
)
from log_cluster.preprocessing.normalization import NORMALIZER_VERSION


@dataclass(frozen=True, slots=True)
class ProcessedDatasetResult:
    """Paths and stable output facts for a completed dataset generation."""

    dataset_path: Path
    metadata_path: Path
    validation_path: Path
    record_count: int
    output_sha256: str
    output_size_bytes: int
    duration_seconds: float


@dataclass(slots=True)
class _GenerationCounts:
    records: int = 0
    block_id_occurrences: int = 0
    endpoint_occurrences: int = 0
    normalized_messages_changed: int = 0
    event_categories: Counter[str] = field(default_factory=Counter)


@dataclass(frozen=True, slots=True)
class _PassResult:
    record_count: int
    source_line_numbers_sha256: str
    output_sha256: str
    output_size_bytes: int
    counts: _GenerationCounts


def generate_processed_dataset(
    sample_metadata_path: Path = DEFAULT_SAMPLE_METADATA_PATH,
    output_dir: Path = DEFAULT_FINAL_DATASET_DIR,
) -> ProcessedDatasetResult:
    """Build the canonical dataset without loading the complete sample in memory.

    Existing destination artifacts are never overwritten. The completed dataset
    is moved into place only after checksum, read-back, and repeat-run checks pass.
    """
    started_at = datetime.now(UTC)
    started_clock = time.perf_counter()
    sample_metadata_path = sample_metadata_path.resolve()
    output_dir = output_dir.resolve()
    dataset_path = output_dir / DEFAULT_FINAL_DATASET_PATH.name
    metadata_path = output_dir / DEFAULT_FINAL_DATASET_METADATA_PATH.name
    validation_path = output_dir / DEFAULT_FINAL_DATASET_VALIDATION_PATH.name
    _ensure_destinations_unused((dataset_path, metadata_path, validation_path))

    sample_metadata = _load_json_object(sample_metadata_path)
    sample_path, expected_sample_hash, expected_count, expected_line_hash = (
        _read_sample_metadata(sample_metadata, sample_metadata_path)
    )
    expected_sample_hash_actual, sample_size_bytes = _sha256_file(sample_path)
    if expected_sample_hash_actual != expected_sample_hash:
        raise ValueError(
            "Sample checksum does not match sampling metadata: "
            f"expected {expected_sample_hash}, got {expected_sample_hash_actual}."
        )

    output_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(
        prefix=".processed-dataset-first-",
        dir=output_dir,
    ) as first_temp:
        first_temp_path = Path(first_temp) / DEFAULT_FINAL_DATASET_PATH.name
        first_pass = _generate_once(
            sample_path,
            first_temp_path,
            expected_count,
            expected_line_hash,
        )
        readback = _validate_readback(
            sample_path,
            first_temp_path,
            expected_count,
            expected_line_hash,
        )
        sample_hash_after_readback, _ = _sha256_file(sample_path)
        if sample_hash_after_readback != expected_sample_hash:
            raise ValueError("Source sample checksum changed during generation.")

        with tempfile.TemporaryDirectory(
            prefix=".processed-dataset-repeat-", dir=output_dir
        ) as repeat_temp:
            repeat_path = Path(repeat_temp) / DEFAULT_FINAL_DATASET_PATH.name
            repeat_pass = _generate_once(
                sample_path,
                repeat_path,
                expected_count,
                expected_line_hash,
            )
            sample_hash_after_repeat, _ = _sha256_file(sample_path)
            if sample_hash_after_repeat != expected_sample_hash:
                raise ValueError("Source sample checksum changed during repeat generation.")
            if repeat_pass.output_sha256 != first_pass.output_sha256:
                raise ValueError("Repeat-run dataset checksum differs from the first run.")

        if readback.output_sha256 != first_pass.output_sha256:
            raise ValueError("Streaming read-back checksum differs from generated output.")
        if readback.record_count != expected_count:
            raise ValueError(
                f"Read-back record count mismatch: expected {expected_count}, "
                f"got {readback.record_count}."
            )

        os.replace(first_temp_path, dataset_path)

    final_sample_hash, _ = _sha256_file(sample_path)
    if final_sample_hash != expected_sample_hash:
        raise ValueError("Source sample checksum changed before final metadata creation.")
    final_output_hash, output_size_bytes = _sha256_file(dataset_path)
    if final_output_hash != first_pass.output_sha256:
        raise ValueError("Final dataset checksum differs from the validated temporary output.")

    duration_seconds = round(time.perf_counter() - started_clock, 6)
    completed_at = datetime.now(UTC)
    checks = {
        "sample_checksum_matched_before_processing": True,
        "sample_checksum_unchanged_after_processing": True,
        "input_record_count_matches_metadata": first_pass.record_count == expected_count,
        "output_record_count_matches_metadata": readback.record_count == expected_count,
        "source_line_numbers_present": True,
        "source_line_numbers_unique_and_ordered": True,
        "source_line_numbers_hash_matches_metadata": (
            first_pass.source_line_numbers_sha256 == expected_line_hash
        ),
        "parser_fields_match_sample": True,
        "raw_lines_and_original_messages_preserved": True,
        "block_ids_and_endpoints_consistent": True,
        "feature_types_match_schema": readback.feature_types_valid,
        "normalized_messages_deterministic": (
            repeat_pass.output_sha256 == first_pass.output_sha256
        ),
        "output_read_back_streaming": True,
        "read_back_checksum_matches_output": (
            readback.output_sha256 == first_pass.output_sha256
        ),
        "original_hdfs_source_not_opened_by_generator": True,
    }
    if not all(checks.values()):
        raise RuntimeError("Processed dataset validation did not pass.")

    validation_data: dict[str, Any] = {
        "validation_passed": True,
        "sample_records_expected": expected_count,
        "sample_records_processed": first_pass.record_count,
        "output_records_read_back": readback.record_count,
        "missing_source_line_numbers": 0,
        "duplicate_source_line_numbers": 0,
        "reordered_source_line_numbers": 0,
        "parser_malformed_records": 0,
        "blank_sample_records": 0,
        "stored_parser_field_mismatches": 0,
        "raw_line_mismatches": 0,
        "original_message_mismatches": 0,
        "block_id_consistency_mismatches": 0,
        "endpoint_consistency_mismatches": 0,
        "feature_type_mismatches": 0,
        "normalized_message_mismatches": 0,
        "sample_checksum_before": expected_sample_hash_actual,
        "sample_checksum_after": final_sample_hash,
        "source_line_numbers_sha256": first_pass.source_line_numbers_sha256,
        "output_sha256_generated": first_pass.output_sha256,
        "output_sha256_read_back": readback.output_sha256,
        "repeat_run_output_sha256": repeat_pass.output_sha256,
        "output_size_bytes": output_size_bytes,
        "metrics": {
            "block_id_occurrences": first_pass.counts.block_id_occurrences,
            "endpoint_occurrences": first_pass.counts.endpoint_occurrences,
            "normalized_messages_changed": first_pass.counts.normalized_messages_changed,
            "event_category_counts": dict(sorted(first_pass.counts.event_categories.items())),
        },
        "checks": checks,
    }
    _write_json(validation_path, validation_data)
    validation_sha256, validation_size_bytes = _sha256_file(validation_path)

    metadata_data: dict[str, Any] = {
        "dataset": "LogHub HDFS v1 canonical processed dataset",
        "schema_version": FEATURE_SCHEMA_VERSION,
        "input": {
            "sample_metadata_path": str(sample_metadata_path),
            "sample_path": str(sample_path),
            "sample_sha256": expected_sample_hash_actual,
            "sample_size_bytes": sample_size_bytes,
            "sample_record_count": expected_count,
            "sampling_algorithm": sample_metadata.get("sampling_algorithm"),
            "random_seed": sample_metadata.get("random_seed"),
            "selected_line_numbers_sha256": expected_line_hash,
            "original_source": {
                "path": sample_metadata.get("source_path"),
                "sha256": sample_metadata.get("source_sha256"),
                "size_bytes": sample_metadata.get("source_size_bytes"),
                "opened_by_this_generation": False,
            },
        },
        "output": {
            "path": str(dataset_path),
            "format": "jsonl",
            "encoding": "UTF-8",
            "size_bytes": output_size_bytes,
            "record_count": readback.record_count,
            "sha256": final_output_hash,
            "format_selection_reason": (
                "Neither pyarrow nor fastparquet is installed in the existing "
                "ML-engine environment; JSONL preserves streaming without adding dependencies."
            ),
        },
        "processing": {
            "started_at_utc": started_at.isoformat(),
            "completed_at_utc": completed_at.isoformat(),
            "duration_seconds": duration_seconds,
            "python_version": platform.python_version(),
        },
        "components": {
            "parser": PARSER_VERSION,
            "normalizer": NORMALIZER_VERSION,
            "feature_extractor": FEATURE_SCHEMA_VERSION,
        },
        "validation": {
            "passed": True,
            "path": str(validation_path),
            "sha256": validation_sha256,
            "size_bytes": validation_size_bytes,
        },
    }
    _write_json(metadata_path, metadata_data)
    return ProcessedDatasetResult(
        dataset_path=dataset_path,
        metadata_path=metadata_path,
        validation_path=validation_path,
        record_count=readback.record_count,
        output_sha256=final_output_hash,
        output_size_bytes=output_size_bytes,
        duration_seconds=duration_seconds,
    )


def _generate_once(
    sample_path: Path,
    output_path: Path,
    expected_count: int,
    expected_line_hash: str,
) -> _PassResult:
    digest = hashlib.sha256()
    line_digest = hashlib.sha256()
    size_bytes = 0
    previous_line_number = 0
    counts = _GenerationCounts()

    with sample_path.open("rb") as source, output_path.open("wb") as output:
        for sample_index, sample_line in enumerate(source, start=1):
            if not sample_line.strip():
                raise ValueError(f"Blank sample JSONL row at row {sample_index}.")
            sample_record = _decode_sample_record(sample_line, sample_index)
            parsed = _parse_sample_record(sample_record, sample_index)
            line_number = parsed.line_number
            if line_number <= previous_line_number:
                raise ValueError(
                    "Sample source line numbers are duplicated or reordered at "
                    f"sample row {sample_index} (line {line_number})."
                )
            previous_line_number = line_number
            line_digest.update(f"{line_number}\n".encode("ascii"))

            features = extract_hdfs_features(parsed)
            payload = _serialize_features(features)
            output.write(payload)
            digest.update(payload)
            size_bytes += len(payload)
            counts.records += 1
            counts.block_id_occurrences += features.numeric.block_id_count
            counts.endpoint_occurrences += features.numeric.ip_endpoint_count
            counts.normalized_messages_changed += (
                features.text.normalized_message != features.text.original_message
            )
            counts.event_categories[features.categorical.event_category] += 1

    line_hash = line_digest.hexdigest()
    if counts.records != expected_count:
        raise ValueError(
            f"Sample record count mismatch: expected {expected_count}, got {counts.records}."
        )
    if line_hash != expected_line_hash:
        raise ValueError("Selected source line number hash does not match sample metadata.")
    return _PassResult(
        record_count=counts.records,
        source_line_numbers_sha256=line_hash,
        output_sha256=digest.hexdigest(),
        output_size_bytes=size_bytes,
        counts=counts,
    )


@dataclass(frozen=True, slots=True)
class _ReadbackResult:
    record_count: int
    output_sha256: str
    feature_types_valid: bool


def _validate_readback(
    sample_path: Path,
    output_path: Path,
    expected_count: int,
    expected_line_hash: str,
) -> _ReadbackResult:
    output_digest = hashlib.sha256()
    line_digest = hashlib.sha256()
    record_count = 0
    previous_line_number = 0
    with sample_path.open("rb") as source, output_path.open("rb") as output:
        for record_index, (sample_line, output_line) in enumerate(
            zip_longest(source, output),
            start=1,
        ):
            if sample_line is None or output_line is None:
                raise ValueError("Input and output record counts differ during read-back.")
            if not sample_line.strip():
                raise ValueError(f"Blank sample JSONL row at row {record_index}.")
            sample_record = _decode_sample_record(sample_line, record_index)
            parsed = _parse_sample_record(sample_record, record_index)
            if parsed.line_number <= previous_line_number:
                raise ValueError("Source line numbers are duplicated or reordered on read-back.")
            previous_line_number = parsed.line_number
            line_digest.update(f"{parsed.line_number}\n".encode("ascii"))

            try:
                decoded_output = json.loads(output_line)
            except json.JSONDecodeError as error:
                raise ValueError(
                    f"Output row {record_index} is not valid JSON."
                ) from error
            _validate_feature_json(decoded_output, record_index)
            expected_output_line = _serialize_features(
                extract_hdfs_features(parsed)
            )
            if output_line != expected_output_line:
                raise ValueError(
                    f"Output row {record_index} differs from deterministic extraction."
                )
            output_digest.update(output_line)
            record_count += 1

    if record_count != expected_count:
        raise ValueError(
            f"Output read-back count mismatch: expected {expected_count}, got {record_count}."
        )
    if line_digest.hexdigest() != expected_line_hash:
        raise ValueError("Read-back source line number hash differs from sample metadata.")
    return _ReadbackResult(
        record_count=record_count,
        output_sha256=output_digest.hexdigest(),
        feature_types_valid=True,
    )


def _decode_sample_record(sample_line: bytes, sample_index: int) -> dict[str, Any]:
    try:
        value = json.loads(sample_line)
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise ValueError(f"Sample row {sample_index} is not valid UTF-8 JSON.") from error
    if not isinstance(value, dict):
        raise ValueError(f"Sample row {sample_index} must contain a JSON object.")
    return value


def _parse_sample_record(
    sample_record: Mapping[str, Any],
    sample_index: int,
) -> ParsedHdfsRecord:
    line_number = sample_record.get("line_number")
    raw_line = sample_record.get("raw_line")
    if not isinstance(line_number, int) or isinstance(line_number, bool) or line_number < 1:
        raise ValueError(f"Sample row {sample_index} has no valid source line number.")
    if not isinstance(raw_line, str):
        raise ValueError(f"Sample row {sample_index} has no string raw_line.")
    parsed = parse_hdfs_line(raw_line.encode("utf-8"), line_number)
    if not isinstance(parsed, ParsedHdfsRecord):
        raise ValueError(
            f"Sample row {sample_index}, source line {line_number}, is not a valid HDFS record."
        )

    for field_name in (
        "line_number",
        "date_token",
        "time_token",
        "timestamp_text",
        "integer_field",
        "severity",
        "logger",
        "message",
        "raw_line",
    ):
        if sample_record.get(field_name) != getattr(parsed, field_name):
            raise ValueError(
                f"Sample row {sample_index} stored field {field_name!r} "
                "does not match its raw_line."
            )
    stored_block_ids = sample_record.get("block_ids")
    if stored_block_ids is not None and stored_block_ids != list(parsed.block_ids):
        raise ValueError(
            f"Sample row {sample_index} stored block IDs do not match its raw_line."
        )
    return parsed


def _serialize_features(features: HdfsFeatureRecord) -> bytes:
    value = asdict(features)
    encoded = json.dumps(
        value,
        ensure_ascii=False,
        allow_nan=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    return f"{encoded}\n".encode()


def _validate_feature_json(value: Any, record_index: int) -> None:
    if not isinstance(value, dict):
        raise ValueError(f"Output row {record_index} must be a JSON object.")
    if value.get("schema_version") != FEATURE_SCHEMA_VERSION:
        raise ValueError(f"Output row {record_index} has the wrong schema version.")

    source = _require_object(value.get("source"), "source", record_index)
    parsed = _require_object(value.get("parsed"), "parsed", record_index)
    text = _require_object(value.get("text"), "text", record_index)
    categorical = _require_object(
        value.get("categorical"),
        "categorical",
        record_index,
    )
    numeric = _require_object(value.get("numeric"), "numeric", record_index)
    optional = _require_object(value.get("optional"), "optional", record_index)
    if not _is_positive_integer(source.get("line_number")):
        raise ValueError(f"Output row {record_index} has an invalid source line number.")
    _require_strings(source, ("raw_line",), record_index)
    _require_strings(
        parsed,
        ("date_token", "time_token", "timestamp_text", "integer_field", "severity", "logger"),
        record_index,
    )
    if not _string_list(parsed.get("block_ids")):
        raise ValueError(f"Output row {record_index} has invalid block IDs.")
    _require_strings(
        text,
        ("original_message", "cleaned_message", "normalized_message"),
        record_index,
    )
    if not isinstance(categorical.get("event_category"), str):
        raise ValueError(f"Output row {record_index} has an invalid event category.")
    for name in ("operation_name", "responder_token"):
        if categorical.get(name) is not None and not isinstance(categorical.get(name), str):
            raise ValueError(f"Output row {record_index} has an invalid {name}.")
    for name in (
        "message_character_length",
        "whitespace_token_count",
        "block_id_count",
        "ip_endpoint_count",
    ):
        if not _is_nonnegative_integer(numeric.get(name)):
            raise ValueError(f"Output row {record_index} has invalid numeric field {name}.")
    numeric_attributes = numeric.get("numeric_attributes")
    if not isinstance(numeric_attributes, list):
        raise ValueError(f"Output row {record_index} has invalid numeric attributes.")
    for attribute in numeric_attributes:
        if not isinstance(attribute, dict):
            raise ValueError(f"Output row {record_index} has a malformed numeric attribute.")
        _require_strings(attribute, ("name", "raw_value", "context"), record_index)
        if not _is_nonnegative_integer(attribute.get("value")):
            raise ValueError(f"Output row {record_index} has an invalid numeric value.")
        if attribute.get("unit") is not None and not isinstance(attribute.get("unit"), str):
            raise ValueError(f"Output row {record_index} has an invalid numeric unit.")
    endpoints = optional.get("ip_endpoints")
    if not isinstance(endpoints, list):
        raise ValueError(f"Output row {record_index} has invalid endpoint attributes.")
    for endpoint in endpoints:
        if not isinstance(endpoint, dict):
            raise ValueError(f"Output row {record_index} has a malformed endpoint.")
        _require_strings(endpoint, ("address", "raw_token"), record_index)
        if endpoint.get("port") is not None and not isinstance(endpoint.get("port"), str):
            raise ValueError(f"Output row {record_index} has an invalid endpoint port.")
        if endpoint.get("context_label") is not None and not isinstance(
            endpoint.get("context_label"), str
        ):
            raise ValueError(f"Output row {record_index} has an invalid endpoint context.")
        if not isinstance(endpoint.get("leading_slash"), bool):
            raise ValueError(f"Output row {record_index} has an invalid slash flag.")
    if numeric.get("block_id_count") != len(parsed["block_ids"]):
        raise ValueError(f"Output row {record_index} has inconsistent block ID count.")
    if numeric.get("ip_endpoint_count") != len(endpoints):
        raise ValueError(f"Output row {record_index} has inconsistent endpoint count.")


def _require_strings(value: Mapping[str, Any], names: tuple[str, ...], record_index: int) -> None:
    for name in names:
        if not isinstance(value.get(name), str):
            raise ValueError(f"Output row {record_index} has an invalid string field {name}.")


def _require_object(value: Any, name: str, record_index: int) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ValueError(f"Output row {record_index} has an invalid {name} schema group.")
    return value


def _string_list(value: Any) -> bool:
    return isinstance(value, list) and all(isinstance(item, str) for item in value)


def _is_positive_integer(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value > 0


def _is_nonnegative_integer(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def _read_sample_metadata(
    metadata: Mapping[str, Any],
    metadata_path: Path,
) -> tuple[Path, str, int, str]:
    output_paths = metadata.get("output_paths")
    if not isinstance(output_paths, dict):
        raise ValueError(f"Sampling metadata has no output_paths object: {metadata_path}")
    sample_path_value = output_paths.get("sample")
    sample_hash = metadata.get("sample_sha256")
    sample_count = metadata.get("sample_size_selected")
    line_hash = metadata.get("selected_line_numbers_sha256")
    if not isinstance(sample_path_value, str):
        raise ValueError("Sampling metadata has no sample path.")
    if not isinstance(sample_hash, str) or not isinstance(line_hash, str):
        raise ValueError("Sampling metadata is missing sample or source-line hashes.")
    if (
        not isinstance(sample_count, int)
        or isinstance(sample_count, bool)
        or sample_count < 1
    ):
        raise ValueError("Sampling metadata has an invalid selected sample count.")
    sample_path = Path(sample_path_value)
    if not sample_path.is_absolute():
        sample_path = metadata_path.parent / sample_path
    if not sample_path.is_file():
        raise FileNotFoundError(f"Sample file does not exist: {sample_path}")
    return sample_path.resolve(), sample_hash, sample_count, line_hash


def _load_json_object(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as error:
        raise ValueError(f"Could not load JSON metadata from {path}.") from error
    if not isinstance(value, dict):
        raise ValueError(f"JSON metadata must be an object: {path}")
    return value


def _sha256_file(path: Path) -> tuple[str, int]:
    digest = hashlib.sha256()
    size_bytes = 0
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
            size_bytes += len(chunk)
    return digest.hexdigest(), size_bytes


def _ensure_destinations_unused(paths: tuple[Path, ...]) -> None:
    existing = [path for path in paths if path.exists()]
    if existing:
        joined = ", ".join(str(path) for path in existing)
        raise FileExistsError(f"Refusing to overwrite processed dataset artifacts: {joined}")


def _write_json(path: Path, value: Mapping[str, Any]) -> None:
    encoded = json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    path.write_text(encoded, encoding="utf-8", newline="\n")


def main(argv: list[str] | None = None) -> int:
    """Generate the canonical dataset from the configured sample metadata."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--sample-metadata",
        type=Path,
        default=DEFAULT_SAMPLE_METADATA_PATH,
        help="Path to the existing reservoir sample metadata JSON.",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=DEFAULT_FINAL_DATASET_DIR,
        help="New directory for the canonical processed dataset and metadata.",
    )
    arguments = parser.parse_args(argv)
    result = generate_processed_dataset(arguments.sample_metadata, arguments.output_dir)
    print(
        json.dumps(
            {
                "dataset_path": str(result.dataset_path),
                "metadata_path": str(result.metadata_path),
                "validation_path": str(result.validation_path),
                "record_count": result.record_count,
                "output_sha256": result.output_sha256,
                "output_size_bytes": result.output_size_bytes,
                "duration_seconds": result.duration_seconds,
            },
            indent=2,
            sort_keys=True,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
