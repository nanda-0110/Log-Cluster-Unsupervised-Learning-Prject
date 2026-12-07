"""Memory-conscious exploratory profiling for the sampled HDFS v1 records."""

import argparse
import csv
import hashlib
import json
import math
import re
import tempfile
from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import TypedDict

from log_cluster.analytics._spill_counter import SpillCounter
from log_cluster.config.paths import (
    DEFAULT_PROFILE_DIR,
    DEFAULT_PROFILING_REPORT_PATH,
    DEFAULT_SAMPLE_METADATA_PATH,
)

RARE_PATTERN_SHARE = 0.001
TOP_PATTERN_COUNT = 30
TOP_LOGGER_COUNT = 20
TOP_BLOCK_ID_COUNT = 20
_SPILL_UNIQUE_LIMIT = 20_000
_DATE_TOKEN = re.compile(r"^[0-9]{6}$")
_TIME_TOKEN = re.compile(r"^[0-9]{6}$")
_BLOCK_ID = re.compile(r"\bblk_-?\d+\b", re.IGNORECASE)
_IPV4 = re.compile(r"(?<![\w.])/?(?:\d{1,3}\.){3}\d{1,3}(?![\w.])")
_PORT = re.compile(r"(?<=:)\d{1,5}\b")
_PATH = re.compile(r"(?<![A-Za-z0-9_])/(?:[A-Za-z0-9._$-]+/)*[A-Za-z0-9._$-]+")
_JOB_ID = re.compile(r"\bjob_[A-Za-z0-9_.-]+\b", re.IGNORECASE)
_NUMBER = re.compile(r"(?<![A-Za-z_])[-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?%?")


@dataclass(frozen=True, slots=True)
class ProfileArtifacts:
    """Paths produced by one profiling run."""

    summary_path: Path
    severity_csv_path: Path
    logger_csv_path: Path
    message_patterns_csv_path: Path
    temporal_csv_path: Path
    block_summary_path: Path
    report_path: Path


class RankedPattern(TypedDict):
    rank: int
    pattern: str
    count: int
    percentage: float


class CounterSummary(TypedDict):
    distinct_count: int
    total_occurrences: int
    top: list[tuple[str, int]]


class TemplateCounterSummary(CounterSummary):
    rare_template_count: int
    rare_occurrences: int
    frequent_template_count: int
    frequent_occurrences: int
    rare_examples: list[tuple[str, int]]


class SeverityRow(TypedDict):
    severity: str
    count: int
    percentage: float


class LoggerRow(TypedDict):
    logger: str
    count: int
    percentage: float


class SampleProfile(TypedDict):
    metadata_path: str
    sample_path: str
    sample_records: int
    sample_sha256: str
    sampling_algorithm: str
    random_seed: int


class MessageLengthProfile(TypedDict):
    unit: str
    count: int
    minimum: int | None
    maximum: int | None
    mean: float | None
    median: float | None
    percentiles_linear_interpolation: dict[str, float]


class TimestampProfile(TypedDict):
    valid_timestamp_records: int
    invalid_timestamp_records: int
    earliest_token_bound: str | None
    latest_token_bound: str | None
    bound_ordering: str
    leap_day_validation: str
    unique_day_buckets: int
    unique_hour_buckets: int
    unique_minute_buckets: int


class LoggerProfile(TypedDict):
    distinct_logger_count: int
    top_20: list[LoggerRow]


class ExactMessageProfile(TypedDict):
    distinct_count: int
    top_30: list[RankedPattern]
    message_count_basis: str


class NormalizedTemplateProfile(TypedDict):
    distinct_count: int
    top_30: list[RankedPattern]
    normalization_rules: list[str]


class EventProfile(TypedDict):
    classification_basis: str
    rare_threshold_count_inclusive: int
    rare_threshold_share: float
    rare_template_count: int
    rare_template_occurrences: int
    frequent_template_count: int
    frequent_template_occurrences: int
    rare_template_examples: list[RankedPattern]


class ProfileOrdering(TypedDict):
    distribution_rows: str
    pattern_ties: str
    all_template_csv_rows: str
    temporal_buckets: str


class ProfileSummary(TypedDict):
    sample: SampleProfile
    severity_distribution: list[SeverityRow]
    logger_distribution: LoggerProfile
    message_length_characters: MessageLengthProfile
    timestamp_distribution: TimestampProfile
    exact_messages: ExactMessageProfile
    normalized_templates: NormalizedTemplateProfile
    event_distribution: EventProfile
    ordering: ProfileOrdering


class BlockProfile(TypedDict):
    sample_sha256: str
    sample_records: int
    records_containing_block_ids: int
    records_without_block_ids: int
    block_id_occurrences: int
    distinct_block_ids: int
    top_20_block_ids: list[RankedPattern]
    extraction_pattern: str
    counting_note: str


