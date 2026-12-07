"""Tests for the bounded, sample-only HDFS data-quality audit."""

import csv
import hashlib
import json
from dataclasses import asdict
from pathlib import Path

import pytest

from log_cluster.analytics.quality import audit_sample
from log_cluster.parsing.hdfs import ParsedHdfsRecord, parse_hdfs_line


def _record(raw_line: str, line_number: int) -> dict[str, object]:
    parsed = parse_hdfs_line(raw_line.encode("utf-8"), line_number)
    assert isinstance(parsed, ParsedHdfsRecord)
    return asdict(parsed)


def _create_sample(
    directory: Path,
    records: list[dict[str, object] | str],
) -> Path:
    sample_path = directory / "sample.jsonl"
    encoded_records = [
        (
            json.dumps(record, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
            if isinstance(record, dict)
            else record.encode("utf-8")
        )
        for record in records
    ]
    sample_bytes = b"".join(record + b"\n" for record in encoded_records)
    sample_path.write_bytes(sample_bytes)
    line_numbers = [
        record["line_number"]
        for record in records
        if isinstance(record, dict)
        and isinstance(record.get("line_number"), int)
        and not isinstance(record.get("line_number"), bool)
    ]
    metadata_path = directory / "sample.metadata.json"
    metadata_path.write_text(
        json.dumps(
            {
                "output_paths": {"sample": str(sample_path)},
                "selected_record_count": len(records),
                "sample_sha256": hashlib.sha256(sample_bytes).hexdigest(),
                "selected_line_numbers_sha256": hashlib.sha256(
                    "".join(f"{line_number}\n" for line_number in line_numbers).encode("ascii")
                ).hexdigest(),
                "sampling_algorithm": "Algorithm R",
                "random_seed": 42,
            }
        ),
        encoding="utf-8",
    )
    return metadata_path


def _read_json(path: Path) -> dict[str, object]:
    return json.loads(path.read_text(encoding="utf-8"))


def test_missing_empty_values_duplicates_and_line_number_provenance(
    tmp_path: Path,
) -> None:
    first = _record(
        "081109 203518 143 INFO dfs.Reader: First event",
        10,
    )
    duplicate = _record(
        "081109 203517 143 INFO dfs.Reader: Duplicate event",
        20,
    )
    duplicate_again = _record(
        "081109 203517 143 INFO dfs.Reader: Duplicate event",
        30,
    )
    missing_logger = _record("081109 203519 143 INFO dfs.Writer: ", 40)
    del missing_logger["logger"]
    artifacts = audit_sample(
        _create_sample(
            tmp_path,
            [first, duplicate, duplicate_again, missing_logger, "not-json", "null"],
        ),
        tmp_path / "quality",
        tmp_path / "report.md",
        spill_unique_limit=2,
    )

    with artifacts.field_quality_path.open(encoding="utf-8", newline="") as source:
        fields = {row["field"]: row for row in csv.DictReader(source)}
    assert fields["logger"]["missing_count"] == "3"
    assert fields["message"]["empty_string_count"] == "1"
    assert fields["message"]["empty_value_allowed"] == "True"

    summary = _read_json(artifacts.summary_path)
    duplicate_analysis = summary["duplicate_analysis"]
    assert duplicate_analysis["exact_raw_log_records"]["duplicate_excess_records"] == 1
    assert duplicate_analysis["duplicate_parsed_record_content"]["duplicate_excess_records"] == 1
    assert summary["sample"]["selected_line_numbers_sha256_matches_metadata"] is True
    integrity = summary["parser_integrity"]
    assert integrity["invalid_json_records"] == 1
    assert integrity["non_object_json_records"] == 1
    assert integrity["invalid_source_line_number_records"] == 2


def test_timestamp_block_id_template_and_parser_quality(tmp_path: Path) -> None:
    records = [
        _record(
            "081109 203518 143 INFO dfs.Reader: Received blk_12 blk_14 blk_bad",
            3,
        ),
        _record("081109 203517 143 INFO dfs.Reader: Received blk_13", 8),
        _record("081109  203517 143 INFO dfs.Reader: Received blk_13", 11),
        _record("081109 203519 143 INFO dfs.Reader: Received blk_15", 19),
        {
            **_record("081109 203518 143 WARN dfs.Writer: ", 27),
            "date_token": "081332",
            "time_token": "256100",
            "timestamp_text": "081332 256100",
            "raw_line": "081332 256100 143 WARN dfs.Writer: ",
        },
        _record("081110 000000 143 INFO dfs.Reader: No message", 31),
    ]
    records[-1]["message"] = None
    artifacts = audit_sample(
        _create_sample(tmp_path, records),
        tmp_path / "quality",
        tmp_path / "report.md",
        spill_unique_limit=2,
    )

    timestamps = _read_json(artifacts.timestamp_quality_path)
    assert timestamps["valid_timestamps"] == 5
    assert timestamps["invalid_timestamp_records"] == 1
    assert timestamps["out_of_order_adjacent_pairs"] == 1
    assert timestamps["equal_adjacent_pairs"] == 1
    assert timestamps["increasing_adjacent_pairs"] == 2

    blocks = _read_json(artifacts.block_id_quality_path)
    assert blocks["records_by_block_like_token_count"] == {
        "zero": 1,
        "one": 3,
        "multiple": 1,
        "unknown": 1,
    }
    assert blocks["valid_block_id_occurrences"] == 5
    assert blocks["distinct_valid_block_ids"] == 4
    assert blocks["malformed_block_id_occurrences"] == 1
    assert blocks["records_with_malformed_looking_ids"] == 1

    with artifacts.template_collision_path.open(encoding="utf-8", newline="") as source:
        collision_rows = list(csv.DictReader(source))
    collision = next(
        row for row in collision_rows if row["normalized_template"] == "Received <BLOCK_ID>"
    )
    assert collision["distinct_original_messages"] == "2"
    assert collision["potential_over_normalization"] == "yes"

    integrity = _read_json(artifacts.summary_path)["parser_integrity"]
    assert integrity["raw_line_roundtrip_success_records"] == 5
    assert integrity["message_inconsistent_records"] == 2
    assert integrity["parsed_field_mismatch_counts"]["message"] == 1
    fields = _read_json(artifacts.summary_path)["field_quality"]
    message_quality = next(row for row in fields if row["field"] == "message")
    block_ids_quality = next(row for row in fields if row["field"] == "block_ids")
    assert message_quality["null_count"] == 1
    assert block_ids_quality["missing_count"] == 0
    assert block_ids_quality["type_mismatch_count"] == 0
    duplicate_analysis = _read_json(artifacts.duplicate_analysis_path)
    assert duplicate_analysis["exact_raw_log_records"]["duplicate_excess_records"] == 0
    assert (
        duplicate_analysis["duplicate_parsed_record_content"]["duplicate_excess_records"]
        == 1
    )


def test_empty_input_and_deterministic_outputs(tmp_path: Path) -> None:
    first_metadata = _create_sample(tmp_path, [])
    first = audit_sample(
        first_metadata,
        tmp_path / "quality-one",
        tmp_path / "report-one.md",
        spill_unique_limit=2,
    )
    second = audit_sample(
        first_metadata,
        tmp_path / "quality-two",
        tmp_path / "report-two.md",
        spill_unique_limit=2,
    )

    assert _read_json(first.summary_path)["sample"]["sample_records"] == 0
    assert _read_json(first.block_id_quality_path)["distinct_valid_block_ids"] == 0
    assert first.summary_path.read_bytes() == second.summary_path.read_bytes()
    assert first.field_quality_path.read_bytes() == second.field_quality_path.read_bytes()
    assert first.duplicate_analysis_path.read_bytes() == second.duplicate_analysis_path.read_bytes()
    assert first.timestamp_quality_path.read_bytes() == second.timestamp_quality_path.read_bytes()
    assert first.block_id_quality_path.read_bytes() == second.block_id_quality_path.read_bytes()
    assert first.template_collision_path.read_bytes() == second.template_collision_path.read_bytes()
    assert first.report_path.read_bytes() == second.report_path.read_bytes()


def test_checksum_mismatch_stops_before_creating_outputs(tmp_path: Path) -> None:
    sample_record = _record("081109 203518 143 INFO dfs.Reader: Event", 1)
    metadata_path = _create_sample(tmp_path, [sample_record])
    sample_path = tmp_path / "sample.jsonl"
    sample_path.write_bytes(sample_path.read_bytes() + b" ")
    output_dir = tmp_path / "quality"

    with pytest.raises(ValueError, match="SHA-256"):
        audit_sample(metadata_path, output_dir, tmp_path / "report.md")

    assert not output_dir.exists()
