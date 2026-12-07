"""Streaming data-quality audit for the deterministic HDFS v1 sample."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import tempfile
from collections import Counter
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, fields
from pathlib import Path
from typing import Any, Protocol, TypedDict, get_args, get_origin, get_type_hints

from log_cluster.analytics._spill_counter import SpillCounter
from log_cluster.analytics.profiling import normalize_message_template
from log_cluster.config.paths import (
    DEFAULT_DATA_QUALITY_REPORT_PATH,
    DEFAULT_QUALITY_DIR,
    DEFAULT_SAMPLE_METADATA_PATH,
)
from log_cluster.parsing.hdfs import MalformedHdfsRecord, ParsedHdfsRecord, parse_hdfs_line

_FIELD_NAMES = tuple(field.name for field in fields(ParsedHdfsRecord))
_FIELD_TYPES = get_type_hints(ParsedHdfsRecord)
_SEMANTIC_FIELDS = (
    "date_token",
    "time_token",
    "timestamp_text",
    "integer_field",
    "severity",
    "logger",
    "message",
)
_SEVERITY_SHAPE = re.compile(r"^[A-Z][A-Z0-9_]*$")
_LOGGER_SHAPE = re.compile(r"^[A-Za-z_$][A-Za-z0-9_.$]*$")
_DATE_SHAPE = re.compile(r"^[0-9]{6}$")
_TIME_SHAPE = re.compile(r"^[0-9]{6}$")
_BLOCK_CANDIDATE = re.compile(r"\bblk_[A-Za-z0-9_-]*", re.IGNORECASE)
_VALID_BLOCK_ID = re.compile(r"blk_-?\d+", re.IGNORECASE)
_BLOCK_BUCKETS = ("zero", "one", "multiple", "unknown")
_SPILL_LIMIT = 20_000
_TOP_VALUE_COUNT = 20
_TOP_VARIANT_COUNT = 3
_OPTIONAL_FIELDS: frozenset[str] = frozenset()
_EMPTY_ALLOWED_FIELDS: frozenset[str] = frozenset({"message"})
_REVIEW_RISK_CATEGORIES = ("BLOCK_ID", "IP", "PORT", "PATH", "JOB_ID", "NUMBER")


@dataclass(frozen=True, slots=True)
class QualityArtifacts:
    """Files written by the data-quality audit."""

    summary_path: Path
    field_quality_path: Path
    duplicate_analysis_path: Path
    timestamp_quality_path: Path
    block_id_quality_path: Path
    template_collision_path: Path
    report_path: Path


@dataclass(slots=True)
class _FieldCounts:
    missing: int = 0
    null: int = 0
    empty_string: int = 0
    whitespace_only: int = 0
    type_mismatch: int = 0


class _Digest(Protocol):
    def update(self, data: bytes, /) -> None: ...


class _CsvWriter(Protocol):
    def writerow(self, row: Iterable[Any], /) -> Any: ...


class VerifiedSample(TypedDict):
    sha256: str
    records: int


class FieldQualityRow(TypedDict):
    field: str
    required: bool
    empty_value_allowed: bool
    missing_count: int
    missing_percentage: float
    null_count: int
    null_percentage: float
    empty_string_count: int
    empty_string_percentage: float
    whitespace_only_count: int
    whitespace_only_percentage: float
    type_mismatch_count: int
    type_mismatch_percentage: float


class FrequencyRow(TypedDict):
    value: str
    count: int
    percentage: float


class ValueShapeSummary(TypedDict):
    distinct_values: int
    top_values: list[FrequencyRow]


class ValueQualitySummary(TypedDict):
    distinct_values: int
    unexpected_shape: ValueShapeSummary
    top_values: list[FrequencyRow]


class CounterStats(TypedDict):
    distinct_values: int
    total_occurrences: int
    top: list[tuple[str, int]]


class QualityScanState(TypedDict):
    records_read: int
    invalid_json_records: int
    non_object_json_records: int
    extra_field_records: int
    raw_line_valid_records: int
    raw_line_roundtrip_success: int
    raw_line_roundtrip_failures: int
    message_consistent: int
    message_inconsistent: int
    message_string_records: int
    parser_rejections: int
    invalid_source_line_number: int
    nonincreasing_source_line_number: int
    previous_source_line_number: int | None
    records_with_malformed_block_ids: int
    block_candidate_record_counts: dict[str, int]
    valid_block_record_counts: dict[str, int]
    valid_timestamps: int
    invalid_timestamps: int
    ambiguous_leap_days: int
    timestamp_issue_counts: Counter[str]
    previous_timestamp: tuple[str, str] | None
    out_of_order_pairs: int
    equal_adjacent_pairs: int
    increasing_adjacent_pairs: int
    valid_adjacent_comparisons: int


class QualitySample(TypedDict):
    metadata_path: str
    sample_path: str
    sample_records: int
    sample_sha256: str
    sample_sha256_matches_metadata: bool
    selected_line_numbers_sha256_matches_metadata: bool
    random_seed: int
    sampling_algorithm: str


class SeverityLoggerValidation(TypedDict):
    severity_distinct_values: int
    severity_values_with_unexpected_shape: ValueShapeSummary
    severity_top_20: list[FrequencyRow]
    logger_distinct_values: int
    logger_values_outside_observed_shape: ValueShapeSummary
    logger_top_20: list[FrequencyRow]
    severity_value_frequencies_streamed_separately: bool
    logger_value_frequencies_streamed_separately: bool
    allowlist_note: str


class DuplicateAnalysis(TypedDict):
    sample_records: int
    exact_raw_log_records: DuplicateMetrics
    duplicate_parsed_record_content: DuplicateMetrics
    interpretation: str


class QualitySummary(TypedDict):
    sample: QualitySample
    field_quality: list[FieldQualityRow]
    severity_logger_validation: SeverityLoggerValidation
    duplicate_analysis: DuplicateAnalysis
    timestamp_quality: TimestampQuality
    block_id_quality: BlockQuality
    parser_integrity: ParserIntegrity
    template_collision_analysis: TemplateCollisionSummary
    memory_note: str


class QualityMetadata(TypedDict):
    output_paths: dict[str, object]
    selected_record_count: int
    sample_sha256: str
    selected_line_numbers_sha256: str
    random_seed: int
    sampling_algorithm: str


class DuplicateMetrics(TypedDict):
    distinct_values: int
    duplicate_groups: int
    records_in_duplicate_groups: int
    duplicate_excess_records: int
    records_in_duplicate_groups_percentage: float
    duplicate_excess_percentage: float


class TimestampQuality(TypedDict):
    sample_records: int
    valid_timestamps: int
    invalid_timestamps: int
    invalid_timestamp_records: int
    issue_counts: dict[str, int]
    ambiguous_leap_day_records: int
    earliest_token: str | None
    latest_token: str | None
    out_of_order_adjacent_pairs: int
    equal_adjacent_pairs: int
    increasing_adjacent_pairs: int
    valid_adjacent_comparisons: int
    duplicate_timestamp_groups: int
    records_in_duplicate_timestamp_groups: int
    duplicate_timestamp_excess_records: int
    ordering_basis: str
    timezone_note: str


class BlockQuality(TypedDict):
    sample_records: int
    records_by_block_like_token_count: dict[str, int]
    records_by_valid_block_id_count: dict[str, int]
    records_with_malformed_looking_ids: int
    valid_block_id_occurrences: int
    distinct_valid_block_ids: int
    top_valid_block_ids: list[FrequencyRow]
    malformed_block_id_occurrences: int
    distinct_malformed_block_tokens: int
    top_malformed_block_tokens: list[FrequencyRow]
    validation_rule: str
    interpretation: str


class ParserIntegrity(TypedDict):
    sample_records: int
    valid_raw_line_records: int
    raw_line_roundtrip_success_records: int
    raw_line_roundtrip_failure_records: int
    message_consistent_records: int
    message_inconsistent_records: int
    parser_rejection_records: int
    parser_rejection_reasons: dict[str, int]
    parsed_field_mismatch_counts: dict[str, int]
    invalid_json_records: int
    non_object_json_records: int
    invalid_source_line_number_records: int
    repeated_or_nonincreasing_source_line_numbers: int
    selected_line_numbers_sha256_matches_metadata: bool
    source_crosscheck_performed: bool
    source_crosscheck_note: str


class CollisionVariant(TypedDict):
    message: str
    count: int


class CollisionExample(TypedDict):
    template: str
    record_count: int
    distinct_original_messages: int
    normalization_categories: list[str]
    review_reason: str
    representative_original_messages: list[CollisionVariant]


class TemplateCollisionSummary(TypedDict):
    normalized_template_count: int
    templates_with_multiple_original_messages: int
    potential_over_normalization_template_count: int
    templates_with_single_original_message: int
    maximum_original_message_variants: int
    potential_over_normalization_examples: list[CollisionExample]


def audit_sample(
    metadata_path: Path = DEFAULT_SAMPLE_METADATA_PATH,
    output_dir: Path = DEFAULT_QUALITY_DIR,
    report_path: Path = DEFAULT_DATA_QUALITY_REPORT_PATH,
    *,
    spill_unique_limit: int = _SPILL_LIMIT,
) -> QualityArtifacts:
    """Audit the sample identified by metadata without accessing the raw source."""
    if spill_unique_limit < 1:
        raise ValueError("spill_unique_limit must be greater than zero.")

    metadata_path = metadata_path.resolve()
    metadata = _load_metadata(metadata_path)
    sample_path = _sample_from_metadata(metadata, metadata_path)
    verified_sample = _verify_sample(sample_path, metadata)

    output_dir = output_dir.resolve()
    report_path = report_path.resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    artifacts = QualityArtifacts(
        summary_path=output_dir / "data_quality_summary.json",
        field_quality_path=output_dir / "field_quality.csv",
        duplicate_analysis_path=output_dir / "duplicate_analysis.json",
        timestamp_quality_path=output_dir / "timestamp_quality.json",
        block_id_quality_path=output_dir / "block_id_quality.json",
        template_collision_path=output_dir / "template_collision_report.csv",
        report_path=report_path,
    )

    with tempfile.TemporaryDirectory(
        prefix=".quality-work-",
        dir=output_dir,
    ) as temporary_directory:
        work_dir = Path(temporary_directory)
        counters = _make_counters(work_dir, spill_unique_limit)
        state = _new_scan_state()
        field_counts = {name: _FieldCounts() for name in _FIELD_NAMES}
        line_numbers_digest = hashlib.sha256()
        sample_digest = hashlib.sha256()

        with sample_path.open("rb") as source:
            for record_index, raw_record in enumerate(source, start=1):
                sample_digest.update(raw_record)
                state["records_read"] += 1
                _process_record(
                    raw_record,
                    record_index,
                    field_counts,
                    counters,
                    state,
                    line_numbers_digest,
                )

        if state["records_read"] != metadata["selected_record_count"]:
            raise ValueError(
                f"Sample contains {state['records_read']} records; metadata declares "
                f"{metadata['selected_record_count']}."
            )
        if sample_digest.hexdigest() != verified_sample["sha256"]:
            raise ValueError("Sample changed between checksum verification and audit.")

        sample_count = state["records_read"]
        field_rows = _field_quality_rows(field_counts, sample_count)
        raw_duplicates = _duplicate_metrics(counters["raw_records"], sample_count)
        parsed_duplicates = _duplicate_metrics(counters["parsed_records"], sample_count)
        timestamp_quality = _build_timestamp_quality(
            counters["timestamps"],
            state,
            sample_count,
        )
        severity_summary = _summarize_values(
            counters["severity_values"],
            counters["unexpected_severities"],
            sample_count,
        )
        logger_summary = _summarize_values(
            counters["logger_values"],
            counters["unexpected_loggers"],
            sample_count,
        )
        block_quality = _build_block_quality(
            counters["valid_block_ids"],
            counters["malformed_block_tokens"],
            state,
            sample_count,
        )
        parser_integrity = _build_parser_integrity(
            counters["parser_rejection_reasons"],
            counters["parsed_field_mismatches"],
            state,
            line_numbers_digest.hexdigest() == metadata["selected_line_numbers_sha256"],
            sample_count,
        )
        collision_summary = _write_template_collision_report(
            artifacts.template_collision_path,
            counters["template_message_pairs"],
            state["message_string_records"],
        )
        duplicate_payload: DuplicateAnalysis = {
            "sample_records": sample_count,
            "exact_raw_log_records": raw_duplicates,
            "duplicate_parsed_record_content": parsed_duplicates,
            "interpretation": (
                "Duplicate counts are reported only; legitimate repeated events "
                "remain in the sample and no records are removed. Parsed-content "
                "identity is derived by reparsing raw_line, excluding provenance "
                "and raw-line formatting."
            ),
        }
        summary: QualitySummary = {
            "sample": {
                "metadata_path": str(metadata_path),
                "sample_path": str(sample_path),
                "sample_records": sample_count,
                "sample_sha256": verified_sample["sha256"],
                "sample_sha256_matches_metadata": True,
                "selected_line_numbers_sha256_matches_metadata": (
                    line_numbers_digest.hexdigest() == metadata["selected_line_numbers_sha256"]
                ),
                "random_seed": metadata["random_seed"],
                "sampling_algorithm": metadata["sampling_algorithm"],
            },
            "field_quality": field_rows,
            "severity_logger_validation": {
                "severity_distinct_values": severity_summary["distinct_values"],
                "severity_values_with_unexpected_shape": (severity_summary["unexpected_shape"]),
                "severity_top_20": severity_summary["top_values"],
                "logger_distinct_values": logger_summary["distinct_values"],
                "logger_values_outside_observed_shape": (logger_summary["unexpected_shape"]),
                "logger_top_20": logger_summary["top_values"],
                "severity_value_frequencies_streamed_separately": True,
                "logger_value_frequencies_streamed_separately": True,
                "allowlist_note": (
                    "No closed severity or logger allowlist is assumed. Shape "
                    "checks identify only values outside the parser-observed syntax."
                ),
            },
            "duplicate_analysis": duplicate_payload,
            "timestamp_quality": timestamp_quality,
            "block_id_quality": block_quality,
            "parser_integrity": parser_integrity,
            "template_collision_analysis": collision_summary,
            "memory_note": (
                "The JSONL sample was streamed. Exact string counts were spilled "
                "to sorted temporary files; only bounded top examples and per-field "
                "counters were retained."
            ),
        }

        _write_field_quality_csv(artifacts.field_quality_path, field_rows)
        _write_json(artifacts.duplicate_analysis_path, duplicate_payload)
        _write_json(artifacts.timestamp_quality_path, timestamp_quality)
        _write_json(artifacts.block_id_quality_path, block_quality)
        _write_quality_summary_json(
            artifacts.summary_path,
            summary,
            counters["severity_values"],
            counters["logger_values"],
            sample_count,
        )
        _write_quality_report(
            artifacts.report_path,
            summary=summary,
            severity_summary=severity_summary,
            logger_summary=logger_summary,
            collision_summary=collision_summary,
        )

    return artifacts


def _load_metadata(metadata_path: Path) -> QualityMetadata:
    try:
        metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise ValueError(f"Could not read sampling metadata: {metadata_path}") from error
    if not isinstance(metadata, dict):
        raise ValueError("Sampling metadata must be a JSON object.")
    output_paths = metadata.get("output_paths")
    if not isinstance(output_paths, dict):
        raise ValueError("Sampling metadata does not contain output_paths.")
    required: dict[str, type] = {
        "selected_record_count": int,
        "sample_sha256": str,
        "selected_line_numbers_sha256": str,
        "random_seed": int,
        "sampling_algorithm": str,
    }
    for key, expected_type in required.items():
        if not isinstance(metadata.get(key), expected_type):
            raise ValueError(f"Sampling metadata has an invalid or missing {key}.")
    return {
        "output_paths": output_paths,
        "selected_record_count": metadata["selected_record_count"],
        "sample_sha256": metadata["sample_sha256"],
        "selected_line_numbers_sha256": metadata["selected_line_numbers_sha256"],
        "random_seed": metadata["random_seed"],
        "sampling_algorithm": metadata["sampling_algorithm"],
    }


def _sample_from_metadata(metadata: QualityMetadata, metadata_path: Path) -> Path:
    sample_value = metadata["output_paths"].get("sample")
    if not isinstance(sample_value, str):
        raise ValueError("Sampling metadata does not identify its JSONL sample.")
    sample_path = Path(sample_value)
    if not sample_path.is_absolute():
        sample_path = metadata_path.parent / sample_path
    sample_path = sample_path.resolve()
    if not sample_path.is_file():
        raise FileNotFoundError(f"Sample referenced by metadata does not exist: {sample_path}")
    return sample_path


def _verify_sample(sample_path: Path, metadata: QualityMetadata) -> VerifiedSample:
    digest = hashlib.sha256()
    line_count = 0
    last_byte = b""
    with sample_path.open("rb") as source:
        while chunk := source.read(1024 * 1024):
            digest.update(chunk)
            line_count += chunk.count(b"\n")
            last_byte = chunk[-1:]
    if last_byte and last_byte != b"\n":
        line_count += 1
    actual_hash = digest.hexdigest()
    if actual_hash != metadata["sample_sha256"]:
        raise ValueError("Sample SHA-256 does not match sampling metadata.")
    if line_count != metadata["selected_record_count"]:
        raise ValueError(
            f"Sample has {line_count} physical JSONL rows; metadata declares "
            f"{metadata['selected_record_count']}."
        )
    return {"sha256": actual_hash, "records": line_count}


def _make_counters(work_dir: Path, unique_limit: int) -> dict[str, SpillCounter]:
    names = (
        "raw_records",
        "parsed_records",
        "severity_values",
        "logger_values",
        "unexpected_severities",
        "unexpected_loggers",
        "timestamps",
        "valid_block_ids",
        "malformed_block_tokens",
        "template_message_pairs",
        "parser_rejection_reasons",
        "parsed_field_mismatches",
    )
    return {name: SpillCounter(work_dir, name.replace("_", "-"), unique_limit) for name in names}


def _new_scan_state() -> QualityScanState:
    return {
        "records_read": 0,
        "invalid_json_records": 0,
        "non_object_json_records": 0,
        "extra_field_records": 0,
        "raw_line_valid_records": 0,
        "raw_line_roundtrip_success": 0,
        "raw_line_roundtrip_failures": 0,
        "message_consistent": 0,
        "message_inconsistent": 0,
        "message_string_records": 0,
        "parser_rejections": 0,
        "invalid_source_line_number": 0,
        "nonincreasing_source_line_number": 0,
        "previous_source_line_number": None,
        "records_with_malformed_block_ids": 0,
        "block_candidate_record_counts": {
            "zero": 0,
            "one": 0,
            "multiple": 0,
            "unknown": 0,
        },
        "valid_block_record_counts": {
            "zero": 0,
            "one": 0,
            "multiple": 0,
            "unknown": 0,
        },
        "valid_timestamps": 0,
        "invalid_timestamps": 0,
        "ambiguous_leap_days": 0,
        "timestamp_issue_counts": Counter(),
        "previous_timestamp": None,
        "out_of_order_pairs": 0,
        "equal_adjacent_pairs": 0,
        "increasing_adjacent_pairs": 0,
        "valid_adjacent_comparisons": 0,
    }


def _process_record(
    raw_record: bytes,
    record_index: int,
    field_counts: dict[str, _FieldCounts],
    counters: dict[str, SpillCounter],
    state: QualityScanState,
    line_numbers_digest: _Digest,
) -> None:
    invalid_json = False
    try:
        decoded = json.loads(raw_record)
    except (json.JSONDecodeError, UnicodeDecodeError):
        state["invalid_json_records"] += 1
        invalid_json = True
        decoded = None
    record: dict[str, object]
    if invalid_json:
        record = {}
    elif not isinstance(decoded, dict):
        state["non_object_json_records"] += 1
        record = {}
    else:
        record = decoded
        if any(name not in _FIELD_NAMES for name in record):
            state["extra_field_records"] += 1

    for field_name in _FIELD_NAMES:
        counts = field_counts[field_name]
        if field_name not in record:
            counts.missing += 1
            continue
        value = record[field_name]
        if value is None:
            counts.null += 1
            continue
        expected_type = _FIELD_TYPES[field_name]
        if expected_type is int:
            if not isinstance(value, int) or isinstance(value, bool):
                counts.type_mismatch += 1
        elif get_origin(expected_type) is tuple:
            item_types = get_args(expected_type)
            item_type = item_types[0] if item_types else object
            if not isinstance(value, list) or not all(
                isinstance(item, item_type) for item in value
            ):
                counts.type_mismatch += 1
        elif not isinstance(value, expected_type):
            counts.type_mismatch += 1
        if isinstance(value, str):
            if value == "":
                counts.empty_string += 1
            elif not value.strip():
                counts.whitespace_only += 1

    line_number = record.get("line_number")
    if isinstance(line_number, int) and not isinstance(line_number, bool) and line_number > 0:
        line_numbers_digest.update(f"{line_number}\n".encode("ascii"))
        previous_line = state["previous_source_line_number"]
        if isinstance(previous_line, int) and line_number <= previous_line:
            state["nonincreasing_source_line_number"] += 1
        state["previous_source_line_number"] = line_number
    else:
        state["invalid_source_line_number"] += 1

    raw_line = record.get("raw_line")
    if isinstance(raw_line, str):
        state["raw_line_valid_records"] += 1
        counters["raw_records"].add(raw_line)

    severity = record.get("severity")
    if isinstance(severity, str):
        counters["severity_values"].add(severity)
        if _SEVERITY_SHAPE.fullmatch(severity) is None:
            counters["unexpected_severities"].add(severity)
    logger = record.get("logger")
    if isinstance(logger, str):
        counters["logger_values"].add(logger)
        if _LOGGER_SHAPE.fullmatch(logger) is None:
            counters["unexpected_loggers"].add(logger)

    message = record.get("message")
    if isinstance(message, str):
        state["message_string_records"] += 1
        normalized = normalize_message_template(message)
        counters["template_message_pairs"].add(
            json.dumps([normalized, message], ensure_ascii=False, separators=(",", ":"))
        )
        _process_block_tokens(message, counters, state)
    else:
        state["block_candidate_record_counts"]["unknown"] += 1
        state["valid_block_record_counts"]["unknown"] += 1

    _process_timestamp(record, counters, state)
    _check_parser_roundtrip(record, record_index, state, counters)


def _process_timestamp(
    record: dict[str, object],
    counters: dict[str, SpillCounter],
    state: QualityScanState,
) -> None:
    date_token = record.get("date_token")
    time_token = record.get("time_token")
    timestamp_text = record.get("timestamp_text")
    issues: list[str] = []
    ambiguous_leap_day = False

    date_value: str | None = date_token if isinstance(date_token, str) else None
    time_value: str | None = time_token if isinstance(time_token, str) else None
    if date_value is None:
        issues.append("missing_or_nonstring_date_token")
    elif _DATE_SHAPE.fullmatch(date_value) is None:
        issues.append("invalid_date_token_structure")
    else:
        year = int(date_value[:2])
        month = int(date_value[2:4])
        day = int(date_value[4:6])
        days_in_month = {
            1: 31,
            2: 29,
            3: 31,
            4: 30,
            5: 31,
            6: 30,
            7: 31,
            8: 31,
            9: 30,
            10: 31,
            11: 30,
            12: 31,
        }.get(month)
        if days_in_month is None:
            issues.append("invalid_calendar_month")
        elif day < 1 or day > days_in_month:
            issues.append("invalid_calendar_day")
        elif month == 2 and day == 29:
            if year == 0:
                ambiguous_leap_day = True
            elif year % 4:
                issues.append("invalid_leap_day_for_two_digit_year")

    if time_value is None:
        issues.append("missing_or_nonstring_time_token")
    elif _TIME_SHAPE.fullmatch(time_value) is None:
        issues.append("invalid_time_token_structure")
    else:
        hour = int(time_value[:2])
        minute = int(time_value[2:4])
        second = int(time_value[4:6])
        if hour > 23:
            issues.append("invalid_clock_hour")
        if minute > 59:
            issues.append("invalid_clock_minute")
        if second > 59:
            issues.append("invalid_clock_second")

    if (
        date_value is None
        or time_value is None
        or not isinstance(timestamp_text, str)
        or timestamp_text != f"{date_value} {time_value}"
    ):
        issues.append("timestamp_text_mismatch")

    issue_counts = state["timestamp_issue_counts"]
    for issue in issues:
        issue_counts[issue] += 1

    if ambiguous_leap_day:
        state["ambiguous_leap_days"] += 1
    if issues:
        state["invalid_timestamps"] += 1
        return

    if date_value is None or time_value is None:
        return
    state["valid_timestamps"] += 1
    stamp = f"{date_value} {time_value}"
    counters["timestamps"].add(stamp)
    current = (date_value, time_value)
    previous = state["previous_timestamp"]
    if isinstance(previous, tuple):
        state["valid_adjacent_comparisons"] += 1
        if current < previous:
            state["out_of_order_pairs"] += 1
        elif current == previous:
            state["equal_adjacent_pairs"] += 1
        else:
            state["increasing_adjacent_pairs"] += 1
    state["previous_timestamp"] = current


def _process_block_tokens(
    message: str,
    counters: dict[str, SpillCounter],
    state: QualityScanState,
) -> None:
    candidates = _BLOCK_CANDIDATE.findall(message)
    valid_count = 0
    malformed_count = 0
    for token in candidates:
        if _VALID_BLOCK_ID.fullmatch(token):
            counters["valid_block_ids"].add(token)
            valid_count += 1
        else:
            counters["malformed_block_tokens"].add(token)
            malformed_count += 1
    candidate_buckets = state["block_candidate_record_counts"]
    valid_buckets = state["valid_block_record_counts"]
    candidate_buckets[_count_bucket(len(candidates))] += 1
    valid_buckets[_count_bucket(valid_count)] += 1
    if malformed_count:
        state["records_with_malformed_block_ids"] += 1


def _count_bucket(count: int) -> str:
    if count == 0:
        return "zero"
    if count == 1:
        return "one"
    return "multiple"


def _check_parser_roundtrip(
    record: dict[str, object],
    record_index: int,
    state: QualityScanState,
    counters: dict[str, SpillCounter],
) -> None:
    raw_line = record.get("raw_line")
    if not isinstance(raw_line, str):
        state["raw_line_roundtrip_failures"] += 1
        state["message_inconsistent"] += 1
        state["parser_rejections"] += 1
        counters["parser_rejection_reasons"].add("missing_or_nonstring_raw_line")
        return
    line_number = record.get("line_number")
    parser_line_number = (
        line_number
        if isinstance(line_number, int) and not isinstance(line_number, bool)
        else record_index
    )
    try:
        parsed = parse_hdfs_line(raw_line.encode("utf-8"), parser_line_number)
    except UnicodeEncodeError:
        parsed = None
    if not isinstance(parsed, ParsedHdfsRecord):
        state["raw_line_roundtrip_failures"] += 1
        state["message_inconsistent"] += 1
        state["parser_rejections"] += 1
        reason = (
            parsed.failure_reason
            if isinstance(parsed, MalformedHdfsRecord)
            else "parser_returned_no_record"
        )
        counters["parser_rejection_reasons"].add(reason)
        return

    state["raw_line_roundtrip_success"] += 1
    if parsed.raw_line != raw_line:
        state["raw_line_roundtrip_failures"] += 1
    parsed_values = [getattr(parsed, name) for name in _SEMANTIC_FIELDS]
    counters["parsed_records"].add(
        json.dumps(parsed_values, ensure_ascii=False, separators=(",", ":"))
    )
    mismatch_counter = counters["parsed_field_mismatches"]
    for field_name in (
        "date_token",
        "time_token",
        "timestamp_text",
        "integer_field",
        "severity",
        "logger",
        "message",
    ):
        if record.get(field_name, {"missing": True}) != getattr(parsed, field_name):
            mismatch_counter.add(field_name)
    if record.get("message") == parsed.message:
        state["message_consistent"] += 1
    else:
        state["message_inconsistent"] += 1


def _field_quality_rows(
    field_counts: dict[str, _FieldCounts],
    sample_count: int,
) -> list[FieldQualityRow]:
    rows: list[FieldQualityRow] = []
    for field_name in _FIELD_NAMES:
        counts = field_counts[field_name]
        rows.append(
            {
                "field": field_name,
                "required": field_name not in _OPTIONAL_FIELDS,
                "empty_value_allowed": field_name in _EMPTY_ALLOWED_FIELDS,
                "missing_count": counts.missing,
                "missing_percentage": _percentage(counts.missing, sample_count),
                "null_count": counts.null,
                "null_percentage": _percentage(counts.null, sample_count),
                "empty_string_count": counts.empty_string,
                "empty_string_percentage": _percentage(counts.empty_string, sample_count),
                "whitespace_only_count": counts.whitespace_only,
                "whitespace_only_percentage": _percentage(counts.whitespace_only, sample_count),
                "type_mismatch_count": counts.type_mismatch,
                "type_mismatch_percentage": _percentage(counts.type_mismatch, sample_count),
            }
        )
    return rows


def _duplicate_metrics(
    counter: SpillCounter,
    sample_count: int,
) -> DuplicateMetrics:
    distinct_values = 0
    duplicate_groups = 0
    records_in_duplicate_groups = 0
    duplicate_excess_records = 0
    for _, count in counter.aggregated():
        distinct_values += 1
        if count > 1:
            duplicate_groups += 1
            records_in_duplicate_groups += count
            duplicate_excess_records += count - 1
    return {
        "distinct_values": distinct_values,
        "duplicate_groups": duplicate_groups,
        "records_in_duplicate_groups": records_in_duplicate_groups,
        "duplicate_excess_records": duplicate_excess_records,
        "records_in_duplicate_groups_percentage": _percentage(
            records_in_duplicate_groups, sample_count
        ),
        "duplicate_excess_percentage": _percentage(duplicate_excess_records, sample_count),
    }


def _summarize_values(
    values: SpillCounter,
    unexpected_values: SpillCounter,
    sample_count: int,
) -> ValueQualitySummary:
    distinct = 0
    top: list[tuple[str, int]] = []
    for value, count in values.aggregated():
        distinct += 1
        _insert_ranked(top, (value, count), _TOP_VALUE_COUNT)
    unexpected_distinct = 0
    unexpected_top: list[tuple[str, int]] = []
    for value, count in unexpected_values.aggregated():
        unexpected_distinct += 1
        _insert_ranked(unexpected_top, (value, count), _TOP_VALUE_COUNT)
    return {
        "distinct_values": distinct,
        "unexpected_shape": {
            "distinct_values": unexpected_distinct,
            "top_values": _frequency_rows(unexpected_top, sample_count),
        },
        "top_values": _frequency_rows(top, sample_count),
    }


def _frequency_rows(counts: list[tuple[str, int]], sample_count: int) -> list[FrequencyRow]:
    return [
        {
            "value": value,
            "count": count,
            "percentage": _percentage(count, sample_count),
        }
        for value, count in counts
    ]


def _build_timestamp_quality(
    counter: SpillCounter,
    state: QualityScanState,
    sample_count: int,
) -> TimestampQuality:
    duplicate_groups = 0
    duplicate_records = 0
    duplicate_excess = 0
    earliest: str | None = None
    latest: str | None = None
    for stamp, count in counter.aggregated():
        if earliest is None:
            earliest = stamp
        latest = stamp
        if count > 1:
            duplicate_groups += 1
            duplicate_records += count
            duplicate_excess += count - 1

    return {
        "sample_records": sample_count,
        "valid_timestamps": state["valid_timestamps"],
        "invalid_timestamps": state["invalid_timestamps"],
        "invalid_timestamp_records": state["invalid_timestamps"],
        "issue_counts": dict(sorted(state["timestamp_issue_counts"].items())),
        "ambiguous_leap_day_records": state["ambiguous_leap_days"],
        "earliest_token": earliest,
        "latest_token": latest,
        "out_of_order_adjacent_pairs": state["out_of_order_pairs"],
        "equal_adjacent_pairs": state["equal_adjacent_pairs"],
        "increasing_adjacent_pairs": state["increasing_adjacent_pairs"],
        "valid_adjacent_comparisons": state["valid_adjacent_comparisons"],
        "duplicate_timestamp_groups": duplicate_groups,
        "records_in_duplicate_timestamp_groups": duplicate_records,
        "duplicate_timestamp_excess_records": duplicate_excess,
        "ordering_basis": (
            "Adjacent source-line-order transitions compared lexically as YYMMDD "
            "HHMMSS tokens; invalid timestamp records are skipped."
        ),
        "timezone_note": (
            "Token order is not proof of real-world timezone ordering; no century "
            "or timezone is inferred."
        ),
    }


def _build_block_quality(
    valid_counter: SpillCounter,
    malformed_counter: SpillCounter,
    state: QualityScanState,
    sample_count: int,
) -> BlockQuality:
    valid_stats = _summarize_counter(valid_counter, _TOP_VALUE_COUNT)
    malformed_stats = _summarize_counter(malformed_counter, _TOP_VALUE_COUNT)
    candidate_buckets = state["block_candidate_record_counts"]
    valid_buckets = state["valid_block_record_counts"]
    return {
        "sample_records": sample_count,
        "records_by_block_like_token_count": {
            bucket: candidate_buckets[bucket] for bucket in _BLOCK_BUCKETS
        },
        "records_by_valid_block_id_count": {
            bucket: valid_buckets[bucket] for bucket in _BLOCK_BUCKETS
        },
        "records_with_malformed_looking_ids": state["records_with_malformed_block_ids"],
        "valid_block_id_occurrences": valid_stats["total_occurrences"],
        "distinct_valid_block_ids": valid_stats["distinct_values"],
        "top_valid_block_ids": _frequency_rows(
            valid_stats["top"], valid_stats["total_occurrences"]
        ),
        "malformed_block_id_occurrences": malformed_stats["total_occurrences"],
        "distinct_malformed_block_tokens": malformed_stats["distinct_values"],
        "top_malformed_block_tokens": _frequency_rows(
            malformed_stats["top"], malformed_stats["total_occurrences"]
        ),
        "validation_rule": (
            "A candidate token matching blk_-? followed by one or more digits is "
            "valid-looking; all block-like tokens are retained as strings."
        ),
        "interpretation": (
            "Zero/one/multiple buckets count candidate tokens and are also reported "
            "separately for valid-looking IDs. This is lexical validation, not an "
            "authoritative HDFS block-ID specification."
        ),
    }


def _summarize_counter(
    counter: SpillCounter,
    top_count: int,
) -> CounterStats:
    distinct = 0
    total = 0
    top: list[tuple[str, int]] = []
    for value, count in counter.aggregated():
        distinct += 1
        total += count
        _insert_ranked(top, (value, count), top_count)
    return {"distinct_values": distinct, "total_occurrences": total, "top": top}


def _build_parser_integrity(
    rejection_counter: SpillCounter,
    mismatch_counter: SpillCounter,
    state: QualityScanState,
    line_number_hash_matches: bool,
    sample_count: int,
) -> ParserIntegrity:
    return {
        "sample_records": sample_count,
        "valid_raw_line_records": state["raw_line_valid_records"],
        "raw_line_roundtrip_success_records": state["raw_line_roundtrip_success"],
        "raw_line_roundtrip_failure_records": state["raw_line_roundtrip_failures"],
        "message_consistent_records": state["message_consistent"],
        "message_inconsistent_records": state["message_inconsistent"],
        "parser_rejection_records": state["parser_rejections"],
        "parser_rejection_reasons": {
            value: count for value, count in rejection_counter.aggregated()
        },
        "parsed_field_mismatch_counts": {
            value: count for value, count in mismatch_counter.aggregated()
        },
        "invalid_json_records": state["invalid_json_records"],
        "non_object_json_records": state["non_object_json_records"],
        "invalid_source_line_number_records": state["invalid_source_line_number"],
        "repeated_or_nonincreasing_source_line_numbers": state["nonincreasing_source_line_number"],
        "selected_line_numbers_sha256_matches_metadata": line_number_hash_matches,
        "source_crosscheck_performed": False,
        "source_crosscheck_note": (
            "Raw line fields were reparsed and compared with stored parsed fields. "
            "The original source was not opened, so byte-for-byte comparison against "
            "source line contents was not performed."
        ),
    }


def _write_template_collision_report(
    path: Path,
    pair_counter: SpillCounter,
    expected_message_count: int,
) -> TemplateCollisionSummary:
    template_count = 0
    collision_count = 0
    potential_count = 0
    single_message_count = 0
    maximum_variants = 0
    potential_examples: list[CollisionExample] = []
    current_template: str | None = None
    total_records = 0
    representatives: list[tuple[str, int]] = []
    row_count = 0
    reported_message_count = 0

    def write_row(
        writer: _CsvWriter,
        template: str,
        record_count: int,
        variants: int,
        messages: list[tuple[str, int]],
    ) -> tuple[list[str], str, bool]:
        categories = _template_categories(template)
        risk_categories = [
            category for category in _REVIEW_RISK_CATEGORIES if category in categories
        ]
        potential = variants > 1 and bool(risk_categories)
        reason = (
            "Review: normalization masks "
            + ", ".join(f"<{category}>" for category in risk_categories)
            + ", which may encode event-relevant values."
            if potential
            else (
                "Multiple original messages differ only in normalized values; "
                "semantic equivalence is not proven."
                if variants > 1
                else "No distinct original-message collision observed."
            )
        )
        writer.writerow(
            (
                template,
                record_count,
                variants,
                ",".join(categories),
                "yes" if variants > 1 else "no",
                "yes" if potential else "no",
                reason,
                json.dumps(
                    [{"message": message, "count": count} for message, count in messages],
                    ensure_ascii=False,
                    separators=(",", ":"),
                ),
            )
        )
        return categories, reason, potential

    with path.open("w", encoding="utf-8", newline="") as output:
        writer = csv.writer(output, lineterminator="\n")
        writer.writerow(
            (
                "normalized_template",
                "record_count",
                "distinct_original_messages",
                "normalization_categories",
                "multiple_original_messages",
                "potential_over_normalization",
                "review_reason",
                "representative_original_messages_json",
            )
        )
        for pair_key, count in pair_counter.aggregated():
            template, message = json.loads(pair_key)
            if current_template is not None and template != current_template:
                reported_message_count += total_records
                categories, reason, potential = write_row(
                    writer,
                    current_template,
                    total_records,
                    row_count,
                    representatives,
                )
                template_count += 1
                maximum_variants = max(maximum_variants, row_count)
                if row_count > 1:
                    collision_count += 1
                else:
                    single_message_count += 1
                if potential:
                    potential_count += 1
                    example: CollisionExample = {
                        "template": current_template,
                        "record_count": total_records,
                        "distinct_original_messages": row_count,
                        "normalization_categories": categories,
                        "review_reason": reason,
                        "representative_original_messages": _variant_rows(representatives),
                    }
                    _insert_collision_example(potential_examples, example)
                total_records = 0
                row_count = 0
                representatives = []
            if current_template != template:
                current_template = template
            total_records += count
            row_count += 1
            _insert_variant(representatives, (message, count), _TOP_VARIANT_COUNT)

        if current_template is not None:
            reported_message_count += total_records
            categories, reason, potential = write_row(
                writer,
                current_template,
                total_records,
                row_count,
                representatives,
            )
            template_count += 1
            maximum_variants = max(maximum_variants, row_count)
            if row_count > 1:
                collision_count += 1
            else:
                single_message_count += 1
            if potential:
                potential_count += 1
                example = {
                    "template": current_template,
                    "record_count": total_records,
                    "distinct_original_messages": row_count,
                    "normalization_categories": categories,
                    "review_reason": reason,
                    "representative_original_messages": _variant_rows(representatives),
                }
                _insert_collision_example(potential_examples, example)

    if reported_message_count != expected_message_count:
        raise RuntimeError("Template collision report record counts are inconsistent.")
    return {
        "normalized_template_count": template_count,
        "templates_with_multiple_original_messages": collision_count,
        "potential_over_normalization_template_count": potential_count,
        "templates_with_single_original_message": single_message_count,
        "maximum_original_message_variants": maximum_variants,
        "potential_over_normalization_examples": potential_examples,
    }


def _template_categories(template: str) -> list[str]:
    categories = ("BLOCK_ID", "IP", "PORT", "PATH", "JOB_ID", "NUMBER")
    return [category for category in categories if f"<{category}>" in template]


def _insert_variant(
    variants: list[tuple[str, int]],
    item: tuple[str, int],
    limit: int,
) -> None:
    variants.append(item)
    variants.sort(key=lambda entry: (-entry[1], entry[0]))
    del variants[limit:]


def _variant_rows(variants: list[tuple[str, int]]) -> list[CollisionVariant]:
    return [{"message": message, "count": count} for message, count in variants]


def _insert_collision_example(
    examples: list[CollisionExample],
    example: CollisionExample,
) -> None:
    examples.append(example)
    examples.sort(
        key=lambda item: (
            -item["distinct_original_messages"],
            -item["record_count"],
            item["template"],
        )
    )
    del examples[10:]


def _write_field_quality_csv(path: Path, rows: list[FieldQualityRow]) -> None:
    columns = (
        "field",
        "required",
        "empty_value_allowed",
        "missing_count",
        "missing_percentage",
        "null_count",
        "null_percentage",
        "empty_string_count",
        "empty_string_percentage",
        "whitespace_only_count",
        "whitespace_only_percentage",
        "type_mismatch_count",
        "type_mismatch_percentage",
    )
    with path.open("w", encoding="utf-8", newline="") as output:
        writer = csv.DictWriter(output, fieldnames=columns, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def _write_quality_summary_json(
    path: Path,
    summary: Mapping[str, object],
    severity_counter: SpillCounter,
    logger_counter: SpillCounter,
    sample_count: int,
) -> None:
    array_sources = {
        "severity_value_frequencies": severity_counter,
        "logger_value_frequencies": logger_counter,
    }
    keys = sorted((*summary.keys(), *array_sources.keys()))
    with path.open("w", encoding="utf-8", newline="\n") as output:
        output.write("{\n")
        for index, key in enumerate(keys):
            if index:
                output.write(",\n")
            output.write("  ")
            json.dump(key, output, ensure_ascii=False)
            output.write(": ")
            counter = array_sources.get(key)
            if counter is None:
                json.dump(
                    summary[key],
                    output,
                    ensure_ascii=False,
                    sort_keys=True,
                )
                continue
            output.write("[")
            first = True
            for value, count in counter.aggregated():
                if not first:
                    output.write(",")
                output.write("\n    ")
                json.dump(
                    {
                        "value": value,
                        "count": count,
                        "percentage": _percentage(count, sample_count),
                    },
                    output,
                    ensure_ascii=False,
                    sort_keys=True,
                )
                first = False
            if not first:
                output.write("\n  ")
            output.write("]")
        output.write("\n}\n")


def _write_json(path: Path, payload: Mapping[str, object]) -> None:
    with path.open("w", encoding="utf-8", newline="\n") as output:
        json.dump(payload, output, ensure_ascii=False, indent=2, sort_keys=True)
        output.write("\n")


def _write_quality_report(
    path: Path,
    *,
    summary: QualitySummary,
    severity_summary: ValueQualitySummary,
    logger_summary: ValueQualitySummary,
    collision_summary: TemplateCollisionSummary,
) -> None:
    sample = summary["sample"]
    fields_summary = summary["field_quality"]
    duplicates = summary["duplicate_analysis"]
    timestamps = summary["timestamp_quality"]
    blocks = summary["block_id_quality"]
    integrity = summary["parser_integrity"]
    if not all(
        isinstance(section, dict)
        for section in (
            sample,
            duplicates,
            timestamps,
            blocks,
            integrity,
            severity_summary,
            logger_summary,
        )
    ) or not isinstance(fields_summary, list):
        raise TypeError("Unexpected data-quality summary structure.")

    lines = [
        "# HDFS v1 Sample Data Quality Report",
        "",
        "## Scope",
        "",
        (
            f"Audit of **{sample['sample_records']:,} records** in the existing "
            "deterministic sample. The sample checksum and row count were verified "
            "against its metadata before analysis. The original source file was not read."
        ),
        "",
        f"- Sample SHA-256: `{sample['sample_sha256']}`",
        f"- Algorithm/seed: {sample['sampling_algorithm']} / {sample['random_seed']}",
        "",
        "## Missing and Empty Fields",
        "",
        (
            "All parser schema fields are required. An empty message remainder is "
            "permitted by the parser; other empty fields are reported as quality issues."
        ),
        "",
        "| Field | Missing | Null | Empty string | Whitespace only | Type mismatch |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for row in fields_summary:
        lines.append(
            f"| {row['field']} | {row['missing_count']} | {row['null_count']} | "
            f"{row['empty_string_count']} | {row['whitespace_only_count']} | "
            f"{row['type_mismatch_count']} |"
        )

    lines.extend(
        [
            "",
            "## Duplicates",
            "",
            (
                f"Exact raw-line duplicate groups: "
                f"{duplicates['exact_raw_log_records']['duplicate_groups']:,}; "
                f"excess repeated records: "
                f"{duplicates['exact_raw_log_records']['duplicate_excess_records']:,}."
            ),
            (
                f"Duplicate parsed-content groups (provenance line number and raw-line "
                f"formatting excluded): "
                f"{duplicates['duplicate_parsed_record_content']['duplicate_groups']:,}; "
                f"excess repeated records: "
                f"{duplicates['duplicate_parsed_record_content']['duplicate_excess_records']:,}."
            ),
            "Duplicates are reported, not removed; repeated events may be legitimate.",
            "",
            "## Timestamp Quality",
            "",
            (
                f"Valid/invalid: {timestamps['valid_timestamps']:,} / "
                f"{timestamps['invalid_timestamps']:,}; ambiguous leap-day tokens: "
                f"{timestamps['ambiguous_leap_day_records']:,}."
            ),
            (
                f"Adjacent source-order token comparisons: "
                f"{timestamps['out_of_order_adjacent_pairs']:,} out of order, "
                f"{timestamps['equal_adjacent_pairs']:,} equal, "
                f"{timestamps['increasing_adjacent_pairs']:,} increasing."
            ),
            (
                f"Repeated timestamp groups: {timestamps['duplicate_timestamp_groups']:,}; "
                f"excess records in those groups: "
                f"{timestamps['duplicate_timestamp_excess_records']:,}."
            ),
            timestamps["timezone_note"],
            "",
            "## Severity and Logger",
            "",
            (
                f"Distinct severity values: {severity_summary['distinct_values']}; "
                f"unexpected token-shape values: "
                f"{severity_summary['unexpected_shape']['distinct_values']} distinct."
            ),
            (
                f"Distinct logger values: {logger_summary['distinct_values']}; "
                f"outside observed logger shape: "
                f"{logger_summary['unexpected_shape']['distinct_values']} distinct."
            ),
            (
                "No closed severity allowlist is assumed; observed values and "
                "frequencies are in the summary JSON."
            ),
            "",
            "## Block IDs",
            "",
            (
                f"Records with zero/one/multiple block-like tokens: "
                f"{blocks['records_by_block_like_token_count']['zero']:,} / "
                f"{blocks['records_by_block_like_token_count']['one']:,} / "
                f"{blocks['records_by_block_like_token_count']['multiple']:,}."
            ),
            (
                f"Valid-looking block-ID occurrences/distinct IDs: "
                f"{blocks['valid_block_id_occurrences']:,} / "
                f"{blocks['distinct_valid_block_ids']:,}; malformed-looking tokens: "
                f"{blocks['malformed_block_id_occurrences']:,} occurrences across "
                f"{blocks['distinct_malformed_block_tokens']:,} distinct tokens."
            ),
            "",
            "## Parser Integrity and Provenance",
            "",
            (
                f"Raw-line round trips succeeded for "
                f"{integrity['raw_line_roundtrip_success_records']:,} records; "
                f"{integrity['message_inconsistent_records']:,} stored message fields "
                "differed from reparsing raw_line."
            ),
            (
                "Selected source line number hash matches metadata: "
                f"{integrity['selected_line_numbers_sha256_matches_metadata']}."
            ),
            integrity["source_crosscheck_note"],
            "",
            "## Template Collision Review",
            "",
            (
                f"Templates with multiple original messages: "
                f"{collision_summary['templates_with_multiple_original_messages']:,} "
                f"of {collision_summary['normalized_template_count']:,}; potential "
                f"over-normalization flagged for "
                f"{collision_summary['potential_over_normalization_template_count']:,}."
            ),
            (
                "The audit reused the existing template normalization rules without "
                "changing them. Flags are review heuristics, not proof that event "
                "meanings were merged."
            ),
            "",
            "| Template | Variants | Review reason | Representative originals |",
            "|---|---:|---|---|",
        ]
    )
    for example in collision_summary["potential_over_normalization_examples"]:
        original_messages = "; ".join(
            f"{variant['count']}× {variant['message']}"
            for variant in example["representative_original_messages"]
        )
        lines.append(
            f"| `{_markdown_cell(example['template'])}` | "
            f"{example['distinct_original_messages']} | "
            f"{_markdown_cell(example['review_reason'])} | "
            f"`{_markdown_cell(original_messages)}` |"
        )

    lines.extend(
        [
            "",
            "## Limitations",
            "",
            (
                "- All counts describe the 300,000-record reservoir sample, not the "
                "complete source dataset."
            ),
            (
                "- The source was intentionally not reopened; raw-line preservation "
                "was checked by reparsing the stored raw_line field and matching the "
                "sampled original-line-number hash."
            ),
            (
                "- Timestamp ordering compares source-line-order YYMMDD HHMMSS "
                "tokens only. No century or timezone is inferred, and token order "
                "is not proof of real-world chronology."
            ),
            (
                "- The block-ID rule is lexical and based on observed examples, not "
                "an authoritative HDFS specification."
            ),
            (
                "- Potential template collisions are selected by placeholder class "
                "(block/job IDs, IP, port, path, or generic number); representative "
                "messages require domain review."
            ),
            "",
            "## Outputs",
            "",
            "- Structured files: `storage/processed/hdfs_v1/quality/`.",
            "- No record was removed or rewritten.",
            "",
        ]
    )
    with path.open("w", encoding="utf-8", newline="\n") as output:
        output.write("\n".join(lines))


def _percentage(count: int, denominator: int) -> float:
    if denominator == 0:
        return 0.0
    return round(count * 100 / denominator, 6)


def _insert_ranked(
    ranked: list[tuple[str, int]],
    item: tuple[str, int],
    limit: int,
) -> None:
    ranked.append(item)
    ranked.sort(key=lambda entry: (-entry[1], entry[0]))
    del ranked[limit:]


def _markdown_cell(value: str) -> str:
    return value.replace("|", r"\|").replace("`", "'").replace("\n", r"\n")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Audit data quality of the existing HDFS v1 sample."
    )
    parser.add_argument("--metadata", type=Path, default=DEFAULT_SAMPLE_METADATA_PATH)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_QUALITY_DIR)
    parser.add_argument("--report", type=Path, default=DEFAULT_DATA_QUALITY_REPORT_PATH)
    arguments = parser.parse_args()

    artifacts = audit_sample(
        metadata_path=arguments.metadata,
        output_dir=arguments.output_dir,
        report_path=arguments.report,
    )
    print(
        json.dumps(
            {
                "summary": str(artifacts.summary_path),
                "field_quality": str(artifacts.field_quality_path),
                "duplicate_analysis": str(artifacts.duplicate_analysis_path),
                "timestamp_quality": str(artifacts.timestamp_quality_path),
                "block_id_quality": str(artifacts.block_id_quality_path),
                "template_collision_report": str(artifacts.template_collision_path),
                "report": str(artifacts.report_path),
            },
            sort_keys=True,
        )
    )


if __name__ == "__main__":
    main()