class SamplingMetadata(TypedDict):
    output_paths: dict[str, object]
    selected_record_count: int
    sample_sha256: str
    sampling_algorithm: str
    random_seed: int


def normalize_message_template(message: str) -> str:
    """Replace common HDFS variable values while leaving the source message intact."""
    normalized = _IPV4.sub("<IP>", message)
    normalized = _PORT.sub("<PORT>", normalized)
    normalized = _PATH.sub("<PATH>", normalized)
    normalized = _BLOCK_ID.sub("<BLOCK_ID>", normalized)
    normalized = _JOB_ID.sub("<JOB_ID>", normalized)
    return _NUMBER.sub("<NUMBER>", normalized)


def rare_pattern_threshold(sample_count: int) -> int:
    """Return the maximum count considered rare (0.1% of sample, minimum one)."""
    if sample_count < 0:
        raise ValueError("sample_count must be non-negative.")
    return max(1, math.floor(sample_count * RARE_PATTERN_SHARE))


def profile_sample(
    metadata_path: Path = DEFAULT_SAMPLE_METADATA_PATH,
    output_dir: Path = DEFAULT_PROFILE_DIR,
    report_path: Path = DEFAULT_PROFILING_REPORT_PATH,
    *,
    spill_unique_limit: int = _SPILL_UNIQUE_LIMIT,
) -> ProfileArtifacts:
    """Profile the JSONL sample referenced by its sampling metadata.

    The sample is read once, one JSON record at a time. Exact message, normalized
    template, and block-ID counts spill sorted runs to a temporary directory to
    bound retained string data.
    """
    if spill_unique_limit < 1:
        raise ValueError("spill_unique_limit must be greater than zero.")

    metadata_path = metadata_path.resolve()
    metadata = _load_sampling_metadata(metadata_path)
    sample_path = _sample_path_from_metadata(metadata, metadata_path)
    expected_count = metadata["selected_record_count"]
    expected_sample_hash = metadata["sample_sha256"]
    output_dir = output_dir.resolve()
    report_path = report_path.resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    report_path.parent.mkdir(parents=True, exist_ok=True)

    artifacts = ProfileArtifacts(
        summary_path=output_dir / "profile_summary.json",
        severity_csv_path=output_dir / "severity_distribution.csv",
        logger_csv_path=output_dir / "logger_distribution.csv",
        message_patterns_csv_path=output_dir / "top_message_patterns.csv",
        temporal_csv_path=output_dir / "temporal_distribution.csv",
        block_summary_path=output_dir / "block_id_summary.json",
        report_path=report_path,
    )

    severity_counts: Counter[str] = Counter()
    logger_counts: Counter[str] = Counter()
    message_lengths: list[int] = []
    minute_counts: Counter[str] = Counter()
    hour_counts: Counter[str] = Counter()
    day_counts: Counter[str] = Counter()
    exact_message_counter: SpillCounter
    template_counter: SpillCounter
    block_counter: SpillCounter
    sample_digest = hashlib.sha256()
    records_read = 0
    records_with_blocks = 0
    invalid_timestamps = 0
    earliest_timestamp: tuple[str, str] | None = None
    latest_timestamp: tuple[str, str] | None = None

    with tempfile.TemporaryDirectory(
        prefix=".profile-work-",
        dir=output_dir,
    ) as temporary_directory:
        work_dir = Path(temporary_directory)
        exact_message_counter = SpillCounter(
            work_dir, "exact-messages", spill_unique_limit
        )
        template_counter = SpillCounter(work_dir, "templates", spill_unique_limit)
        block_counter = SpillCounter(work_dir, "block-ids", spill_unique_limit)

        with sample_path.open("rb") as source:
            for line_number, raw_line in enumerate(source, start=1):
                sample_digest.update(raw_line)
                if not raw_line.strip():
                    raise ValueError(
                        f"Unexpected blank JSONL line in sample at line {line_number}."
                    )
                try:
                    record = json.loads(raw_line)
                    severity = _required_string(record, "severity", line_number)
                    logger = _required_string(record, "logger", line_number)
                    message = _required_string(record, "message", line_number)
                    date_token = _required_string(record, "date_token", line_number)
                    time_token = _required_string(record, "time_token", line_number)
                    timestamp_text = _required_string(
                        record, "timestamp_text", line_number
                    )
                except (json.JSONDecodeError, TypeError) as error:
                    raise ValueError(
                        f"Invalid sample JSON record at line {line_number}."
                    ) from error

                if timestamp_text != f"{date_token} {time_token}":
                    invalid_timestamps += 1
                else:
                    timestamp_parts = _validated_timestamp(date_token, time_token)
                    if timestamp_parts is None:
                        invalid_timestamps += 1
                    else:
                        timestamp_date, timestamp_time = timestamp_parts
                        timestamp_key = (timestamp_date, timestamp_time)
                        earliest_timestamp = (
                            timestamp_key
                            if earliest_timestamp is None
                            else min(earliest_timestamp, timestamp_key)
                        )
                        latest_timestamp = (
                            timestamp_key
                            if latest_timestamp is None
                            else max(latest_timestamp, timestamp_key)
                        )
                        minute_counts[
                            f"{timestamp_date} {timestamp_time[:4]}"
                        ] += 1
                        hour_counts[f"{timestamp_date} {timestamp_time[:2]}"] += 1
                        day_counts[timestamp_date] += 1

                severity_counts[severity] += 1
                logger_counts[logger] += 1
                message_lengths.append(len(message))
                exact_message_counter.add(message)
                template_counter.add(normalize_message_template(message))
                block_matches = _BLOCK_ID.findall(message)
                if block_matches:
                    records_with_blocks += 1
                    for block_id in block_matches:
                        block_counter.add(block_id)
                records_read += 1

        if records_read != expected_count:
            raise ValueError(
                f"Sample contains {records_read} records; metadata declares "
                f"{expected_count}."
            )
        actual_sample_hash = sample_digest.hexdigest()
        if actual_sample_hash != expected_sample_hash:
            raise ValueError("Sample SHA-256 does not match sampling metadata.")

        rare_threshold = rare_pattern_threshold(records_read)
        exact_stats = _summarize_counter(
            exact_message_counter, top_count=TOP_PATTERN_COUNT
        )
        template_stats = _summarize_templates(
            template_counter,
            top_count=TOP_PATTERN_COUNT,
            rare_threshold=rare_threshold,
        )
        block_stats = _summarize_counter(
            block_counter, top_count=TOP_BLOCK_ID_COUNT
        )

        summary = _build_profile_summary(
            metadata=metadata,
            metadata_path=metadata_path,
            sample_path=sample_path,
            sample_hash=actual_sample_hash,
            records_read=records_read,
            severity_counts=severity_counts,
            logger_counts=logger_counts,
            message_lengths=message_lengths,
            minute_counts=minute_counts,
            hour_counts=hour_counts,
            day_counts=day_counts,
            invalid_timestamps=invalid_timestamps,
            earliest_timestamp=earliest_timestamp,
            latest_timestamp=latest_timestamp,
            exact_stats=exact_stats,
            template_stats=template_stats,
            rare_threshold=rare_threshold,
        )
        block_summary = _build_block_summary(
            sample_hash=actual_sample_hash,
            records_read=records_read,
            records_with_blocks=records_with_blocks,
            block_stats=block_stats,
        )

        _write_severity_csv(artifacts.severity_csv_path, severity_counts, records_read)
        _write_logger_csv(artifacts.logger_csv_path, logger_counts, records_read)
        _write_message_patterns_csv(
            artifacts.message_patterns_csv_path,
            exact_stats["top"],
            template_counter,
            template_stats["top"],
            records_read,
            rare_threshold,
        )
        _write_temporal_csv(
            artifacts.temporal_csv_path,
            day_counts,
            hour_counts,
            minute_counts,
            timestamp_count=records_read - invalid_timestamps,
        )
        _write_json(artifacts.summary_path, summary)
        _write_json(artifacts.block_summary_path, block_summary)
        _write_markdown_report(
            artifacts.report_path,
            summary=summary,
            block_summary=block_summary,
        )

    return artifacts


