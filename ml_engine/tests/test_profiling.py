"""Tests for deterministic, sample-only HDFS profiling."""

import csv
import hashlib
import json
from pathlib import Path

from log_cluster.analytics.profiling import (
    normalize_message_template,
    profile_sample,
    rare_pattern_threshold,
)


def _record(
    message: str,
    *,
    severity: str = "INFO",
    logger: str = "dfs.Reader",
    date: str = "081109",
    time: str = "203518",
) -> dict[str, object]:
    return {
        "line_number": 1,
        "date_token": date,
        "time_token": time,
        "timestamp_text": f"{date} {time}",
        "integer_field": "143",
        "severity": severity,
        "logger": logger,
        "message": message,
        "raw_line": f"{date} {time} 143 {severity} {logger}: {message}",
    }


def _profile(tmp_path: Path, records: list[dict[str, object]]):
    sample_path = tmp_path / "sample.jsonl"
    sample_bytes = b"".join(
        json.dumps(record, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
        + b"\n"
        for record in records
    )
    sample_path.write_bytes(sample_bytes)
    metadata_path = tmp_path / "sample.metadata.json"
    metadata_path.write_text(
        json.dumps(
            {
                "output_paths": {"sample": str(sample_path)},
                "selected_record_count": len(records),
                "sample_sha256": hashlib.sha256(sample_bytes).hexdigest(),
                "sampling_algorithm": "Algorithm R",
                "random_seed": 42,
            }
        ),
        encoding="utf-8",
    )
    return profile_sample(
        metadata_path,
        tmp_path / "profile",
        tmp_path / "report.md",
        spill_unique_limit=2,
    )


def _read_json(path: Path) -> dict[str, object]:
    return json.loads(path.read_text(encoding="utf-8"))


def test_severity_logger_and_tied_output_ordering(tmp_path: Path) -> None:
    artifacts = _profile(
        tmp_path,
        [
            _record("first", severity="WARN", logger="dfs.Z"),
            _record("second", severity="INFO", logger="dfs.A"),
            _record("third", severity="WARN", logger="dfs.A"),
            _record("fourth", severity="INFO", logger="dfs.Z"),
        ],
    )

    with artifacts.severity_csv_path.open(encoding="utf-8", newline="") as source:
        severity = list(csv.DictReader(source))
    with artifacts.logger_csv_path.open(encoding="utf-8", newline="") as source:
        loggers = list(csv.DictReader(source))

    assert [(row["severity"], row["count"]) for row in severity] == [
        ("INFO", "2"),
        ("WARN", "2"),
    ]
    assert [(row["logger"], row["count"]) for row in loggers] == [
        ("dfs.A", "2"),
        ("dfs.Z", "2"),
    ]
    summary = _read_json(artifacts.summary_path)
    assert summary["severity_distribution"][0]["percentage"] == 50.0
    assert summary["logger_distribution"]["distinct_logger_count"] == 2


def test_message_length_statistics_and_exact_counts(tmp_path: Path) -> None:
    artifacts = _profile(
        tmp_path,
        [
            _record("x"),
            _record("abc"),
            _record("12345"),
            _record("abc"),
        ],
    )

    summary = _read_json(artifacts.summary_path)
    lengths = summary["message_length_characters"]
    assert lengths["minimum"] == 1
    assert lengths["maximum"] == 5
    assert lengths["mean"] == 3.0
    assert lengths["median"] == 3.0
    assert lengths["percentiles_linear_interpolation"]["p25"] == 2.5
    assert summary["exact_messages"]["top_30"][0]["pattern"] == "abc"
    assert summary["exact_messages"]["top_30"][0]["count"] == 2


def test_block_id_occurrences_and_distinct_values(tmp_path: Path) -> None:
    artifacts = _profile(
        tmp_path,
        [
            _record("blk_123 blk_123 blk_-45"),
            _record("no block here"),
            _record("blk_-45"),
        ],
    )

    summary = _read_json(artifacts.block_summary_path)
    assert summary["records_containing_block_ids"] == 2
    assert summary["block_id_occurrences"] == 4
    assert summary["distinct_block_ids"] == 2
    assert summary["top_20_block_ids"][0]["pattern"] == "blk_-45"
    assert summary["top_20_block_ids"][0]["count"] == 2


def test_normalization_masks_variable_values_without_mutating_input() -> None:
    message = (
        "Received blk_-123 from /10.1.2.3:50010 at "
        "/mnt/hadoop/job_20240101_0001/part-42 size 64"
    )

    normalized = normalize_message_template(message)

    assert normalized == (
        "Received <BLOCK_ID> from <IP>:<PORT> at <PATH> size <NUMBER>"
    )
    assert message.startswith("Received blk_-123")
    assert normalize_message_template("job_20240101_0001 finished in 12s") == (
        "<JOB_ID> finished in <NUMBER>s"
    )


def test_temporal_grouping_uses_original_tokens_without_century(
    tmp_path: Path,
) -> None:
    artifacts = _profile(
        tmp_path,
        [
            _record("a", date="081109", time="203518"),
            _record("b", date="081109", time="203519"),
            _record("c", date="081109", time="204501"),
            _record("d", date="081110", time="000000"),
            _record("bad", date="081332", time="253000"),
        ],
    )

    summary = _read_json(artifacts.summary_path)
    timestamps = summary["timestamp_distribution"]
    assert timestamps["earliest_token_bound"] == "081109 203518"
    assert timestamps["latest_token_bound"] == "081110 000000"
    assert timestamps["valid_timestamp_records"] == 4
    assert timestamps["invalid_timestamp_records"] == 1
    with artifacts.temporal_csv_path.open(encoding="utf-8", newline="") as source:
        rows = list(csv.DictReader(source))
    assert any(
        row["granularity"] == "minute"
        and row["timestamp_bucket"] == "081109 2035"
        and row["count"] == "2"
        for row in rows
    )


def test_empty_sample_writes_valid_empty_statistics(tmp_path: Path) -> None:
    artifacts = _profile(tmp_path, [])

    summary = _read_json(artifacts.summary_path)
    blocks = _read_json(artifacts.block_summary_path)
    assert summary["sample"]["sample_records"] == 0
    assert summary["message_length_characters"]["minimum"] is None
    assert summary["timestamp_distribution"]["earliest_token_bound"] is None
    assert blocks["distinct_block_ids"] == 0
    assert artifacts.message_patterns_csv_path.is_file()
    assert artifacts.report_path.is_file()


def test_rare_pattern_threshold_and_classification(tmp_path: Path) -> None:
    assert rare_pattern_threshold(0) == 1
    assert rare_pattern_threshold(3000) == 3
    artifacts = _profile(
        tmp_path,
        [
            _record("event 1"),
            _record("event 2"),
            _record("one-off"),
        ],
    )

    summary = _read_json(artifacts.summary_path)
    events = summary["event_distribution"]
    assert events["rare_threshold_count_inclusive"] == 1
    assert events["rare_template_count"] == 1
    assert events["frequent_template_count"] == 1
    with artifacts.message_patterns_csv_path.open(
        encoding="utf-8", newline=""
    ) as source:
        rows = list(csv.DictReader(source))
    template_rows = [
        row for row in rows if row["pattern_type"] == "normalized_template"
    ]
    assert {row["classification"] for row in template_rows} == {"rare", "frequent"}
