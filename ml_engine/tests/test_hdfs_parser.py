"""Focused tests for lossless HDFS v1 line parsing."""

import pytest

from log_cluster.parsing.hdfs import (
    MalformedHdfsRecord,
    ParsedHdfsRecord,
    parse_hdfs_line,
)


def _line(
    message: str,
    *,
    date: str = "081109",
    time: str = "203518",
    integer_field: str = "000143",
    severity: str = "INFO",
    logger: str = "dfs.DataNode$DataXceiver",
) -> bytes:
    return (
        f"{date} {time} {integer_field} {severity} {logger}: {message}"
    ).encode()


def test_preserves_fields_message_values_and_all_block_ids() -> None:
    message = (
        "allocate /mnt/hadoop/job_200811/job.xml "
        "/mnt/hadoop/job_200812/job.jar /mnt/hadoop/job_200813/job.split: "
        "size=67108864 blk_-123 blk_456 BLK_789 blk_-123 /10.250.1.2:50010"
    )
    raw_line = _line(message)

    parsed = parse_hdfs_line(raw_line, 108)

    assert isinstance(parsed, ParsedHdfsRecord)
    assert parsed.line_number == 108
    assert parsed.date_token == "081109"
    assert parsed.time_token == "203518"
    assert parsed.timestamp_text == "081109 203518"
    assert parsed.integer_field == "000143"
    assert parsed.severity == "INFO"
    assert parsed.logger == "dfs.DataNode$DataXceiver"
    assert parsed.message == message
    assert parsed.block_ids == ("blk_-123", "blk_456", "BLK_789", "blk_-123")
    assert parsed.raw_line == raw_line.decode("utf-8")


@pytest.mark.parametrize("line_ending", [b"\n", b"\r\n"])
def test_supports_lf_and_crlf_without_including_terminator(
    line_ending: bytes,
) -> None:
    raw_line = _line("event: retained  ")

    parsed = parse_hdfs_line(raw_line + line_ending, 9)

    assert isinstance(parsed, ParsedHdfsRecord)
    assert parsed.line_number == 9
    assert parsed.raw_line == raw_line.decode("utf-8")
    assert parsed.message == "event: retained  "


@pytest.mark.parametrize(
    ("date", "time"),
    [
        ("081332", "203518"),
        ("081131", "203518"),
        ("081109", "246000"),
        ("081109", "236060"),
    ],
)
def test_rejects_impossible_calendar_or_clock_values(date: str, time: str) -> None:
    parsed = parse_hdfs_line(_line("event", date=date, time=time), 27)

    assert isinstance(parsed, MalformedHdfsRecord)
    assert parsed.line_number == 27
    assert parsed.failure_reason == "invalid_timestamp"


@pytest.mark.parametrize(
    ("date", "time"),
    [
        ("081109", "203518"),
        ("080229", "203518"),
        ("000229", "203518"),
    ],
)
def test_accepts_valid_tokens_without_inventing_century(
    date: str, time: str
) -> None:
    parsed = parse_hdfs_line(_line("", date=date, time=time), 4)

    assert isinstance(parsed, ParsedHdfsRecord)
    assert parsed.date_token == date
    assert parsed.time_token == time
    assert parsed.timestamp_text == f"{date} {time}"
    assert parsed.message == ""


@pytest.mark.parametrize(
    ("raw_line", "failure_reason"),
    [
        (b"081109 203518 INFO dfs.Reader: missing integer", "invalid_record_format"),
        (b"081109 203518 143 dfs.Reader: missing severity", "invalid_record_format"),
        (b"081109 203518 143 INFO dfs.Reader", "missing_logger_message_delimiter"),
        (b"081109 203518 143 INFO : empty logger", "empty_logger"),
        (b"not an HDFS record", "invalid_record_format"),
    ],
)
def test_reports_malformed_records_with_original_line_number(
    raw_line: bytes, failure_reason: str
) -> None:
    parsed = parse_hdfs_line(raw_line, 61)

    assert isinstance(parsed, MalformedHdfsRecord)
    assert parsed.line_number == 61
    assert parsed.failure_reason == failure_reason


def test_empty_and_blank_messages_are_not_confused() -> None:
    empty = parse_hdfs_line(_line(""), 1)
    blank = parse_hdfs_line(b" \t\r\n", 2)

    assert isinstance(empty, ParsedHdfsRecord)
    assert empty.message == ""
    assert empty.raw_line.endswith("dfs.DataNode$DataXceiver: ")
    assert blank is None

