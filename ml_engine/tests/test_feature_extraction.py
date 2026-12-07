"""Tests for structured HDFS v1 feature extraction."""

import pytest

from log_cluster.features.extraction import (
    FEATURE_SCHEMA_VERSION,
    extract_hdfs_features,
)
from log_cluster.parsing.hdfs import MalformedHdfsRecord, ParsedHdfsRecord, parse_hdfs_line


def _record(message: str, *, logger: str = "dfs.DataNode$DataXceiver") -> ParsedHdfsRecord:
    parsed = parse_hdfs_line(
        f"081109 203518 000143 INFO {logger}: {message}".encode(),
        41,
    )
    assert isinstance(parsed, ParsedHdfsRecord)
    return parsed


def test_extracts_source_fields_multiple_blocks_and_contextual_endpoints() -> None:
    message = (
        "Receiving block blk_-1 blk_2 src: /10.250.1.2:54106 "
        "dest: /10.250.2.3:50010"
    )
    record = _record(message)

    features = extract_hdfs_features(record)

    assert features.schema_version == FEATURE_SCHEMA_VERSION
    assert features.source.line_number == 41
    assert features.source.raw_line == record.raw_line
    assert features.parsed.timestamp_text == "081109 203518"
    assert features.parsed.date_token == "081109"
    assert features.parsed.time_token == "203518"
    assert features.parsed.integer_field == "000143"
    assert features.parsed.severity == "INFO"
    assert features.parsed.logger == "dfs.DataNode$DataXceiver"
    assert features.parsed.block_ids == ("blk_-1", "blk_2")
    assert features.text.original_message == message
    assert features.numeric.block_id_count == 2
    assert features.numeric.ip_endpoint_count == 2
    assert [
        (endpoint.address, endpoint.port, endpoint.context_label)
        for endpoint in features.optional.ip_endpoints
    ] == [
        ("10.250.1.2", "54106", "src"),
        ("10.250.2.3", "50010", "dest"),
    ]


def test_extracts_contextual_numeric_attributes_without_promoting_ids() -> None:
    sized = _record(
        "Received block blk_-123 of size 3538523 from /10.251.38.197"
    )
    offset = _record(
        "Changing block file offset of block blk_5 from 0 to 53280768 "
        "meta file offset to 416263"
    )
    timeout = _record(
        "PacketResponder blk_6 1 Exception java.io.InterruptedIOException: "
        "local=/10.251.107.50:40458. 47057 millis timeout left."
    )

    size_features = extract_hdfs_features(sized)
    offset_features = extract_hdfs_features(offset)
    timeout_features = extract_hdfs_features(timeout)

    size_values = [
        (item.name, item.value, item.unit)
        for item in size_features.numeric.numeric_attributes
    ]
    assert size_values == [("size_value", 3538523, None)]
    assert [item.name for item in offset_features.numeric.numeric_attributes] == [
        "block_file_offset_old",
        "block_file_offset_new",
        "meta_file_offset",
    ]
    assert [item.value for item in offset_features.numeric.numeric_attributes] == [
        0,
        53280768,
        416263,
    ]
    assert timeout_features.numeric.numeric_attributes[0].name == "timeout_remaining"
    assert timeout_features.numeric.numeric_attributes[0].value == 47057
    assert timeout_features.numeric.numeric_attributes[0].unit == "millis"
    assert timeout_features.categorical.responder_token == "1"
    assert timeout_features.parsed.block_ids == ("blk_6",)


@pytest.mark.parametrize(
    ("message", "expected_category", "expected_operation"),
    [
        (
            "BLOCK* NameSystem.allocateBlock: /mnt/job_200811092030_0007/job.xml blk_1",
            "block_allocation",
            "NameSystem.allocateBlock",
        ),
        (
            "Changing block file offset of block blk_1 from 0 to 4 "
            "meta file offset to 8",
            "block_offset_update",
            "Changing block file offset",
        ),
        ("Deleting block blk_1 file /mnt/dfs/current/blk_1", "block_deletion", "Deleting block"),
        (
            "BLOCK* NameSystem.delete: blk_1 is added to invalidSet of 10.1.2.3:50010",
            "block_deletion",
            "NameSystem.delete",
        ),
        (
            "BLOCK* NameSystem.addStoredBlock: blockMap updated: 10.1.2.3:50010 "
            "is added to blk_1 size 64",
            "block_storage_update",
            "NameSystem.addStoredBlock",
        ),
        ("Verification succeeded for blk_1", "block_verification", "Verification succeeded"),
        ("PacketResponder 1 for block blk_1 terminating", "packet_response", "PacketResponder"),
        ("Receiving empty packet for block blk_1", "packet_handling", "Receiving empty packet"),
        (
            "10.1.2.3:50010 Served block blk_1 to /10.1.2.4",
            "data_transfer",
            "Served block",
        ),
        ("writeBlock blk_1 received exception java.io.EOFException", "data_transfer", "writeBlock"),
        (
            "BLOCK* ask 10.1.2.3:50010 to replicate blk_1 to datanode(s) 10.1.2.4:50010",
            "replication",
            "replicate",
        ),
        ("unknown future operation 123", "other_unclassified", None),
    ],
)
def test_event_categories_use_explicit_hdfs_message_patterns(
    message: str,
    expected_category: str,
    expected_operation: str | None,
) -> None:
    features = extract_hdfs_features(_record(message))

    assert features.categorical.event_category == expected_category
    assert features.categorical.operation_name == expected_operation
    assert features.text.original_message == message


def test_missing_optional_features_and_empty_message_remain_unclassified() -> None:
    features = extract_hdfs_features(_record(""))

    assert features.text.original_message == ""
    assert features.text.cleaned_message == ""
    assert features.text.normalized_message == ""
    assert features.numeric.message_character_length == 0
    assert features.numeric.whitespace_token_count == 0
    assert features.numeric.block_id_count == 0
    assert features.numeric.ip_endpoint_count == 0
    assert features.numeric.numeric_attributes == ()
    assert features.optional.ip_endpoints == ()
    assert features.categorical.event_category == "other_unclassified"
    assert features.categorical.operation_name is None


def test_unrecognized_messages_keep_content_without_forced_operation() -> None:
    message = "future: operation carries 123 and /mnt/custom-path"

    features = extract_hdfs_features(_record(message))

    assert features.categorical.event_category == "other_unclassified"
    assert features.categorical.operation_name is None
    assert features.text.original_message == message
    assert features.text.normalized_message == message


def test_feature_extraction_is_deterministic_and_does_not_mutate_record() -> None:
    record = _record(
        "BLOCK* NameSystem.addStoredBlock: Redundant addStoredBlock request "
        "received for blk_1 on 10.1.2.3:50010 size 67108864"
    )
    original_message = record.message

    first = extract_hdfs_features(record)
    second = extract_hdfs_features(record)

    assert first == second
    assert record.message == original_message
    assert first.text.original_message == original_message
    assert "Redundant" in first.text.normalized_message
    assert "size 67108864" in first.text.normalized_message


def test_malformed_parser_results_are_not_featured() -> None:
    malformed = parse_hdfs_line(b"not an HDFS record", 99)

    assert isinstance(malformed, MalformedHdfsRecord)
    with pytest.raises(TypeError, match="successfully parsed"):
        extract_hdfs_features(malformed)  # type: ignore[arg-type]
