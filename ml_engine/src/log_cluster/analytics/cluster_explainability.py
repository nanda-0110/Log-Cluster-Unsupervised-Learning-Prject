"""Deterministic, privacy-aware cluster profiles and representative records."""

from __future__ import annotations

import hashlib
import ipaddress
import json
import os
import re
import shutil
import tempfile
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
from scipy.sparse import csr_matrix  # type: ignore[import-untyped]
from sklearn.feature_extraction.text import ENGLISH_STOP_WORDS  # type: ignore[import-untyped]

from log_cluster.features.tokenization import tokenize_normalized_message
from log_cluster.preprocessing.normalization import normalize_message

EXPLANATION_FORMAT_VERSION = 1
REPRESENTATIVE_COUNT = 3
PROFILE_TOP_COUNT = 5
TEXT_TOP_COUNT = 20
_BLOCK_ID = re.compile(r"\bblk_-?\d+\b", re.IGNORECASE)
_IPV6_CANDIDATE = re.compile(
    r"(?<![A-Za-z0-9_:])"
    r"(?:[0-9A-Fa-f]{0,4}:){2,}[0-9A-Fa-f:.]{0,32}"
    r"(?:%[A-Za-z0-9_.-]+)?"
    r"(?![A-Za-z0-9_:])"
)


@dataclass(frozen=True, slots=True)
class ExplanationRecord:
    """Safe-to-process record fields aligned to a clustering input row."""

    source_row_position: int
    source_line_number: int
    severity: str
    logger: str
    event_category: str
    operation_name: str | None
    normalized_message: str
    original_message: str
    message_length: int


@dataclass(slots=True)
class _GroupStats:
    record_count: int = 0
    severities: Counter[str] = field(default_factory=Counter)
    loggers: Counter[str] = field(default_factory=Counter)
    event_categories: Counter[str] = field(default_factory=Counter)
    operations: Counter[str] = field(default_factory=Counter)
    token_occurrences: Counter[str] = field(default_factory=Counter)
    token_documents: Counter[str] = field(default_factory=Counter)
    message_lengths: list[int] = field(default_factory=list)
    representatives: list[tuple[float, int, dict[str, Any]]] = field(
        default_factory=list
    )


