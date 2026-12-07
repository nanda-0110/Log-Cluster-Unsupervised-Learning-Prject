"""Tests for deterministic HDFS v1 text tokenization."""

import hashlib
import json
from pathlib import Path
from typing import Any

import pytest

from log_cluster.features.extraction import FEATURE_SCHEMA_VERSION
from log_cluster.features.tokenization import (
    analyze_normalized_message_jsonl,
    generate_ngrams,
    tokenize_normalized_message,
)


def test_tokenizes_placeholders_and_preserves_event_terms() -> None:
    message = (
        "Receiving block <BLOCK_ID> src: <IP>:<PORT> "
        "BLOCK* NameSystem.addStoredBlock"
    )

    tokens = tokenize_normalized_message(message)

    assert tokens == (
        "receiving",
        "block",
        "<BLOCK_ID>",
        "src",
        "<IP>",
        "<PORT>",
        "block",
        "*",
        "namesystem.addstoredblock",
    )


def test_keeps_java_names_paths_and_job_artifact_distinctions() -> None:
    tokens = tokenize_normalized_message(
        "java.io.IOException DataNode$PacketResponder "
        "/mnt/hadoop/current/subdir44/job.xml "
        "/mnt/hadoop/current/subdir44/job.jar "
        "/mnt/hadoop/current/subdir44/job.split part-00005"
    )

    assert "java.io.ioexception" in tokens
    assert "datanode$packetresponder" in tokens
    assert "current" in tokens
    assert "subdir44" in tokens
    assert "job.xml" in tokens
    assert "job.jar" in tokens
    assert "job.split" in tokens
    assert "part-00005" in tokens
    assert len({"job.xml", "job.jar", "job.split"} & set(tokens)) == 3


def test_preserves_numeric_values_and_treats_punctuation_as_boundaries() -> None:
    tokens = tokenize_normalized_message(
        "Changing offset from 0 to 30867456; size 67108864, port <PORT>."
    )

    assert tokens == (
        "changing",
        "offset",
        "from",
        "0",
        "to",
        "30867456",
        "size",
        "67108864",
        "port",
        "<PORT>",
    )


def test_tokenization_handles_empty_whitespace_and_repeated_whitespace() -> None:
    assert tokenize_normalized_message("") == ()
    assert tokenize_normalized_message(" \t\r\n ") == ()
    assert tokenize_normalized_message("  Receiving   block  <BLOCK_ID> ") == (
        "receiving",
        "block",
        "<BLOCK_ID>",
    )


def test_tokenization_is_deterministic_and_does_not_change_input() -> None:
    message = "Deleting block <BLOCK_ID> file /mnt/dfs/current/subdir1/<BLOCK_ID>"

    first = tokenize_normalized_message(message)
    second = tokenize_normalized_message(message)

    assert first == second
    assert message == "Deleting block <BLOCK_ID> file /mnt/dfs/current/subdir1/<BLOCK_ID>"


def test_generates_ordered_bigrams_and_rejects_invalid_size() -> None:
    tokens = ("receiving", "block", "<BLOCK_ID>")

    assert generate_ngrams(tokens) == ("receiving block", "block <BLOCK_ID>")
    assert generate_ngrams(tokens, n=1) == tokens
    assert generate_ngrams(tokens, n=4) == ()
    with pytest.raises(ValueError, match="positive integer"):
        generate_ngrams(tokens, n=0)


def test_streaming_vocabulary_analysis_counts_exact_unigrams_and_bigrams(
    tmp_path: Path,
) -> None:
    dataset_path = tmp_path / "processed.jsonl"
    source_lines = (10, 25, 88)
    messages = (
        "BLOCK* NameSystem.addStoredBlock size 64",
        "BLOCK* NameSystem.addStoredBlock size 64",
        "<BLOCK_ID> size 32",
    )
    line_digest = hashlib.sha256()
    with dataset_path.open("w", encoding="utf-8", newline="\n") as dataset:
        for line_number, message in zip(source_lines, messages, strict=True):
            dataset.write(
                json.dumps(
                    {
                        "schema_version": FEATURE_SCHEMA_VERSION,
                        "source": {"line_number": line_number},
                        "text": {"normalized_message": message},
                    },
                    sort_keys=True,
                )
                + "\n"
            )
            line_digest.update(f"{line_number}\n".encode("ascii"))

    dataset_sha256 = hashlib.sha256(dataset_path.read_bytes()).hexdigest()
    analysis = analyze_normalized_message_jsonl(
        dataset_path,
        dataset_sha256,
        expected_record_count=3,
        expected_source_line_sha256=line_digest.hexdigest(),
        counter_unique_limit=2,
        top_count=5,
    )

    assert analysis.record_count == 3
    assert analysis.dataset_sha256 == dataset_sha256
    assert analysis.source_line_numbers_sha256 == line_digest.hexdigest()
    assert analysis.empty_message_count == 0
    assert analysis.total_unigram_occurrences == 13
    assert analysis.unique_unigram_count == 7
    assert analysis.top_unigrams[0].token == "size"
    assert analysis.top_unigrams[0].occurrences == 3
    assert analysis.rare_token_count == 2
    assert [
        (item.token, item.occurrences) for item in analysis.placeholder_occurrences
    ] == [("<BLOCK_ID>", 1)]
    assert analysis.total_bigram_occurrences == 10
    assert analysis.unique_bigram_count > 0
    assert len(analysis.example_tokenizations) == 2


def test_streaming_analysis_reports_placeholder_frequency_and_rejects_bad_hash(
    tmp_path: Path,
) -> None:
    dataset_path = tmp_path / "processed.jsonl"
    record: dict[str, Any] = {
        "schema_version": FEATURE_SCHEMA_VERSION,
        "source": {"line_number": 1},
        "text": {"normalized_message": "Receiving <BLOCK_ID> <BLOCK_ID>"},
    }
    dataset_path.write_text(json.dumps(record) + "\n", encoding="utf-8")
    dataset_sha256 = hashlib.sha256(dataset_path.read_bytes()).hexdigest()

    analysis = analyze_normalized_message_jsonl(
        dataset_path,
        dataset_sha256,
        expected_record_count=1,
    )

    assert [(item.token, item.occurrences) for item in analysis.placeholder_occurrences] == [
        ("<BLOCK_ID>", 2)
    ]
    with pytest.raises(ValueError, match="checksum"):
        analyze_normalized_message_jsonl(
            dataset_path,
            "0" * 64,
            expected_record_count=1,
        )


def test_rejects_non_string_tokenizer_input() -> None:
    with pytest.raises(TypeError, match="message string"):
        tokenize_normalized_message(None)  # type: ignore[arg-type]
