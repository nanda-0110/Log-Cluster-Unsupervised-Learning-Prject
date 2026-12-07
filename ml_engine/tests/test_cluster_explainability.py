"""Tests for safe, deterministic cluster explanations and persistence."""

from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
from scipy.sparse import csr_matrix

from log_cluster.analytics.cluster_explainability import (
    ClusterExplanationAccumulator,
    ExplanationRecord,
    mask_sensitive_text,
    persist_cluster_explanation,
    verify_cluster_explanation_directory,
)


def _inputs() -> tuple[
    np.ndarray,
    np.ndarray,
    np.ndarray,
    np.ndarray,
    list[ExplanationRecord],
    csr_matrix,
    list[str],
]:
    matrix = np.array(
        [
            [0.0, 0.0],
            [0.1, 0.0],
            [5.0, 5.0],
            [5.1, 5.0],
            [100.0, 100.0],
        ],
        dtype=np.float32,
    )
    labels = np.array([0, 0, 1, 1, -1], dtype=np.int64)
    row_positions = np.array([1, 2, 4, 5, 7], dtype=np.int64)
    source_lines = np.array([101, 102, 104, 105, 107], dtype=np.int64)
    records = [
        ExplanationRecord(
            source_row_position=1,
            source_line_number=101,
            severity="INFO",
            logger="org.example.DataNode",
            event_category="block_reception",
            operation_name="receiveBlock",
            normalized_message="Received block <BLOCK_ID> from <IP>:<PORT>",
            original_message="Received block blk_123 from 10.2.3.4:50010",
            message_length=44,
        ),
        ExplanationRecord(
            source_row_position=2,
            source_line_number=102,
            severity="INFO",
            logger="org.example.DataNode",
            event_category="block_reception",
            operation_name="receiveBlock",
            normalized_message="Received block <BLOCK_ID> from <IP>:<PORT>",
            original_message="Received block blk_456 from 10.2.3.5:50010",
            message_length=44,
        ),
        ExplanationRecord(
            source_row_position=4,
            source_line_number=104,
            severity="WARN",
            logger="org.example.PacketResponder",
            event_category="packet_response",
            operation_name="PacketResponder",
            normalized_message="PacketResponder for block <BLOCK_ID>",
            original_message="PacketResponder for block blk_789",
            message_length=34,
        ),
        ExplanationRecord(
            source_row_position=5,
            source_line_number=105,
            severity="WARN",
            logger="org.example.PacketResponder",
            event_category="packet_response",
            operation_name="PacketResponder",
            normalized_message="PacketResponder for block <BLOCK_ID>",
            original_message="PacketResponder for block blk_987",
            message_length=34,
        ),
        ExplanationRecord(
            source_row_position=7,
            source_line_number=107,
            severity="INFO",
            logger="org.example.DataNode",
            event_category="other_unclassified",
            operation_name=None,
            normalized_message="Unclassified message from <IP>",
            original_message="Unclassified message from 192.168.1.10",
            message_length=37,
        ),
    ]
    tfidf = csr_matrix(
        np.array(
            [
                [0.0, 0.0, 0.0, 0.0],
                [1.0, 0.0, 1.0, 0.0],
                [0.8, 0.2, 0.0, 0.0],
                [0.0, 0.0, 0.0, 0.0],
                [0.0, 1.0, 0.0, 1.0],
                [0.0, 0.8, 0.0, 0.0],
                [0.0, 0.0, 0.0, 0.0],
                [0.4, 0.4, 0.0, 0.0],
            ],
            dtype=np.float32,
        )
    )
    terms = ["block", "received", "blk_123", "10.2.3.4"]
    return matrix, labels, row_positions, source_lines, records, tfidf, terms


def _build_payload(
    algorithm: str = "dbscan",
    estimator: object | None = None,
) -> dict[str, object]:
    matrix, labels, row_positions, source_lines, records, tfidf, terms = _inputs()
    if estimator is None:
        estimator = SimpleNamespace(
            cluster_centers_=np.array([[0.05, 0.0], [5.05, 5.0]])
        )
    accumulator = ClusterExplanationAccumulator(
        matrix,
        labels,
        row_positions,
        source_lines,
        algorithm=algorithm,
        estimator=estimator,
    )
    for record in records:
        accumulator.add(record)
    return accumulator.finalize(
        tfidf,
        terms,
        {
            "input_experiment_sha256": "a" * 64,
            "configuration": {"n_clusters": 2, "random_state": 42},
            "representation": {"name": "synthetic", "component_count": 2},
        },
    )


def test_profiles_representatives_tokens_and_tfidf_are_deterministic() -> None:
    first = _build_payload()
    second = _build_payload()

    assert first == second
    profiles = first["cluster_profiles"]
    assert isinstance(profiles, list)
    assert [profile["cluster_id"] for profile in profiles] == [0, 1]
    assert profiles[0]["record_count"] == 2
    assert profiles[0]["percentage_of_assigned_records"] == 50.0
    assert profiles[0]["dominant_severity_levels"][0]["value"] == "INFO"
    assert profiles[0]["message_length_distribution"]["count"] == 2
    text = first["cluster_text_explanations"][0]
    assert text["representative_normalized_messages"][0].startswith("Received block")
    assert text["frequent_meaningful_tokens"][0]["token"] in {"block", "received"}
    assert all(
        term["term"] not in {"blk_123", "10.2.3.4"}
        for term in text["important_tfidf_terms"]
    )
    representatives = first["representative_records"][0]["records"]
    assert representatives[0]["source_line_number"] == 101
    assert representatives[0]["source_row_position"] == 1
    assert representatives[0]["distance_to_reference"] == pytest.approx(0.05)