class ClusterExplanationAccumulator:
    """Accumulate profiles while preserving input row/source-line alignment."""

    def __init__(
        self,
        matrix: np.ndarray,
        labels: np.ndarray,
        row_positions: np.ndarray,
        source_line_numbers: np.ndarray,
        *,
        algorithm: str,
        estimator: object,
        representative_count: int = REPRESENTATIVE_COUNT,
        profile_top_count: int = PROFILE_TOP_COUNT,
        text_top_count: int = TEXT_TOP_COUNT,
    ) -> None:
        _validate_explanation_inputs(
            matrix,
            labels,
            row_positions,
            source_line_numbers,
            algorithm,
            representative_count,
            profile_top_count,
            text_top_count,
        )
        self._matrix = matrix
        self._labels = labels
        self._row_positions = row_positions
        self._source_lines = source_line_numbers
        self._algorithm = algorithm
        self._representative_count = representative_count
        self._profile_top_count = profile_top_count
        self._text_top_count = text_top_count
        self._next_local_position = 0
        self._assigned_count = int(np.count_nonzero(labels != -1))
        self._groups = {
            int(label): _GroupStats()
            for label in np.unique(labels)
            if label != -1
        }
        if np.any(labels == -1):
            self._groups[-1] = _GroupStats()
        self._reference_vectors = self._build_reference_vectors(estimator)

    def _build_reference_vectors(self, estimator: object) -> dict[int, np.ndarray]:
        labels_by_group = {
            label: np.flatnonzero(self._labels == label)
            for label in self._groups
        }
        if self._algorithm in {"kmeans", "minibatch_kmeans"}:
            centers = getattr(estimator, "cluster_centers_", None)
            if not isinstance(centers, np.ndarray) or centers.shape != (
                len(self._groups),
                self._matrix.shape[1],
            ):
                raise ValueError("Centroid-based explanation requires fitted cluster centers.")
            if -1 in labels_by_group or set(labels_by_group) != set(range(centers.shape[0])):
                raise ValueError("Centroid labels must match contiguous fitted cluster IDs.")
            return {
                label: np.asarray(centers[label], dtype=np.float64)
                for label in labels_by_group
            }

        references: dict[int, np.ndarray] = {}
        for label, positions in labels_by_group.items():
            if positions.size > 5_000:
                raise ValueError(
                    "Non-centroid representative selection is limited to 5,000 rows."
                )
            values = np.asarray(self._matrix[positions], dtype=np.float64)
            references[label] = np.median(values, axis=0)
        return references

    def add(self, record: ExplanationRecord) -> None:
        """Add one record in exact fit-row order; identifier fields are masked."""
        local_position = self._next_local_position
        if local_position >= self._labels.size:
            raise ValueError("More explanation records were supplied than fit rows.")
        expected_position = int(self._row_positions[local_position])
        expected_line = int(self._source_lines[local_position])
        if (
            record.source_row_position != expected_position
            or record.source_line_number != expected_line
        ):
            raise ValueError("Explanation record does not match the persisted row mapping.")
        _validate_record(record)
        label = int(self._labels[local_position])
        if label not in self._groups:
            raise ValueError("Explanation record has an invalid cluster label.")

        feature_row = np.asarray(self._matrix[local_position], dtype=np.float64)
        if not np.isfinite(feature_row).all():
            raise ValueError("Explanation input contains non-finite feature values.")
        distance = float(np.linalg.norm(feature_row - self._reference_vectors[label]))
        normalized = mask_sensitive_text(record.normalized_message)
        original = mask_sensitive_text(record.original_message)
        representative = {
            "source_row_position": expected_position,
            "source_line_number": expected_line,
            "distance_to_reference": distance,
            "normalized_message": normalized,
            "masked_original_message": original,
        }
        group = self._groups[label]
        group.record_count += 1
        group.severities[mask_sensitive_text(record.severity)] += 1
        group.loggers[mask_sensitive_text(record.logger)] += 1
        group.event_categories[mask_sensitive_text(record.event_category)] += 1
        if record.operation_name is not None:
            group.operations[mask_sensitive_text(record.operation_name)] += 1
        group.message_lengths.append(record.message_length)

        document_tokens: set[str] = set()
        for token in tokenize_normalized_message(normalized):
            safe_token = _meaningful_token(token)
            if safe_token is not None:
                group.token_occurrences[safe_token] += 1
                document_tokens.add(safe_token)
        group.token_documents.update(document_tokens)

        group.representatives.append((distance, expected_line, representative))
        group.representatives.sort(key=lambda item: (item[0], item[1]))
        del group.representatives[self._representative_count :]
        self._next_local_position += 1

    def finalize(
        self,
        tfidf_matrix: csr_matrix,
        tfidf_terms: list[str],
        metadata: dict[str, Any],
    ) -> dict[str, Any]:
        """Return separate profile, text, representative, and noise payloads."""
        if self._next_local_position != self._labels.size:
            raise ValueError("Explanation record count does not match fit rows.")
        if not isinstance(tfidf_matrix, csr_matrix):
            raise TypeError("TF-IDF explanations require a CSR matrix.")
        if (
            tfidf_matrix.shape[0] <= int(np.max(self._row_positions))
            or tfidf_matrix.shape[1] != len(tfidf_terms)
            or any(not isinstance(term, str) for term in tfidf_terms)
            or not np.isfinite(tfidf_matrix.data).all()
        ):
            raise ValueError("TF-IDF rows or terms do not align with explanation inputs.")
        if not isinstance(metadata, dict):
            raise TypeError("Explanation metadata must be a mapping.")

        cluster_profiles: list[dict[str, Any]] = []
        text_explanations: list[dict[str, Any]] = []
        representative_records: list[dict[str, Any]] = []
        noise_summary: dict[str, Any] | None = None

        for label in sorted(self._groups):
            group = self._groups[label]
            row_positions = self._row_positions[self._labels == label]
            terms = _important_tfidf_terms(
                tfidf_matrix,
                row_positions,
                tfidf_terms,
                self._text_top_count,
            )
            tokens = _frequent_tokens(group, self._text_top_count)
            representative_rows = [
                candidate[2] for candidate in group.representatives
            ]
            if label == -1:
                noise_summary = {
                    "noise_label": -1,
                    "noise_count": group.record_count,
                    "noise_percentage": (
                        group.record_count / self._labels.size * 100.0
                    ),
                    "dominant_severity_levels": _ranked_counts(
                        group.severities,
                        group.record_count,
                        self._profile_top_count,
                    ),
                    "dominant_loggers": _ranked_counts(
                        group.loggers,
                        group.record_count,
                        self._profile_top_count,
                    ),
                    "dominant_event_categories": _ranked_counts(
                        group.event_categories,
                        group.record_count,
                        self._profile_top_count,
                    ),
                    "dominant_recognized_operations": _ranked_counts(
                        group.operations,
                        group.record_count,
                        self._profile_top_count,
                    ),
                    "message_length_distribution": _message_length_distribution(
                        group.message_lengths
                    ),
                    "frequent_meaningful_tokens": tokens,
                    "important_tfidf_terms": terms,
                    "representative_records": representative_rows,
                    "interpretation_note": (
                        "Noise is summarized separately and is not an ordinary cluster."
                    ),
                }
                continue

            percentage = (
                group.record_count / self._assigned_count * 100.0
                if self._assigned_count
                else 0.0
            )
            cluster_profiles.append(
                {
                    "cluster_id": label,
                    "record_count": group.record_count,
                    "percentage_of_assigned_records": percentage,
                    "percentage_of_all_fit_records": (
                        group.record_count / self._labels.size * 100.0
                    ),
                    "dominant_severity_levels": _ranked_counts(
                        group.severities,
                        group.record_count,
                        self._profile_top_count,
                    ),
                    "dominant_loggers": _ranked_counts(
                        group.loggers,
                        group.record_count,
                        self._profile_top_count,
                    ),
                    "dominant_event_categories": _ranked_counts(
                        group.event_categories,
                        group.record_count,
                        self._profile_top_count,
                    ),
                    "dominant_recognized_operations": _ranked_counts(
                        group.operations,
                        group.record_count,
                        self._profile_top_count,
                    ),
                    "message_length_distribution": _message_length_distribution(
                        group.message_lengths
                    ),
                }
            )
            text_explanations.append(
                {
                    "cluster_id": label,
                    "representative_normalized_messages": [
                        row["normalized_message"] for row in representative_rows
                    ],
                    "frequent_meaningful_tokens": tokens,
                    "important_tfidf_terms": terms,
                    "tfidf_interpretation": (
                        "Post-hoc mean TF-IDF term weights on the same source rows; "
                        "not attribution of a PCA component or cluster decision."
                    ),
                }
            )
            representative_records.append(
                {
                    "cluster_id": label,
                    "selection_method": self._representative_method(),
                    "records": representative_rows,
                }
            )

        if noise_summary is None:
            noise_summary = {
                "noise_label": -1,
                "noise_count": 0,
                "noise_percentage": 0.0,
                "present": False,
                "interpretation_note": (
                    "No noise rows were assigned by this algorithm."
                ),
            }
        else:
            noise_summary["present"] = True

        output_metadata = {
            **metadata,
            "artifact_format_version": EXPLANATION_FORMAT_VERSION,
            "algorithm": self._algorithm,
            "number_of_fit_records": int(self._labels.size),
            "number_of_non_noise_records": self._assigned_count,
            "cluster_count": len(cluster_profiles),
            "noise_count": int(np.count_nonzero(self._labels == -1)),
            "noise_percentage": (
                float(np.count_nonzero(self._labels == -1) / self._labels.size * 100.0)
            ),
            "representative_count_limit": self._representative_count,
            "profile_top_count": self._profile_top_count,
            "text_top_count": self._text_top_count,
            "representative_selection_method": self._representative_method(),
            "anomaly_labels_used": False,
            "source_line_numbers_used_as_features": False,
            "identifier_policy": (
                "Block IDs, IPv4/IPv6 addresses, recognized job IDs, and attached "
                "IPv4 ports are masked in all text-valued explanations."
            ),
        }
        payload = {
            "cluster_profiles": cluster_profiles,
            "cluster_text_explanations": text_explanations,
            "representative_records": representative_records,
            "noise_summary": noise_summary,
            "explanation_metadata": output_metadata,
        }
        _assert_no_unmasked_identifiers(payload)
        return payload

    def _representative_method(self) -> str:
        if self._algorithm == "kmeans":
            return "nearest_to_fitted_kmeans_centroid"
        if self._algorithm == "minibatch_kmeans":
            return "nearest_to_fitted_minibatch_kmeans_centroid"
        return (
            "nearest_actual_record_to_componentwise_feature_median; "
            "no estimator centroid is assumed"
        )