def _load_sampling_metadata(metadata_path: Path) -> SamplingMetadata:
    try:
        metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise ValueError(f"Could not read sampling metadata: {metadata_path}") from error
    if not isinstance(metadata, dict):
        raise ValueError("Sampling metadata must be a JSON object.")
    if not isinstance(metadata.get("output_paths"), dict):
        raise ValueError("Sampling metadata does not contain output_paths.")
    if not isinstance(metadata.get("selected_record_count"), int):
        raise ValueError("Sampling metadata does not contain selected_record_count.")
    if not isinstance(metadata.get("sample_sha256"), str):
        raise ValueError("Sampling metadata does not contain sample_sha256.")
    if not isinstance(metadata.get("sampling_algorithm"), str):
        raise ValueError("Sampling metadata does not contain sampling_algorithm.")
    if not isinstance(metadata.get("random_seed"), int):
        raise ValueError("Sampling metadata does not contain random_seed.")
    return {
        "output_paths": metadata["output_paths"],
        "selected_record_count": metadata["selected_record_count"],
        "sample_sha256": metadata["sample_sha256"],
        "sampling_algorithm": metadata["sampling_algorithm"],
        "random_seed": metadata["random_seed"],
    }


def _sample_path_from_metadata(
    metadata: SamplingMetadata, metadata_path: Path
) -> Path:
    output_paths = metadata["output_paths"]
    if not isinstance(output_paths, dict) or not isinstance(
        output_paths.get("sample"), str
    ):
        raise ValueError("Sampling metadata does not identify its JSONL sample.")
    sample_value = output_paths["sample"]
    if not isinstance(sample_value, str):
        raise ValueError("Sampling metadata sample path must be a string.")
    sample_path = Path(sample_value)
    if not sample_path.is_absolute():
        sample_path = metadata_path.parent / sample_path
    sample_path = sample_path.resolve()
    if not sample_path.is_file():
        raise FileNotFoundError(f"Sample referenced by metadata does not exist: {sample_path}")
    return sample_path


