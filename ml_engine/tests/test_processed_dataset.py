"""Integration tests for canonical processed HDFS v1 dataset generation."""

import hashlib
import json
from pathlib import Path
from typing import Any

import pytest

from log_cluster.features.dataset import generate_processed_dataset
from log_cluster.parsing.hdfs import ParsedHdfsRecord, parse_hdfs_line


def _write_sample(tmp_path: Path) -> tuple[Path, Path, list[dict[str, Any]]]:
    sample_path = tmp_path / "sample.jsonl"
    source_lines = (8, 21, 100)
    messages = (
        "Receiving block blk_1 blk_2 src: /10.1.2.3:50010 dest: /10.1.2.4:50010",
        "BLOCK* NameSystem.addStoredBlock: blockMap updated: 10.1.2.5:50010 "
        "is added to blk_3 size 0032",
        "BLOCK* NameSystem.addStoredBlock: blockMap updated: 10.1.2.5:50010 "
        "is added to blk_3 size 0032",
    )
    records: list[dict[str, Any]] = []
    with sample_path.open("w", encoding="utf-8", newline="\n") as sample:
        for line_number, message in zip(source_lines, messages, strict=True):
            raw_line = (
                "081109 203518 000143 INFO dfs.FSNamesystem: "
                f"{message}"
            )
            parsed = parse_hdfs_line(raw_line.encode("utf-8"), line_number)
            assert isinstance(parsed, ParsedHdfsRecord)
            record = {
                "line_number": parsed.line_number,
                "date_token": parsed.date_token,
                "time_token": parsed.time_token,
                "timestamp_text": parsed.timestamp_text,
                "integer_field": parsed.integer_field,
                "severity": parsed.severity,
                "logger": parsed.logger,
                "message": parsed.message,
                "raw_line": parsed.raw_line,
            }
            records.append(record)
            sample.write(json.dumps(record, sort_keys=True) + "\n")

    sample_hash = hashlib.sha256(sample_path.read_bytes()).hexdigest()
    line_digest = hashlib.sha256()
    for line_number in source_lines:
        line_digest.update(f"{line_number}\n".encode("ascii"))
    metadata_path = tmp_path / "sample.metadata.json"
    metadata_path.write_text(
        json.dumps(
            {
                "output_paths": {"sample": str(sample_path)},
                "sample_sha256": sample_hash,
                "sample_size_selected": len(records),
                "selected_line_numbers_sha256": line_digest.hexdigest(),
                "sampling_algorithm": "Algorithm R",
                "random_seed": 42,
                "source_path": str(tmp_path / "HDFS.log"),
                "source_sha256": "source-hash-from-sampling-metadata",
                "source_size_bytes": 1,
            }
        ),
        encoding="utf-8",
    )
    return metadata_path, sample_path, records


def test_generates_streamable_canonical_dataset_deterministically(tmp_path: Path) -> None:
    metadata_path, sample_path, source_records = _write_sample(tmp_path)
    original_sample_hash = hashlib.sha256(sample_path.read_bytes()).hexdigest()

    first = generate_processed_dataset(metadata_path, tmp_path / "final_one")
    second = generate_processed_dataset(metadata_path, tmp_path / "final_two")

    assert first.record_count == len(source_records) == 3
    assert first.output_sha256 == second.output_sha256
    assert first.output_size_bytes == first.dataset_path.stat().st_size
    assert hashlib.sha256(first.dataset_path.read_bytes()).hexdigest() == first.output_sha256
    assert hashlib.sha256(sample_path.read_bytes()).hexdigest() == original_sample_hash

    with first.dataset_path.open("r", encoding="utf-8") as output:
        processed_records = [json.loads(line) for line in output]
    assert [record["source"]["line_number"] for record in processed_records] == [8, 21, 100]
    assert processed_records[0]["parsed"]["block_ids"] == ["blk_1", "blk_2"]
    assert processed_records[0]["numeric"]["block_id_count"] == 2
    assert processed_records[0]["numeric"]["ip_endpoint_count"] == 2
    assert processed_records[0]["optional"]["ip_endpoints"][0]["port"] == "50010"
    assert processed_records[1]["numeric"]["numeric_attributes"][0]["raw_value"] == "0032"
    assert len(processed_records) == 3
    assert processed_records[1]["text"] == processed_records[2]["text"]
    assert (
        processed_records[1]["source"]["line_number"]
        != processed_records[2]["source"]["line_number"]
    )

    metadata = json.loads(first.metadata_path.read_text(encoding="utf-8"))
    validation = json.loads(first.validation_path.read_text(encoding="utf-8"))
    assert metadata["schema_version"] == "hdfs_v1_features_v1"
    assert metadata["output"]["sha256"] == first.output_sha256
    assert metadata["input"]["original_source"]["opened_by_this_generation"] is False
    assert validation["validation_passed"] is True
    assert validation["checks"]["normalized_messages_deterministic"] is True
    assert validation["missing_source_line_numbers"] == 0
    assert validation["duplicate_source_line_numbers"] == 0


def test_rejects_sample_checksum_mismatch_before_creating_output(tmp_path: Path) -> None:
    metadata_path, _, _ = _write_sample(tmp_path)
    metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
    metadata["sample_sha256"] = "0" * 64
    metadata_path.write_text(json.dumps(metadata), encoding="utf-8")
    output_dir = tmp_path / "must_not_be_created"

    with pytest.raises(ValueError, match="checksum"):
        generate_processed_dataset(metadata_path, output_dir)

    assert not output_dir.exists()