def persist_cluster_explanation(
    payload: dict[str, Any],
    artifact_dir: Path,
) -> dict[str, Any]:
    """Atomically persist one explanation without replacing any artifact."""
    _validate_payload(payload)
    artifact_dir = artifact_dir.resolve()
    if artifact_dir.exists():
        raise FileExistsError(f"Explanation artifact already exists: {artifact_dir}")
    artifact_dir.parent.mkdir(parents=True, exist_ok=True)
    stage_dir = Path(
        tempfile.mkdtemp(prefix=f".{artifact_dir.name}-", dir=artifact_dir.parent)
    )
    try:
        filenames = (
            "cluster_profiles.json",
            "cluster_text_explanations.json",
            "representative_records.json",
            "noise_summary.json",
            "explanation_metadata.json",
        )
        keys = (
            "cluster_profiles",
            "cluster_text_explanations",
            "representative_records",
            "noise_summary",
            "explanation_metadata",
        )
        for filename, key in zip(filenames, keys, strict=True):
            _write_json(stage_dir / filename, payload[key])
        manifest = {
            "artifact_format_version": EXPLANATION_FORMAT_VERSION,
            "files": {
                filename: _sha256_file(stage_dir / filename)
                for filename in filenames
            },
        }
        _write_json(stage_dir / "artifact_manifest.json", manifest)
        os.replace(stage_dir, artifact_dir)
    finally:
        if stage_dir.exists():
            shutil.rmtree(stage_dir)
    return verify_cluster_explanation_directory(artifact_dir)


