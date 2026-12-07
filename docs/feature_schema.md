# HDFS v1 Structured Feature Schema

## Scope and Version

This schema describes structured features extracted from successfully parsed
LogHub HDFS v1 records by `log_cluster.features.extraction`. The current
version is **`hdfs_v1_features_v1`**. Parsing remains in `hdfs.py`, and the
separate normalizer supplies cleaned and normalized message views. Extraction
does not modify the source record or use anomaly labels.

`extract_hdfs_features` accepts a `ParsedHdfsRecord` and returns an immutable
`HdfsFeatureRecord`. Passing a malformed or otherwise non-parsed value raises a
`TypeError`; malformed input is not silently converted to a feature record.
The sample JSONL remains unchanged and does not contain this derived schema.

## Canonical JSONL Serialization

The Phase 4.5 canonical processed dataset serializes the `HdfsFeatureRecord`
groups directly as one UTF-8 JSON object per line. The top-level
`schema_version` is `hdfs_v1_features_v1`; nested group and field names match
the record layout below. Python tuples serialize as JSON arrays. Optional
scalar attributes serialize as JSON `null` when unavailable, while
`optional.ip_endpoints` and `numeric.numeric_attributes` are arrays and may be
empty. Keys are serialized in sorted order for deterministic output. The
canonical dataset and its checksums are listed in
[`processed_dataset_report.md`](./processed_dataset_report.md).

## Record Layout

| Group | Fields |
|---|---|
| Schema | `schema_version` |
| Source | `source.line_number`, `source.raw_line` |
| Parsed | `parsed.date_token`, `parsed.time_token`, `parsed.timestamp_text`, `parsed.integer_field`, `parsed.severity`, `parsed.logger`, `parsed.block_ids` |
| Message text | `text.original_message`, `text.cleaned_message`, `text.normalized_message` |
| Categorical | `categorical.event_category`, `categorical.operation_name`, `categorical.responder_token` |
| Numeric | `numeric.message_character_length`, `numeric.whitespace_token_count`, `numeric.block_id_count`, `numeric.ip_endpoint_count`, `numeric.numeric_attributes` |
| Optional attributes | `optional.ip_endpoints` |

## Field Definitions

### Schema and Source

| Field | Type | Required | Extraction and limitations |
|---|---|---:|---|
| `schema_version` | `str` | Yes | Constant `hdfs_v1_features_v1`; consumers should check it before interpreting fields. |
| `source.line_number` | `int` | Yes | Original 1-based physical source line from the parser. |
| `source.raw_line` | `str` | Yes | Parser-preserved UTF-8 line content without its LF/CRLF terminator. Retained for traceability. |

### Parsed Fields

| Field | Type | Required | Extraction and limitations |
|---|---|---:|---|
| `parsed.date_token` | `str` | Yes | Original `YYMMDD` token; no century is inferred. |
| `parsed.time_token` | `str` | Yes | Original `HHMMSS` token; no timezone is inferred. |
| `parsed.timestamp_text` | `str` | Yes | Date and time tokens joined with one space; not converted to an absolute instant. |
| `parsed.integer_field` | `str` | Yes | Original third field, preserved as text; its meaning is not assumed. |
| `parsed.severity` | `str` | Yes | Parsed severity token; it is not rewritten or treated as a message category. |
| `parsed.logger` | `str` | Yes | Parsed logger/component text. |
| `parsed.block_ids` | `tuple[str, ...]` | Yes | Every block-ID token returned by the existing parser, in message order. IDs remain strings and may repeat. |

### Message Text

| Field | Type | Required | Extraction and limitations |
|---|---|---:|---|
| `text.original_message` | `str` | Yes | Exact parsed message remainder. It is not mutated. |
| `text.cleaned_message` | `str` | Yes | Original message with only leading/trailing spaces, tabs, CR, and LF removed. Internal structure is preserved. |
| `text.normalized_message` | `str` | Yes | Conservative normalizer output. Recognized block IDs, IPv4 addresses/attached valid ports, and strict job IDs may be masked; paths, filenames, operation words, status text, and generic numbers are retained. |

### Categorical Features

`event_category` is selected by explicit observed message prefixes and
structures. It is a useful coarse feature, not a complete HDFS event
ontology. `operation_name` retains a detected operation label when available;
it can be `None` for unmatched messages. A recognized operation may still
exist when no finer event category is available.

