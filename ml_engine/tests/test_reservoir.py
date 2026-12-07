"""Focused tests for HDFS v1 parsing and deterministic reservoir sampling."""

import json
from pathlib import Path

from log_cluster.ingestion.reservoir import sample_hdfs_file


def _record(message: str, integer_field: str = "143") -> bytes:
    return (
        f"081109 203518 {integer_field} INFO dfs.DataNode$DataXceiver: {message}"
    ).encode()


def _line_numbers(sample_path: Path) -> list[int]:
    with sample_path.open(encoding="utf-8") as sample:
        return [json.loads(line)["line_number"] for line in sample]


def test_algorithm_r_selects_from_entire_stream_deterministically(tmp_path: Path) -> None:
    source = tmp_path / "source.log"
    source.write_bytes(b"\n".join(_record(f"event {number}") for number in range(30)))

    first = sample_hdfs_file(source, tmp_path / "first", sample_size=7, random_seed=42)
    second = sample_hdfs_file(source, tmp_path / "second", sample_size=7, random_seed=42)

    assert _line_numbers(first.sample_path) == _line_numbers(second.sample_path)
    assert len(_line_numbers(first.sample_path)) == 7
    assert _line_numbers(first.sample_path) != list(range(1, 8))
    assert first.sample_sha256 == second.sample_sha256
    assert first.selected_line_numbers_sha256 == second.selected_line_numbers_sha256


def test_different_seeds_produce_different_samples(tmp_path: Path) -> None:
    source = tmp_path / "source.log"
    source.write_bytes(b"\n".join(_record(f"event {number}") for number in range(100)))

    first = sample_hdfs_file(source, tmp_path / "first", sample_size=12, random_seed=1)
    second = sample_hdfs_file(source, tmp_path / "second", sample_size=12, random_seed=2)

    assert _line_numbers(first.sample_path) != _line_numbers(second.sample_path)


def test_counts_valid_malformed_blank_and_preserves_original_line_numbers(
    tmp_path: Path,
) -> None:
    source = tmp_path / "source.log"
    source.write_bytes(
        _record("first")
        + b"\r\n"
        + b"\r\n"
        + b"not an HDFS record\n"
        + _record("last", integer_field="000143")
    )

    result = sample_hdfs_file(source, tmp_path / "out", sample_size=10)

    assert result.total_physical_lines == 4
    assert result.valid_records == 2
    assert result.malformed_records == 1
    assert result.blank_records == 1
    assert result.selected_records == 2
    assert _line_numbers(result.sample_path) == [1, 4]
    with result.malformed_report_path.open(encoding="utf-8") as report_file:
        report = json.load(report_file)
    assert report["examples"][0]["line_number"] == 3
    assert report["examples"][0]["failure_reason"] == "invalid_record_format"


def test_parser_preserves_fields_colons_and_mixed_line_endings(tmp_path: Path) -> None:
    source = tmp_path / "source.log"
    source.write_bytes(
        _record("source /10.250.19.102:54106: retained", integer_field="000143")
        + b"\r\n"
        + _record("next: still message", integer_field="000001")
        + b"\n"
    )

    result = sample_hdfs_file(source, tmp_path / "out", sample_size=2)
    with result.sample_path.open(encoding="utf-8") as sample:
        records = [json.loads(line) for line in sample]

    assert records[0]["timestamp_text"] == "081109 203518"
    assert records[0]["integer_field"] == "000143"
    assert records[0]["logger"] == "dfs.DataNode$DataXceiver"
    assert records[0]["message"] == "source /10.250.19.102:54106: retained"
    assert records[0]["raw_line"].endswith("source /10.250.19.102:54106: retained")
    assert records[1]["message"] == "next: still message"


def test_empty_input_creates_empty_outputs_and_zero_counts(tmp_path: Path) -> None:
    source = tmp_path / "empty.log"
    source.write_bytes(b"")

    result = sample_hdfs_file(source, tmp_path / "out", sample_size=5)

    assert result.total_physical_lines == 0
    assert result.valid_records == 0
    assert result.selected_records == 0
    assert result.sample_path.read_bytes() == b""


def test_source_file_is_not_modified(tmp_path: Path) -> None:
    source = tmp_path / "source.log"
    source.write_bytes(_record("immutable"))
    original_bytes = source.read_bytes()
    original_stat = source.stat()

    sample_hdfs_file(source, tmp_path / "out", sample_size=1)

    final_stat = source.stat()
    assert source.read_bytes() == original_bytes
    assert final_stat.st_size == original_stat.st_size
    assert final_stat.st_mtime_ns == original_stat.st_mtime_ns


def test_oversized_physical_line_is_drained_and_counted(tmp_path: Path) -> None:
    source = tmp_path / "source.log"
    source.write_bytes(_record("valid") + b"\n" + (b"x" * 150) + b"\n")

    result = sample_hdfs_file(
        source,
        tmp_path / "out",
        sample_size=2,
        max_record_bytes=100,
    )

    assert result.total_physical_lines == 2
    assert result.valid_records == 1
    assert result.malformed_records == 1
    with result.malformed_report_path.open(encoding="utf-8") as report_file:
        report = json.load(report_file)
    assert report["examples"][0]["failure_reason"] == "record_too_long"