def verify_cluster_explanation_directory(artifact_dir: Path) -> dict[str, Any]:
    """Verify explanation checksums, profile consistency, and identifier masking."""
    artifact_dir = artifact_dir.resolve()
    manifest = _read_json_object(artifact_dir / "artifact_manifest.json")
    expected_files = {
        "cluster_profiles.json",
        "cluster_text_explanations.json",
        "representative_records.json",
        "noise_summary.json",
        "explanation_metadata.json",
    }
    files = manifest.get("files")
    if (
        manifest.get("artifact_format_version") != EXPLANATION_FORMAT_VERSION
        or not isinstance(files, dict)
        or set(files) != expected_files
    ):
        raise ValueError("Explanation manifest has missing or unexpected entries.")
    for filename, expected_hash in files.items():
        if not isinstance(expected_hash, str) or _sha256_file(
            artifact_dir / filename
        ) != expected_hash:
            raise ValueError(f"Explanation artifact checksum mismatch: {filename}.")

    profiles = _read_json_array(artifact_dir / "cluster_profiles.json")
    texts = _read_json_array(artifact_dir / "cluster_text_explanations.json")
    representatives = _read_json_array(artifact_dir / "representative_records.json")
    noise = _read_json_object(artifact_dir / "noise_summary.json")
    metadata = _read_json_object(artifact_dir / "explanation_metadata.json")
    if (
        metadata.get("anomaly_labels_used") is not False
        or metadata.get("source_line_numbers_used_as_features") is not False
        or not isinstance(metadata.get("input_experiment_sha256"), str)
        or not isinstance(metadata.get("number_of_fit_records"), int)
        or isinstance(metadata.get("number_of_fit_records"), bool)
        or metadata["number_of_fit_records"] < 1
    ):
        raise ValueError("Explanation metadata has invalid provenance or isolation flags.")
    profile_ids = [profile.get("cluster_id") for profile in profiles]
    if (
        any(not isinstance(label, int) or label < 0 for label in profile_ids)
        or profile_ids != sorted(set(profile_ids))
        or len(texts) != len(profiles)
        or len(representatives) != len(profiles)
        or any(row.get("cluster_id") == -1 for row in profiles)
        or sum(int(profile.get("record_count", 0)) for profile in profiles)
        + int(noise.get("noise_count", -1))
        != metadata["number_of_fit_records"]
        or len(profile_ids) != metadata.get("cluster_count")
    ):
        raise ValueError("Explanation cluster profiles or noise summary are inconsistent.")
    _assert_no_unmasked_identifiers(
        {
            "cluster_profiles": profiles,
            "cluster_text_explanations": texts,
            "representative_records": representatives,
            "noise_summary": noise,
            "explanation_metadata": metadata,
        }
    )
    return metadata


