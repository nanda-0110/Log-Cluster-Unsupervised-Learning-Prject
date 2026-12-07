"""Tests for conservative HDFS v1 message normalization."""

from log_cluster.parsing.hdfs import ParsedHdfsRecord, parse_hdfs_line
from log_cluster.preprocessing.normalization import normalize_message


def _parsed_record(message: str) -> ParsedHdfsRecord:
    parsed = parse_hdfs_line(
        f"081109 203518 143 INFO dfs.Reader: {message}".encode(),
        17,
    )
    assert isinstance(parsed, ParsedHdfsRecord)
    return parsed


def test_normalizes_block_ids_endpoints_and_recognized_job_ids() -> None:
    message = (
        "Receiving block blk_-1 blk_2 src: /10.250.1.2:54106 "
        "dest: /10.250.1.2:50010 "
        "/mnt/hadoop/job_200811092030_0007/job.xml size 67108864"
    )

    result = normalize_message(message)

    assert result.original_message == message
    assert result.cleaned_message == message
    assert result.normalized_message == (
        "Receiving block <BLOCK_ID> <BLOCK_ID> src: /<IP>:<PORT> "
        "dest: /<IP>:<PORT> /mnt/hadoop/<JOB_ID>/job.xml size 67108864"
    )
    assert result.rule_counts.block_ids == 2
    assert result.rule_counts.ip_addresses == 2
    assert result.rule_counts.endpoint_ports == 2
    assert result.rule_counts.job_ids == 1


def test_paths_keep_artifact_names_and_storage_directories_distinct() -> None:
    messages = (
        "BLOCK* NameSystem.allocateBlock: "
        "/mnt/hadoop/mapred/job_200811092030_0007/job.xml. blk_123",
        "BLOCK* NameSystem.allocateBlock: "
        "/mnt/hadoop/mapred/job_200811092030_0008/job.jar. blk_456",
        "BLOCK* NameSystem.allocateBlock: "
        "/mnt/hadoop/mapred/job_200811101024_0004/job.split. blk_789",
        "Deleting block blk_123 file /mnt/hadoop/dfs/data/current/blk_123",
        "Deleting block blk_456 file /mnt/hadoop/dfs/data/current/subdir44/blk_456",
    )

    normalized = [normalize_message(message).normalized_message for message in messages]

    assert len(set(normalized[:3])) == 3
    assert normalized[0].endswith("/<JOB_ID>/job.xml. <BLOCK_ID>")
    assert normalized[1].endswith("/<JOB_ID>/job.jar. <BLOCK_ID>")
    assert normalized[2].endswith("/<JOB_ID>/job.split. <BLOCK_ID>")
    assert normalized[3] != normalized[4]
    assert "/current/" in normalized[3]
    assert "/subdir44/" in normalized[4]


def test_task_paths_and_part_numbers_are_not_mistaken_for_job_ids() -> None:
    message = (
        "BLOCK* NameSystem.allocateBlock: "
        "/user/root/rand/_temporary/_task_200811092030_0001_m_000005_0/"
        "part-00005. blk_3947106522258141922"
    )

    normalized = normalize_message(message).normalized_message

    assert (
        "/_task_200811092030_0001_m_000005_0/part-00005."
        in normalized
    )
    assert normalized.endswith("<BLOCK_ID>")


def test_only_contextual_endpoint_ports_are_normalized() -> None:
    message = (
        "retry count 3, configured port 50010, peer=10.1.2.3:50010, "
        "invalid address=999.1.2.3:6000"
    )

    result = normalize_message(message)

    assert result.normalized_message == (
        "retry count 3, configured port 50010, peer=<IP>:<PORT>, "
        "invalid address=999.1.2.3:6000"
    )
    assert result.rule_counts.ip_addresses == 1
    assert result.rule_counts.endpoint_ports == 1


def test_preserves_operation_status_exception_and_numeric_values() -> None:
    examples = (
        "BLOCK* NameSystem.addStoredBlock: Redundant addStoredBlock request "
        "received for blk_1 on 10.1.2.3:50010 size 67108864",
        "BLOCK* NameSystem.addStoredBlock: addStoredBlock request received "
        "for blk_2 on 10.1.2.3:50010 size 14944693 But it does not belong "
        "to any file.",
        "Changing block file offset of block blk_3 from 0 to 53280768 "
        "meta file offset to 416263",
        "PacketResponder 1 for block blk_4 terminating",
        "PacketResponder 2 for block blk_5 terminating",
        "writeBlock blk_6 received exception java.io.EOFException",
        "writeBlock blk_7 received exception java.io.IOException: "
        "Connection reset by peer",
    )

    normalized = [normalize_message(message).normalized_message for message in examples]

    assert "Redundant" in normalized[0]
    assert "size 67108864" in normalized[0]
    assert "does not belong to any file" in normalized[1]
    assert "size 14944693" in normalized[1]
    assert "from 0 to 53280768 meta file offset to 416263" in normalized[2]
    assert normalized[3] != normalized[4]
    assert "EOFException" in normalized[5]
    assert "Connection reset by peer" in normalized[6]
    assert len({normalized[0], normalized[1]}) == 2
    assert len({normalized[5], normalized[6]}) == 2


def test_preserves_responder_and_timeout_distinctions() -> None:
    first = (
        "PacketResponder blk_6927779584286861697 1 Exception "
        "java.io.InterruptedIOException: local=/10.251.107.50:40458 "
        "remote=/10.251.126.5:50010. 47057 millis timeout left."
    )
    second = (
        "PacketResponder blk_6927779584286861697 2 Exception "
        "java.io.InterruptedIOException: local=/10.251.70.112:45549 "
        "remote=/10.251.107.50:50010. 107554 millis timeout left."
    )

    assert normalize_message(first).normalized_message != normalize_message(
        second
    ).normalized_message


def test_cleans_only_surrounding_whitespace_and_preserves_colons() -> None:
    message = "\r\n \tWARN:  src: /10.0.0.1:50010 error: Connection reset  \r\n"

    result = normalize_message(message)

    assert result.original_message == message
    assert result.cleaned_message == (
        "WARN:  src: /10.0.0.1:50010 error: Connection reset"
    )
    assert result.normalized_message == (
        "WARN:  src: /<IP>:<PORT> error: Connection reset"
    )
    assert result.original_message == message


def test_empty_messages_and_parsed_record_input_are_supported() -> None:
    empty = normalize_message("")
    source_record = _parsed_record(
        "PacketResponder blk_6927779584286861697 1 Exception "
        "java.io.InterruptedIOException: local=/10.251.107.50:40458 "
        "remote=/10.251.126.5:50010. 47057 millis timeout left."
    )
    original_message = source_record.message

    result = normalize_message(source_record)

    assert empty.original_message == ""
    assert empty.cleaned_message == ""
    assert empty.normalized_message == ""
    assert result.original_message == original_message
    assert source_record.message == original_message
    assert " 1 Exception " in result.normalized_message
    assert "47057 millis timeout left" in result.normalized_message
    assert "local=/<IP>:<PORT>" in result.normalized_message


def test_repeated_normalization_is_deterministic_and_idempotent() -> None:
    message = (
        "Received block blk_-123 of size 3538523 from /10.251.38.197 "
        "for job_200811092030_0007/job.jar"
    )

    first = normalize_message(message)
    second = normalize_message(message)
    normalized_again = normalize_message(first.normalized_message)

    assert first == second
    assert normalized_again.normalized_message == first.normalized_message
    assert normalized_again.rule_counts.block_ids == 0
    assert normalized_again.rule_counts.ip_addresses == 0
    assert normalized_again.rule_counts.job_ids == 0