| `event_category` | Recognized structure |
|---|---|
| `block_reception` | `Receiving block ...` or `Received block ...` |
| `block_deletion` | `Deleting block ...`, `BLOCK* NameSystem.delete: ...`, or the observed `Unexpected error trying to delete block ...` |
| `block_allocation` | `BLOCK* NameSystem.allocateBlock: ...` |
| `block_verification` | `Verification succeeded for ...` |
| `block_storage_update` | `BLOCK* NameSystem.addStoredBlock: ...` |
| `block_offset_update` | `Changing block file offset of block ...` |
| `packet_response` | `PacketResponder ...` |
| `packet_handling` | `Receiving empty packet for block ...` |
| `data_transfer` | Observed `Served block`, `Transmitted block`, transfer-thread, `writeBlock`, `receiveBlock`, or transfer-exception forms |
| `replication` | `BLOCK* ask ... to replicate ...` or `PendingReplicationMonitor timed out block ...` |
| `other_unclassified` | No listed message pattern matched; text is still preserved unchanged in the original view. |

`operation_name` uses stable labels such as `NameSystem.allocateBlock`,
`PacketResponder`, `writeBlock`, `Served block`, and
`Changing block file offset`. These are extracted labels, not normalized
source text. `categorical.responder_token` is the recognized packet-responder
value kept as `str`; it is not treated as a measurement.

### Numeric Features

| Field | Type | Required | Extraction and limitations |
|---|---|---:|---|
| `numeric.message_character_length` | `int` | Yes | Python string length of `original_message` (Unicode code points). |
| `numeric.whitespace_token_count` | `int` | Yes | Number of whitespace-separated tokens in `cleaned_message`, using `str.split()`. |
| `numeric.block_id_count` | `int` | Yes | Number of parser-extracted block-ID occurrences, not distinct IDs. |
| `numeric.ip_endpoint_count` | `int` | Yes | Number of valid IPv4 address tokens found by the normalizer's shared matcher; an attached valid port is optional. This is a token count, not a count of unique hosts. |
| `numeric.numeric_attributes` | `tuple[NumericAttribute, ...]` | Yes | Zero or more contextual numeric values defined below. Empty tuple means no supported pattern matched. |

Each `NumericAttribute` contains `name: str`, `value: int`,
`raw_value: str`, `unit: str | None`, and `context: str`. `raw_value` retains
the digits as seen; `value` is a convenience integer representation. Only
these explicit forms are extracted:

| Name | Supported message structure | Unit |
|---|---|---|
| `size_value` | `size <digits>` | `None`; no size unit is inferred. |
| `block_file_offset_old` | First value in the exact `Changing block file offset ... from <digits> to ...` structure | `None` |
| `block_file_offset_new` | Second value in that structure | `None` |
| `meta_file_offset` | `meta file offset to <digits>` in that structure | `None` |
| `timeout_remaining` | `<digits> millis timeout left` | `millis` |

The third HDFS field, identifiers, ports, responder values, and arbitrary
numbers are not extracted as measurements. No blanket numeric rule is used.

### Optional IP Attributes

`optional.ip_endpoints` is always present as `tuple[EndpointFeature, ...]`;
it is empty when no matching IPv4 token occurs. Each `EndpointFeature`
contains:

| Field | Type | Meaning |
|---|---|---|
| `address` | `str` | Matched IPv4 address, preserved as text. |
| `port` | `str | None` | Attached port text only if it is in range 0-65535; not converted to a number. |
| `context_label` | `str | None` | Immediately preceding recognized label, when present (`src`, `dest`, `local`, `remote`, `from`, `to`, `on`, or `datanode(s)`). |
| `leading_slash` | `bool` | Whether the token was prefixed by `/`. |
| `raw_token` | `str` | Matched address token, including a recognized attached port or preserved invalid-port suffix. |

The underlying shared matcher recognizes valid dotted-quad IPv4 octets and
one-to-five attached port digits. It does not infer a network role, accept
other address families, or reinterpret arbitrary numeric strings.

## Sample Validation Snapshot

The streaming validation of the existing 300,000-record sample is documented
in [`feature_extraction_validation_report.md`](./feature_extraction_validation_report.md).
It confirmed parser-field agreement and source-line traceability for that
sample only; it does not establish coverage of every HDFS v1 message.

## Limitations

- Categories and operation labels are conservative pattern matches based on
  observed HDFS v1 sample messages, not a universal event taxonomy.
- Unmatched messages remain available in all message text views; downstream
  consumers must not treat a missing operation label as missing source data.
- The parser and endpoint extraction are scoped to this HDFS v1 format.
- A category or numeric pattern can be absent or differently expressed in
  unseen logs. New patterns require evidence, tests, and a schema/version
  decision.
- Features are derived values only. This phase does not write a processed
  dataset, perform vectorization, or perform clustering.