def _validate_explanation_inputs(
    matrix: np.ndarray,
    labels: np.ndarray,
    row_positions: np.ndarray,
    source_line_numbers: np.ndarray,
    algorithm: str,
    representative_count: int,
    profile_top_count: int,
    text_top_count: int,
) -> None:
    if (
        not isinstance(matrix, np.ndarray)
        or matrix.ndim != 2
        or matrix.shape[0] < 1
        or matrix.shape[1] < 1
    ):
        raise ValueError("Explanation matrix must be a non-empty 2-D NumPy array.")
    if (
        not isinstance(labels, np.ndarray)
        or labels.ndim != 1
        or labels.size != matrix.shape[0]
        or labels.dtype.kind not in {"i", "u"}
        or labels.size < 1
    ):
        raise ValueError("Explanation labels must be an integer vector matching rows.")
    if labels.dtype.kind == "i" and np.any(labels < -1):
        raise ValueError("Only -1 may be used for noise in explanation labels.")
    for name, values in (
        ("row_positions", row_positions),
        ("source_line_numbers", source_line_numbers),
    ):
        if (
            not isinstance(values, np.ndarray)
            or values.ndim != 1
            or values.size != matrix.shape[0]
            or values.dtype.kind not in {"i", "u"}
            or np.unique(values).size != values.size
        ):
            raise ValueError(f"{name} must be unique integer values matching matrix rows.")
    if (
        np.any(row_positions < 0)
        or np.any(source_line_numbers < 1)
        or not isinstance(algorithm, str)
        or algorithm
        not in {"kmeans", "minibatch_kmeans", "dbscan", "agglomerative", "hdbscan"}
    ):
        raise ValueError("Explanation algorithm or row/source mapping is invalid.")
    for name, value in (
        ("representative_count", representative_count),
        ("profile_top_count", profile_top_count),
        ("text_top_count", text_top_count),
    ):
        maximum = 10 if name == "representative_count" else 100
        if (
            not isinstance(value, int)
            or isinstance(value, bool)
            or not 1 <= value <= maximum
        ):
            raise ValueError(f"{name} must be between 1 and {maximum}.")
    if matrix.dtype.kind not in {"f", "i", "u"}:
        raise TypeError("Explanation matrix must contain numeric values.")


def _validate_record(record: ExplanationRecord) -> None:
    if (
        not isinstance(record, ExplanationRecord)
        or not isinstance(record.source_row_position, int)
        or isinstance(record.source_row_position, bool)
        or not isinstance(record.source_line_number, int)
        or isinstance(record.source_line_number, bool)
        or not isinstance(record.message_length, int)
        or isinstance(record.message_length, bool)
        or record.message_length < 0
        or any(
            not isinstance(value, str)
            for value in (
                record.severity,
                record.logger,
                record.event_category,
                record.normalized_message,
                record.original_message,
            )
        )
        or (
            record.operation_name is not None
            and not isinstance(record.operation_name, str)
        )
    ):
        raise ValueError("Explanation record has invalid field types or values.")


def _ranked_counts(
    counts: Counter[str],
    denominator: int,
    limit: int,
) -> list[dict[str, Any]]:
    return [
        {
            "value": value,
            "count": count,
            "percentage_of_group": count / denominator * 100.0,
        }
        for value, count in sorted(counts.items(), key=lambda item: (-item[1], item[0]))[
            :limit
        ]
    ]


def _message_length_distribution(lengths: list[int]) -> dict[str, Any]:
    if not lengths:
        return {
            "unit": "original message Unicode code points",
            "count": 0,
            "minimum": None,
            "maximum": None,
            "mean": None,
            "percentiles": {},
            "histogram": {},
        }
    values = np.asarray(lengths, dtype=np.int64)
    percentiles = np.percentile(values, [25, 50, 75, 95], method="linear")
    bins = {
        "0-64": int(np.count_nonzero(values <= 64)),
        "65-128": int(np.count_nonzero((values > 64) & (values <= 128))),
        "129-256": int(np.count_nonzero((values > 128) & (values <= 256))),
        "257-512": int(np.count_nonzero((values > 256) & (values <= 512))),
        "513-1024": int(np.count_nonzero((values > 512) & (values <= 1024))),
        "1025+": int(np.count_nonzero(values > 1024)),
    }
    return {
        "unit": "original message Unicode code points",
        "count": int(values.size),
        "minimum": int(values.min()),
        "maximum": int(values.max()),
        "mean": float(values.mean()),
        "percentiles": {
            "p25": float(percentiles[0]),
            "p50": float(percentiles[1]),
            "p75": float(percentiles[2]),
            "p95": float(percentiles[3]),
        },
        "histogram": bins,
    }


