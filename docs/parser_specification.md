# HDFS v1 Parser Specification

## Scope

The parser supports LogHub HDFS v1 records only. It parses one physical log
line at a time and does not normalize or rewrite message content. The expected
field order is:

```text
YYMMDD HHMMSS INTEGER SEVERITY LOGGER: MESSAGE
```

The implementation version recorded in processed-dataset metadata is
`hdfs_parser_v1`.

The date format is six digits, the time format is six digits, and the third
field is retained as a string. The third field's semantics are not inferred.
No timestamp century or timezone is assigned.

## Parsed Record Schema

`ParsedHdfsRecord` contains:

| Field | Type | Behavior |
|---|---|---|
| `line_number` | integer | Original physical source line number, 1-based; never renumbered after filtering. |
| `date_token` | string | Exact six-character date token. |
| `time_token` | string | Exact six-character time token. |
| `timestamp_text` | string | Date and time tokens joined by one space; no century or timezone is added. |
| `integer_field` | string | Exact third field, including leading zeroes. |
| `severity` | string | Severity token from the record prefix. |
| `logger` | string | Logger text before the first logger/message `: ` delimiter. |
| `message` | string | Complete text after that delimiter, unchanged; may be empty. |
| `block_ids` | tuple of strings | Every message token matching `blk_-?\d+`, in order, preserving spelling and repeats. Serialized JSON represents this as an array. |
| `raw_line` | string | Entire decoded line content exactly as read, excluding its LF or CRLF terminator. |

The existing 300,000-record sample predates the `block_ids` field and is not
rewritten by this phase. Parsing its `raw_line` derives the block IDs for
validation; new records serialized from `ParsedHdfsRecord` include the field.

## Parsing and Preservation Rules

- Accept LF and CRLF line terminators. Remove exactly the physical line
  terminator before parsing and storing `raw_line`; do not trim other content.
- Decode record bytes as strict UTF-8. Invalid UTF-8 is returned as malformed
  with a bounded excerpt.
- Match the fixed date, time, integer, and severity prefix. Spaces or tabs
  separate fields. Preserve the integer field as text.
- Find the first `: ` after the fixed prefix to separate logger from message.
  Colons later in the message—including endpoint ports, exception text, and
  paths—remain part of the message.
- Preserve the entire message remainder, including paths, IP addresses, ports,
  numeric values, operation names, punctuation, and trailing spaces. An empty
  remainder is a valid parsed message.
- Extract block IDs as additional structured values; do not remove or replace
  them in `message` or `raw_line`. Repeated IDs and their original spelling
  remain represented in `block_ids`.
- Do not replace numbers, paths, IP addresses, ports, job IDs, operation names,
  or event verbs. Normalization is outside this parser's scope.

## Timestamp Validation

The parser validates token shape and calendar/clock ranges without constructing
a date-time object:

- Month must be 01-12; day must be valid for the month, with February allowing
  up to 29.
- Hour must be 00-23; minute and second must each be 00-59.
- `YYMMDD` does not provide a century. For February 29, a nonzero two-digit
  year is accepted only when divisible by four; `YY=00` is accepted as
  century-ambiguous rather than assigned a century. The parser does not claim
  that an ambiguous leap day is valid in a specific Gregorian century.
- Invalid calendar or clock values produce a `MalformedHdfsRecord` with
  `failure_reason="invalid_timestamp"`. The original line number and a bounded
  raw-line excerpt are retained in the diagnostic.

## Blank and Malformed Input

- Empty or whitespace-only physical lines return `None`; the streaming caller
  counts them as blank rather than treating them as valid records.
- Invalid format, invalid timestamps, missing logger/message separator, empty
  logger, invalid UTF-8, and oversized records return `MalformedHdfsRecord`.
- Malformed records are not silently discarded. Existing ingestion counts
  them and retains a bounded number of examples with their physical line
  numbers and failure reasons.
- The maximum record length is configured in bytes and excludes a recognized
  LF/CRLF terminator.

## Validation and Compatibility

Parser unit tests cover valid and invalid timestamps, missing fields, empty
messages, extra message colons, multiple/repeated block IDs, path and numeric
value preservation, LF/CRLF, malformed records, and original line numbers.
The existing JSONL sample remains immutable; validation reparses each stored
`raw_line`, compares its existing parsed fields and provenance, and derives
`block_ids` without loading the complete sample into memory.

The block-ID extraction pattern is intentionally lexical, not a complete
semantic validator for every possible HDFS identifier. The parser is
HDFS-specific and does not implement generic multi-dataset ingestion.