def test_kmeans_representative_is_nearest_fitted_centroid_record() -> None:
    matrix, labels, row_positions, source_lines, records, tfidf, terms = _inputs()
    accumulator = ClusterExplanationAccumulator(
        matrix[:4],
        labels[:4],
        row_positions[:4],
        source_lines[:4],
        algorithm="kmeans",
        estimator=SimpleNamespace(
            cluster_centers_=np.array([[0.05, 0.0], [5.05, 5.0]])
        ),
    )
    for record in records[:4]:
        accumulator.add(record)
    payload = accumulator.finalize(
        tfidf,
        terms,
        {"input_experiment_sha256": "c" * 64},
    )

    assert payload["representative_records"][0]["selection_method"] == (
        "nearest_to_fitted_kmeans_centroid"
    )
    assert payload["representative_records"][0]["records"][0][
        "source_line_number"
    ] == 101


def test_noise_is_separate_and_density_representatives_use_no_centroid() -> None:
    payload = _build_payload("dbscan", SimpleNamespace())

    assert [row["cluster_id"] for row in payload["cluster_profiles"]] == [0, 1]
    assert payload["noise_summary"]["noise_label"] == -1
    assert payload["noise_summary"]["noise_count"] == 1
    assert payload["noise_summary"]["noise_percentage"] == 20.0
    assert payload["noise_summary"]["present"] is True
    assert "componentwise_feature_median" in payload["representative_records"][0][
        "selection_method"
    ]


def test_explanation_text_masks_block_ipv4_and_ipv6_identities() -> None:
    masked = mask_sensitive_text(
        "blk_-123 from 10.20.30.40:50010 via 2001:db8::1 and "
        "::ffff:192.0.2.128"
    )

    assert "blk_-123" not in masked
    assert "10.20.30.40" not in masked
    assert "50010" not in masked
    assert "2001:db8::1" not in masked
    assert masked.count("<IP>") == 3


def test_noise_only_input_does_not_create_an_ordinary_cluster() -> None:
    matrix, _, row_positions, source_lines, records, tfidf, terms = _inputs()
    labels = np.full(5, -1, dtype=np.int64)
    accumulator = ClusterExplanationAccumulator(
        matrix,
        labels,
        row_positions,
        source_lines,
        algorithm="hdbscan",
        estimator=SimpleNamespace(),
    )
    for record in records:
        accumulator.add(record)
    payload = accumulator.finalize(tfidf, terms, {"input_experiment_sha256": "b" * 64})

    assert payload["cluster_profiles"] == []
    assert payload["cluster_text_explanations"] == []
    assert payload["representative_records"] == []
    assert payload["noise_summary"]["noise_count"] == 5


def test_rejects_empty_invalid_and_misaligned_inputs() -> None:
    with pytest.raises(ValueError, match="non-empty 2-D"):
        ClusterExplanationAccumulator(
            np.empty((0, 2)),
            np.array([], dtype=np.int64),
            np.array([], dtype=np.int64),
            np.array([], dtype=np.int64),
            algorithm="dbscan",
            estimator=SimpleNamespace(),
        )

    matrix, labels, row_positions, source_lines, records, _, _ = _inputs()
    with pytest.raises(ValueError, match="matching rows"):
        ClusterExplanationAccumulator(
            matrix,
            labels[:-1],
            row_positions,
            source_lines,
            algorithm="dbscan",
            estimator=SimpleNamespace(),
        )
    with pytest.raises(ValueError, match="Only -1"):
        ClusterExplanationAccumulator(
            matrix,
            np.array([0, 0, 1, 1, -2], dtype=np.int64),
            row_positions,
            source_lines,
            algorithm="dbscan",
            estimator=SimpleNamespace(),
        )

    accumulator = ClusterExplanationAccumulator(
        matrix,
        labels,
        row_positions,
        source_lines,
        algorithm="dbscan",
        estimator=SimpleNamespace(),
    )
    with pytest.raises(ValueError, match="row mapping"):
        accumulator.add(replace(records[0], source_row_position=100))


def test_persistence_verifies_integrity_and_rejects_tampering(tmp_path: Path) -> None:
    payload = _build_payload()
    artifact_dir = tmp_path / "explanation"

    metadata = persist_cluster_explanation(payload, artifact_dir)

    assert metadata["anomaly_labels_used"] is False
    assert verify_cluster_explanation_directory(artifact_dir) == metadata
    with (artifact_dir / "cluster_profiles.json").open("a", encoding="utf-8") as output:
        output.write(" ")
    with pytest.raises(ValueError, match="checksum mismatch"):
        verify_cluster_explanation_directory(artifact_dir)


def test_persistence_refuses_overwrite(tmp_path: Path) -> None:
    artifact_dir = tmp_path / "explanation"
    persist_cluster_explanation(_build_payload(), artifact_dir)

    with pytest.raises(FileExistsError):
        persist_cluster_explanation(_build_payload(), artifact_dir)