def _frequent_tokens(group: _GroupStats, limit: int) -> list[dict[str, Any]]:
    return [
        {
            "token": token,
            "occurrences": occurrences,
            "record_count": group.token_documents[token],
            "percentage_of_group_records": (
                group.token_documents[token] / group.record_count * 100.0
            ),
        }
        for token, occurrences in sorted(
            group.token_occurrences.items(),
            key=lambda item: (
                -group.token_documents[item[0]],
                -item[1],
                item[0],
            ),
        )[:limit]
    ]


def _important_tfidf_terms(
    tfidf_matrix: csr_matrix,
    row_positions: np.ndarray,
    feature_names: list[str],
    limit: int,
) -> list[dict[str, Any]]:
    if row_positions.size == 0:
        return []
    mean_weights = np.asarray(tfidf_matrix[row_positions].mean(axis=0)).ravel()
    candidates = [
        (float(weight), term)
        for weight, term in zip(mean_weights, feature_names, strict=True)
        if weight > 0.0 and _meaningful_token(term) is not None
    ]
    candidates.sort(key=lambda item: (-item[0], item[1]))
    return [
        {"term": term, "mean_tfidf_weight": weight}
        for weight, term in candidates[:limit]
    ]


def _meaningful_token(token: str) -> str | None:
    safe_token = mask_sensitive_text(token)
    if (
        safe_token != token
        or not safe_token
        or safe_token.startswith("<")
        or safe_token in ENGLISH_STOP_WORDS
        or safe_token.isnumeric()
    ):
        return None
    if any(character.isdigit() for character in safe_token) and safe_token.isalpha():
        return None
    return safe_token


def mask_sensitive_text(value: str) -> str:
    """Mask known HDFS identifiers and IP addresses without changing input data."""
    def replace_ipv6(match: re.Match[str]) -> str:
        candidate = match.group(0)
        address = candidate.split("%", maxsplit=1)[0]
        try:
            ipaddress.IPv6Address(address)
        except ipaddress.AddressValueError:
            return candidate
        return "<IP>"

    ipv6_masked = _IPV6_CANDIDATE.sub(replace_ipv6, value)
    normalized = normalize_message(ipv6_masked).normalized_message
    return _IPV6_CANDIDATE.sub(replace_ipv6, normalized)


def _assert_no_unmasked_identifiers(value: Any) -> None:
    if isinstance(value, str):
        if mask_sensitive_text(value) != value or _BLOCK_ID.search(value):
            raise ValueError("Explanation output contains an unmasked identifier.")
    elif isinstance(value, dict):
        for key, item in value.items():
            _assert_no_unmasked_identifiers(key)
            _assert_no_unmasked_identifiers(item)
    elif isinstance(value, (list, tuple)):
        for item in value:
            _assert_no_unmasked_identifiers(item)


def _validate_payload(payload: dict[str, Any]) -> None:
    expected_keys = {
        "cluster_profiles",
        "cluster_text_explanations",
        "representative_records",
        "noise_summary",
        "explanation_metadata",
    }
    if not isinstance(payload, dict) or set(payload) != expected_keys:
        raise ValueError("Explanation payload has missing or unexpected sections.")
    if not isinstance(payload["explanation_metadata"], dict):
        raise TypeError("Explanation metadata must be an object.")
    if payload["explanation_metadata"].get("anomaly_labels_used") is not False:
        raise ValueError("Explanation payload must exclude anomaly labels.")
    _assert_no_unmasked_identifiers(payload)
    json.dumps(payload, ensure_ascii=False, allow_nan=False)


def _write_json(path: Path, value: Any) -> None:
    with path.open("w", encoding="utf-8", newline="\n") as output:
        json.dump(value, output, ensure_ascii=False, indent=2, allow_nan=False)
        output.write("\n")


def _read_json_object(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"Expected a JSON object in {path}.")
    return value


def _read_json_array(path: Path) -> list[Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, list):
        raise ValueError(f"Expected a JSON array in {path}.")
    return value


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()