def _required_string(record: object, key: str, line_number: int) -> str:
    if not isinstance(record, dict):
        raise TypeError("JSON record must be an object.")
    value = record.get(key)
    if not isinstance(value, str):
        raise TypeError(f"Record line {line_number} has no string field '{key}'.")
    return value


def _validated_timestamp(
    date_token: str, time_token: str
) -> tuple[str, str] | None:
    if _DATE_TOKEN.fullmatch(date_token) is None or _TIME_TOKEN.fullmatch(time_token) is None:
        return None
    month = int(date_token[2:4])
    day = int(date_token[4:6])
    hour = int(time_token[:2])
    minute = int(time_token[2:4])
    second = int(time_token[4:6])
    max_days = {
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
    if (
        max_days is None
        or not 1 <= day <= max_days
        or hour > 23
        or minute > 59
        or second > 59
    ):
        return None
    return date_token, time_token


def _summarize_counter(counter: SpillCounter, *, top_count: int) -> CounterSummary:
    distinct_count = 0
    total_occurrences = 0
    top: list[tuple[str, int]] = []
    for value, count in counter.aggregated():
        distinct_count += 1
        total_occurrences += count
        _insert_ranked(top, (value, count), top_count)
    return {
        "distinct_count": distinct_count,
        "total_occurrences": total_occurrences,
        "top": top,
    }


def _summarize_templates(
    counter: SpillCounter,
    *,
    top_count: int,
    rare_threshold: int,
) -> TemplateCounterSummary:
    distinct_count = 0
    total_occurrences = 0
    rare_template_count = 0
    rare_occurrences = 0
    frequent_template_count = 0
    frequent_occurrences = 0
    top: list[tuple[str, int]] = []
    rare_examples: list[tuple[str, int]] = []

    for template, count in counter.aggregated():
        distinct_count += 1
        total_occurrences += count
        _insert_ranked(top, (template, count), top_count)
        if count <= rare_threshold:
            rare_template_count += 1
            rare_occurrences += count
            _insert_rare(rare_examples, (template, count), limit=20)
        else:
            frequent_template_count += 1
            frequent_occurrences += count

    return {
        "distinct_count": distinct_count,
        "total_occurrences": total_occurrences,
        "top": top,
        "rare_template_count": rare_template_count,
        "rare_occurrences": rare_occurrences,
        "frequent_template_count": frequent_template_count,
        "frequent_occurrences": frequent_occurrences,
        "rare_examples": rare_examples,
    }


def _insert_ranked(
    ranked: list[tuple[str, int]],
    item: tuple[str, int],
    limit: int,
) -> None:
    ranked.append(item)
    ranked.sort(key=lambda entry: (-entry[1], entry[0]))
    del ranked[limit:]


def _insert_rare(
    rare: list[tuple[str, int]],
    item: tuple[str, int],
    *,
    limit: int,
) -> None:
    rare.append(item)
    rare.sort(key=lambda entry: (entry[1], entry[0]))
    del rare[limit:]


def _build_profile_summary(
    *,
    metadata: SamplingMetadata,
    metadata_path: Path,
    sample_path: Path,
    sample_hash: str,
    records_read: int,
    severity_counts: Counter[str],
    logger_counts: Counter[str],
    message_lengths: list[int],
    minute_counts: Counter[str],
    hour_counts: Counter[str],
    day_counts: Counter[str],
    invalid_timestamps: int,
    earliest_timestamp: tuple[str, str] | None,
    latest_timestamp: tuple[str, str] | None,
    exact_stats: CounterSummary,
    template_stats: TemplateCounterSummary,
    rare_threshold: int,
) -> ProfileSummary:
    sorted_lengths = sorted(message_lengths)
    length_stats: MessageLengthProfile
    if sorted_lengths:
        length_stats = {
            "unit": "Unicode code points",
            "count": len(sorted_lengths),
            "minimum": sorted_lengths[0],
            "maximum": sorted_lengths[-1],
            "mean": round(sum(sorted_lengths) / len(sorted_lengths), 6),
            "median": _percentile(sorted_lengths, 0.5),
            "percentiles_linear_interpolation": {
                f"p{int(percentile * 100)}": _percentile(
                    sorted_lengths, percentile
                )
                for percentile in (0.25, 0.5, 0.75, 0.9, 0.95, 0.99)
            },
        }
    else:
        length_stats = {
            "unit": "Unicode code points",
            "count": 0,
            "minimum": None,
            "maximum": None,
            "mean": None,
            "median": None,
            "percentiles_linear_interpolation": {},
        }

    exact_top = _ranked_dicts(exact_stats["top"], records_read)
    template_top = _ranked_dicts(template_stats["top"], records_read)
    rare_examples = _ranked_dicts(
        template_stats["rare_examples"], records_read
    )
    severity_rows = _severity_rows(severity_counts, records_read)
    logger_rows = _logger_rows(
        logger_counts, records_read, limit=TOP_LOGGER_COUNT
    )
    return {
        "sample": {
            "metadata_path": str(metadata_path),
            "sample_path": str(sample_path),
            "sample_records": records_read,
            "sample_sha256": sample_hash,
            "sampling_algorithm": str(metadata["sampling_algorithm"]),
            "random_seed": int(metadata["random_seed"]),
        },
        "severity_distribution": severity_rows,
        "logger_distribution": {
            "distinct_logger_count": len(logger_counts),
            "top_20": logger_rows,
        },
        "message_length_characters": length_stats,
        "timestamp_distribution": {
            "valid_timestamp_records": records_read - invalid_timestamps,
            "invalid_timestamp_records": invalid_timestamps,
            "earliest_token_bound": _join_timestamp(earliest_timestamp),
            "latest_token_bound": _join_timestamp(latest_timestamp),
            "bound_ordering": (
                "Lexicographic YYMMDD HHMMSS token order; century and timezone "
                "are not inferred."
            ),
            "leap_day_validation": (
                "February 29 is accepted because the timestamp century is unknown."
            ),
            "unique_day_buckets": len(day_counts),
            "unique_hour_buckets": len(hour_counts),
            "unique_minute_buckets": len(minute_counts),
        },
        "exact_messages": {
            "distinct_count": exact_stats["distinct_count"],
            "top_30": exact_top,
            "message_count_basis": "Exact message remainder strings; no normalization.",
        },
        "normalized_templates": {
            "distinct_count": template_stats["distinct_count"],
            "top_30": template_top,
            "normalization_rules": _normalization_rules(),
        },
        "event_distribution": {
            "classification_basis": "Normalized message templates",
            "rare_threshold_count_inclusive": rare_threshold,
            "rare_threshold_share": RARE_PATTERN_SHARE,
            "rare_template_count": template_stats["rare_template_count"],
            "rare_template_occurrences": template_stats["rare_occurrences"],
            "frequent_template_count": template_stats["frequent_template_count"],
            "frequent_template_occurrences": template_stats["frequent_occurrences"],
            "rare_template_examples": rare_examples,
        },
        "ordering": {
            "distribution_rows": "Count descending, then label ascending.",
            "pattern_ties": "Count descending, then pattern text ascending.",
            "all_template_csv_rows": "Pattern text ascending.",
            "temporal_buckets": "Timestamp token ascending within day/hour/minute.",
        },
    }


def _build_block_summary(
    *,
    sample_hash: str,
    records_read: int,
    records_with_blocks: int,
    block_stats: CounterSummary,
) -> BlockProfile:
    return {
        "sample_sha256": sample_hash,
        "sample_records": records_read,
        "records_containing_block_ids": records_with_blocks,
        "records_without_block_ids": records_read - records_with_blocks,
        "block_id_occurrences": block_stats["total_occurrences"],
        "distinct_block_ids": block_stats["distinct_count"],
        "top_20_block_ids": _ranked_dicts(
            block_stats["top"], block_stats["total_occurrences"]
        ),
        "extraction_pattern": r"\bblk_-?\d+\b (case-insensitive)",
        "counting_note": (
            "Record count counts each record once; block occurrences count every "
            "matched identifier occurrence."
        ),
    }


def _severity_rows(
    severity_counts: Counter[str], denominator: int
) -> list[SeverityRow]:
    return [
        {
            "severity": severity,
            "count": count,
            "percentage": _percentage(count, denominator),
        }
        for severity, count in sorted(
            severity_counts.items(), key=lambda item: (-item[1], item[0])
        )
    ]


def _logger_rows(
    logger_counts: Counter[str],
    denominator: int,
    *,
    limit: int | None = None,
) -> list[LoggerRow]:
    rows: list[LoggerRow] = [
        {
            "logger": logger,
            "count": count,
            "percentage": _percentage(count, denominator),
        }
        for logger, count in sorted(
            logger_counts.items(), key=lambda item: (-item[1], item[0])
        )
    ]
    return rows if limit is None else rows[:limit]


def _ranked_dicts(
    ranked: list[tuple[str, int]],
    denominator: int,
) -> list[RankedPattern]:
    return [
        {
            "rank": rank,
            "pattern": value,
            "count": count,
            "percentage": _percentage(count, denominator),
        }
        for rank, (value, count) in enumerate(ranked, start=1)
    ]


def _percentage(count: int, denominator: int) -> float:
    if denominator == 0:
        return 0.0
    return round(count * 100 / denominator, 6)


def _percentile(sorted_values: list[int], percentile: float) -> float:
    if not sorted_values:
        raise ValueError("Cannot calculate a percentile for an empty sequence.")
    position = percentile * (len(sorted_values) - 1)
    lower = math.floor(position)
    upper = math.ceil(position)
    if lower == upper:
        return float(sorted_values[lower])
    weight = position - lower
    return sorted_values[lower] * (1 - weight) + sorted_values[upper] * weight


def _join_timestamp(timestamp: tuple[str, str] | None) -> str | None:
    if timestamp is None:
        return None
    return f"{timestamp[0]} {timestamp[1]}"


def _write_severity_csv(
    path: Path,
    severity_counts: Counter[str],
    total_records: int,
) -> None:
    with path.open("w", encoding="utf-8", newline="") as output:
        writer = csv.writer(output, lineterminator="\n")
        writer.writerow(("severity", "count", "percentage"))
        for row in _severity_rows(severity_counts, total_records):
            writer.writerow((row["severity"], row["count"], row["percentage"]))


def _write_logger_csv(
    path: Path,
    logger_counts: Counter[str],
    total_records: int,
) -> None:
    with path.open("w", encoding="utf-8", newline="") as output:
        writer = csv.writer(output, lineterminator="\n")
        writer.writerow(("rank", "logger", "count", "percentage"))
        rows = _logger_rows(logger_counts, total_records)
        for rank, row in enumerate(rows, start=1):
            writer.writerow(
                (rank, row["logger"], row["count"], row["percentage"])
            )


def _write_message_patterns_csv(
    path: Path,
    exact_top: list[tuple[str, int]],
    template_counter: SpillCounter,
    template_top: list[tuple[str, int]],
    total_records: int,
    rare_threshold: int,
) -> None:
    exact_entries = _pairs_from_ranked(exact_top)
    template_entries = _pairs_from_ranked(template_top)
    template_ranks = {
        value: rank for rank, (value, _) in enumerate(template_entries, start=1)
    }

    with path.open("w", encoding="utf-8", newline="") as output:
        writer = csv.writer(output, lineterminator="\n")
        writer.writerow(
            ("pattern_type", "rank", "pattern", "count", "percentage", "classification")
        )
        for rank, (message, count) in enumerate(exact_entries, start=1):
            writer.writerow(
                (
                    "exact_message",
                    rank,
                    message,
                    count,
                    _percentage(count, total_records),
                    "not_classified",
                )
            )
        for template, count in template_counter.aggregated():
            writer.writerow(
                (
                    "normalized_template",
                    template_ranks.get(template, ""),
                    template,
                    count,
                    _percentage(count, total_records),
                    "rare" if count <= rare_threshold else "frequent",
                )
            )


def _pairs_from_ranked(ranked: list[tuple[str, int]]) -> list[tuple[str, int]]:
    if not isinstance(ranked, list):
        raise TypeError("Expected a ranked list.")
    pairs: list[tuple[str, int]] = []
    for item in ranked:
        if (
            not isinstance(item, tuple)
            or len(item) != 2
            or not isinstance(item[0], str)
            or not isinstance(item[1], int)
        ):
            raise TypeError("Ranked entries must be (string, integer) pairs.")
        pairs.append(item)
    return pairs


def _write_temporal_csv(
    path: Path,
    day_counts: Counter[str],
    hour_counts: Counter[str],
    minute_counts: Counter[str],
    *,
    timestamp_count: int,
) -> None:
    with path.open("w", encoding="utf-8", newline="") as output:
        writer = csv.writer(output, lineterminator="\n")
        writer.writerow(
            ("granularity", "timestamp_bucket", "count", "percentage_of_valid_timestamps")
        )
        for granularity, counts in (
            ("day", day_counts),
            ("hour", hour_counts),
            ("minute", minute_counts),
        ):
            for bucket, count in sorted(counts.items()):
                writer.writerow(
                    (
                        granularity,
                        bucket,
                        count,
                        _percentage(count, timestamp_count),
                    )
                )


def _write_json(path: Path, payload: Mapping[str, object]) -> None:
    with path.open("w", encoding="utf-8", newline="\n") as output:
        json.dump(payload, output, ensure_ascii=False, indent=2, sort_keys=True)
        output.write("\n")


def _normalization_rules() -> list[str]:
    return [
        "IPv4 address tokens, with an optional leading slash, become <IP>.",
        "One-to-five-digit values immediately following a colon become <PORT>.",
        "Slash-prefixed path-like sequences become <PATH>.",
        "blk_ identifiers with optional minus signs become <BLOCK_ID>.",
        "job_ identifiers become <JOB_ID>.",
        "Remaining signed, decimal, exponent, and percent numeric values become <NUMBER>.",
        "Rules run in that order; original sample messages are never modified.",
    ]


def _write_markdown_report(
    path: Path,
    *,
    summary: ProfileSummary,
    block_summary: BlockProfile,
) -> None:
    sample = summary["sample"]
    severity = summary["severity_distribution"]
    loggers = summary["logger_distribution"]
    lengths = summary["message_length_characters"]
    timestamps = summary["timestamp_distribution"]
    exact_messages = summary["exact_messages"]
    templates = summary["normalized_templates"]
    events = summary["event_distribution"]
    if not all(
        isinstance(section, dict)
        for section in (
            sample,
            loggers,
            lengths,
            timestamps,
            exact_messages,
            templates,
            events,
            block_summary,
        )
    ) or not isinstance(severity, list):
        raise TypeError("Unexpected profile summary structure.")

    lines = [
        "# HDFS v1 Sample Data Profiling Report",
        "",
        "## Scope and Method",
        "",
        (
            f"This report profiles **{sample['sample_records']:,} records** from the "
            "existing deterministic HDFS v1 sample only. It does not read the original "
            "`HDFS.log`, use anomaly labels, or perform preprocessing or ML."
        ),
        "",
        f"- Sample: `{sample['sample_path']}`",
        f"- Sample SHA-256: `{sample['sample_sha256']}`",
        f"- Seed: {sample.get('random_seed')}; algorithm: {sample.get('sampling_algorithm')}",
        "- Percentages use the complete sample count unless noted otherwise.",
        "",
        "## Severity",
        "",
        "| Severity | Count | Percent |",
        "|---|---:|---:|",
    ]
    for severity_row in severity:
        lines.append(
            f"| {severity_row['severity']} | {severity_row['count']:,} | "
            f"{severity_row['percentage']:.6f}% |"
        )

    lines.extend(
        [
            "",
            "## Top Loggers",
            "",
            "| Rank | Logger | Count | Percent |",
            "|---:|---|---:|---:|",
        ]
    )
    for rank, logger_row in enumerate(loggers["top_20"], start=1):
        lines.append(
            f"| {rank} | `{logger_row['logger']}` | {logger_row['count']:,} | "
            f"{logger_row['percentage']:.6f}% |"
        )

    percentile_values = lengths["percentiles_linear_interpolation"]
    lines.extend(
        [
            "",
            "## Message Length",
            "",
            (
                f"Measured in {lengths['unit']}: min **{lengths['minimum']}**, "
                f"max **{lengths['maximum']}**, mean **{lengths['mean']}**, "
                f"median **{lengths['median']}**."
            ),
            "",
            "Linear-interpolated percentiles: "
            + ", ".join(
                f"{name.upper()}={value}"
                for name, value in percentile_values.items()
            )
            + ".",
            "",
            "## Timestamp Distribution",
            "",
            (
                f"Valid timestamp tokens: {timestamps['valid_timestamp_records']:,}; "
                f"invalid/unparseable: {timestamps['invalid_timestamp_records']:,}. "
                f"Observed token bounds: `{timestamps['earliest_token_bound']}` to "
                f"`{timestamps['latest_token_bound']}`."
            ),
            "",
            (
                "Temporal buckets use the source `YYMMDD HHMMSS` text directly. "
                "No century or timezone is inferred; bounds are lexicographic token "
                "bounds, not timezone-aware absolute instants. February 29 is accepted "
                "without checking leap-year status because the century is unknown."
            ),
            "",
            (
                f"Distinct day/hour/minute buckets: {timestamps['unique_day_buckets']:,} / "
                f"{timestamps['unique_hour_buckets']:,} / "
                f"{timestamps['unique_minute_buckets']:,}."
            ),
            "",
            "## Exact Messages and Normalized Templates",
            "",
            (
                f"There are {exact_messages['distinct_count']:,} distinct exact message "
                f"strings and {templates['distinct_count']:,} normalized templates. "
                "Exact-message counts do not apply normalization."
            ),
            "",
            "### Top Exact Messages",
            "",
            "| Rank | Count | Percent | Exact message |",
            "|---:|---:|---:|---|",
        ]
    )
    for exact_row in exact_messages["top_30"][:10]:
        lines.append(
            f"| {exact_row['rank']} | {exact_row['count']:,} | "
            f"{exact_row['percentage']:.6f}% | "
            f"`{_markdown_cell(exact_row['pattern'])}` |"
        )

    lines.extend(
        [
            "",
            "### Frequent Normalized Templates",
            "",
            "| Rank | Count | Percent | Template |",
            "|---:|---:|---:|---|",
        ]
    )
    for template_row in templates["top_30"][:20]:
        lines.append(
            f"| {template_row['rank']} | {template_row['count']:,} | "
            f"{template_row['percentage']:.6f}% | "
            f"`{_markdown_cell(template_row['pattern'])}` |"
        )

    lines.extend(
        [
            "",
            "### Rare and Frequent Event Patterns",
            "",
            (
                f"A template is rare when its count is **at most "
                f"{events['rare_threshold_count_inclusive']:,}** "
                f"({RARE_PATTERN_SHARE:.1%} of the sample, floored with a minimum of 1); "
                "otherwise it is frequent."
            ),
            "",
            (
                f"Rare: {events['rare_template_count']:,} templates / "
                f"{events['rare_template_occurrences']:,} records. Frequent: "
                f"{events['frequent_template_count']:,} templates / "
                f"{events['frequent_template_occurrences']:,} records."
            ),
            "",
            "Examples of rare templates (lowest counts first):",
            "",
        ]
    )
    for rare_row in events["rare_template_examples"][:20]:
        lines.append(
            f"- Count {rare_row['count']}: "
            f"`{_markdown_cell(rare_row['pattern'])}`"
        )

    lines.extend(
        [
            "",
            "## HDFS Block IDs",
            "",
            (
                f"Records containing block IDs: "
                f"{block_summary['records_containing_block_ids']:,} of "
                f"{block_summary['sample_records']:,}; distinct IDs: "
                f"{block_summary['distinct_block_ids']:,}; total identifier "
                f"occurrences: {block_summary['block_id_occurrences']:,}."
            ),
            "",
            "| Rank | Block ID | Occurrences |",
            "|---:|---|---:|",
        ]
    )
    for block_row in block_summary["top_20_block_ids"][:10]:
        lines.append(
            f"| {block_row['rank']} | `{block_row['pattern']}` | "
            f"{block_row['count']:,} |"
        )

    lines.extend(
        [
            "",
            "## Normalization Assumptions and Limitations",
            "",
            *(f"- {rule}" for rule in _normalization_rules()),
            "- IPv4-like strings are recognized lexically; octet ranges are not validated.",
            (
                "- Slash-prefixed path-like text is masked as a whole; path "
                "semantics are not verified."
            ),
            "- Similar normalized templates can combine distinct exact messages.",
            (
                "- The uniform reservoir sample may omit rare source patterns and "
                "does not provide full-dataset counts."
            ),
            (
                "- Timestamp meanings, century, timezone, and the third log field's "
                "semantics remain unverified."
            ),
            "",
            "## Outputs",
            "",
            (
                "- Structured summary, severity/logger distributions, message "
                "patterns, temporal buckets, and block summary are under "
                "`storage/processed/hdfs_v1/profiling/`."
            ),
            (
                "- No plots were generated because Matplotlib is not installed "
                "in the existing ML-engine environment; no dependency was added."
            ),
            "",
        ]
    )
    with path.open("w", encoding="utf-8", newline="\n") as output:
        output.write("\n".join(lines))


def _markdown_cell(value: str) -> str:
    return value.replace("|", r"\|").replace("`", "'").replace("\n", r"\n")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Profile the deterministic HDFS v1 JSONL sample."
    )
    parser.add_argument("--metadata", type=Path, default=DEFAULT_SAMPLE_METADATA_PATH)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_PROFILE_DIR)
    parser.add_argument("--report", type=Path, default=DEFAULT_PROFILING_REPORT_PATH)
    arguments = parser.parse_args()

    artifacts = profile_sample(
        metadata_path=arguments.metadata,
        output_dir=arguments.output_dir,
        report_path=arguments.report,
    )
    print(
        json.dumps(
            {
                "summary": str(artifacts.summary_path),
                "severity_distribution": str(artifacts.severity_csv_path),
                "logger_distribution": str(artifacts.logger_csv_path),
                "top_message_patterns": str(artifacts.message_patterns_csv_path),
                "temporal_distribution": str(artifacts.temporal_csv_path),
                "block_id_summary": str(artifacts.block_summary_path),
                "report": str(artifacts.report_path),
            },
            sort_keys=True,
        )
    )


if __name__ == "__main__":
    main()
