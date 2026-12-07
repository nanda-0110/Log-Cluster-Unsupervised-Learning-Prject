"""Conservative parser for the observed HDFS v1 single-line format."""

import re
from dataclasses import dataclass

from log_cluster.config.paths import DEFAULT_MAX_RECORD_BYTES

_PREFIX_PATTERN = re.compile(
    r"^([0-9]{6})[ \t]+([0-9]{6})[ \t]+([0-9]+)[ \t]+([A-Z][A-Z0-9_]*)[ \t]+(.+)$"
)
_BLOCK_ID_PATTERN = re.compile(r"\bblk_-?\d+\b", re.IGNORECASE)
MALFORMED_EXCERPT_CHARACTERS = 500
PARSER_VERSION = "hdfs_parser_v1"


@dataclass(frozen=True, slots=True)
class ParsedHdfsRecord:
    """Parsed HDFS fields plus source-line provenance and the original line."""

    line_number: int
    date_token: str
    time_token: str
    timestamp_text: str
    integer_field: str
    severity: str
    logger: str
    message: str
    block_ids: tuple[str, ...]
    raw_line: str


@dataclass(frozen=True, slots=True)
class MalformedHdfsRecord:
    """Bounded diagnostic for one line that is not eligible for sampling."""

    line_number: int
    failure_reason: str
    raw_line_excerpt: str
    excerpt_truncated: bool


def parse_hdfs_line(
    raw_content: bytes,
    line_number: int,
    *,
    max_record_bytes: int = DEFAULT_MAX_RECORD_BYTES,
    is_oversized: bool = False,
) -> ParsedHdfsRecord | MalformedHdfsRecord | None:
    """Parse one line without inferring timestamp century, timezone, or field meaning.

    LF and CRLF terminators are excluded from ``raw_line``. A blank/whitespace-only
    line returns None; malformed content returns a bounded diagnostic instead.
    """
    line_content = _without_line_ending(raw_content)
    if not line_content.strip():
        return None

    excerpt, excerpt_truncated = _make_excerpt(line_content)

    if is_oversized or len(line_content) > max_record_bytes:
        return MalformedHdfsRecord(
            line_number=line_number,
            failure_reason="record_too_long",
            raw_line_excerpt=excerpt,
            excerpt_truncated=True,
        )

    try:
        raw_line = line_content.decode("utf-8", errors="strict")
    except UnicodeDecodeError:
        return MalformedHdfsRecord(
            line_number=line_number,
            failure_reason="invalid_utf8",
            raw_line_excerpt=excerpt,
            excerpt_truncated=excerpt_truncated,
        )

    match = _PREFIX_PATTERN.match(raw_line)
    if match is None:
        return MalformedHdfsRecord(
            line_number=line_number,
            failure_reason="invalid_record_format",
            raw_line_excerpt=excerpt,
            excerpt_truncated=excerpt_truncated,
        )

    date_token, time_token, integer_field, severity, logger_and_message = match.groups()
    if not _valid_timestamp(date_token, time_token):
        return MalformedHdfsRecord(
            line_number=line_number,
            failure_reason="invalid_timestamp",
            raw_line_excerpt=excerpt,
            excerpt_truncated=excerpt_truncated,
        )

    delimiter_position = logger_and_message.find(": ")
    if delimiter_position < 0:
        return MalformedHdfsRecord(
            line_number=line_number,
            failure_reason="missing_logger_message_delimiter",
            raw_line_excerpt=excerpt,
            excerpt_truncated=excerpt_truncated,
        )

    logger = logger_and_message[:delimiter_position]
    if not logger.strip():
        return MalformedHdfsRecord(
            line_number=line_number,
            failure_reason="empty_logger",
            raw_line_excerpt=excerpt,
            excerpt_truncated=excerpt_truncated,
        )

    message = logger_and_message[delimiter_position + 2 :]
    return ParsedHdfsRecord(
        line_number=line_number,
        date_token=date_token,
        time_token=time_token,
        timestamp_text=f"{date_token} {time_token}",
        integer_field=integer_field,
        severity=severity,
        logger=logger,
        message=message,
        block_ids=tuple(_BLOCK_ID_PATTERN.findall(message)),
        raw_line=raw_line,
    )


def _without_line_ending(raw_content: bytes) -> bytes:
    if raw_content.endswith(b"\r\n"):
        return raw_content[:-2]
    if raw_content.endswith(b"\n"):
        return raw_content[:-1]
    return raw_content


def _valid_timestamp(date_token: str, time_token: str) -> bool:
    year = int(date_token[:2])
    month = int(date_token[2:4])
    day = int(date_token[4:6])
    hour = int(time_token[:2])
    minute = int(time_token[2:4])
    second = int(time_token[4:6])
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
    if days_in_month is None or not 1 <= day <= days_in_month:
        return False
    if month == 2 and day == 29 and year != 0 and year % 4:
        return False
    return hour <= 23 and minute <= 59 and second <= 59


def _make_excerpt(raw_content: bytes) -> tuple[str, bool]:
    excerpt_bytes = raw_content[:MALFORMED_EXCERPT_CHARACTERS]
    excerpt = excerpt_bytes.decode("utf-8", errors="replace")
    return excerpt, len(raw_content) > MALFORMED_EXCERPT_CHARACTERS
