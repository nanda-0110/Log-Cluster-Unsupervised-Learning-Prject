"""Load verified TF-IDF and canonical-row context for post-hoc explanations."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
from log_cluster.analytics.cluster_explainability import ExplanationRecord
from log_cluster.clustering.experiment_runner import RepresentationArtifact
from log_cluster.config.paths import (
    DEFAULT_FINAL_DATASET_METADATA_PATH,
    DEFAULT_FINAL_DATASET_PATH,
)
from log_cluster.features.vectorization import (
    DEFAULT_TFIDF_ARTIFACT_DIR,
    load_vectorizer,
    verify_artifact_directory,
)
from scipy.sparse import csr_matrix, load_npz


@dataclass(frozen=True, slots=True)
class ExplanationData:
    """Verified TF-IDF terms and records aligned to a fitted sample."""

    tfidf_matrix: csr_matrix
    tfidf_terms: list[str]
    records: list[ExplanationRecord]


class CanonicalExplanationSource:
    """Read only the approved processed dataset and TF-IDF explanation artifacts."""

    def __init__(
        self,
        *,
        dataset_path: Path = DEFAULT_FINAL_DATASET_PATH,
        dataset_metadata_path: Path = DEFAULT_FINAL_DATASET_METADATA_PATH,
        tfidf_artifact_dir: Path = DEFAULT_TFIDF_ARTIFACT_DIR,
    ) -> None:
        self._dataset_path = dataset_path
        self._dataset_metadata_path = dataset_metadata_path
        self._tfidf_artifact_dir = tfidf_artifact_dir

    def load(
        self,
        representation: RepresentationArtifact,
        row_positions: np.ndarray,
        source_line_numbers: np.ndarray,
    ) -> ExplanationData:
        tfidf_metadata = verify_artifact_directory(self._tfidf_artifact_dir)
        canonical_metadata = self._read_json_object(self._dataset_metadata_path)
        dataset_output = canonical_metadata.get("output")
        tfidf_dataset = tfidf_metadata.get("dataset")
        if (
            not isinstance(dataset_output, dict)
            or not isinstance(tfidf_dataset, dict)
            or dataset_output.get("sha256") != tfidf_dataset.get("sha256")
            or dataset_output.get("record_count") != tfidf_dataset.get("record_count")
            or dataset_output.get("record_count") != representation.scores.shape[0]
        ):
            raise ValueError("TF-IDF and canonical dataset identities do not match.")

        matrix = load_npz(self._tfidf_artifact_dir / "tfidf_matrix.npz")
        if not isinstance(matrix, csr_matrix):
            raise TypeError("Persisted TF-IDF explanations must use CSR storage.")
        terms_value = self._read_json(self._tfidf_artifact_dir / "feature_names.json")
        if not isinstance(terms_value, list) or any(
            not isinstance(term, str) for term in terms_value
        ):
            raise ValueError("Persisted TF-IDF feature names are invalid.")
        terms = load_vectorizer(
            self._tfidf_artifact_dir / "vectorizer.joblib"
        ).get_feature_names_out().tolist()
        if (
            terms != terms_value
            or matrix.shape != (representation.scores.shape[0], len(terms))
        ):
            raise ValueError("TF-IDF rows or terms do not match the approved dataset.")

        tfidf_source_lines = np.load(
            self._tfidf_artifact_dir / "source_line_numbers.npy",
            mmap_mode="r",
            allow_pickle=False,
        )
        if (
            not np.array_equal(tfidf_source_lines, representation.source_line_numbers)
            or row_positions.ndim != 1
            or source_line_numbers.shape != row_positions.shape
            or row_positions.size < 1
            or np.any(np.diff(row_positions) <= 0)
            or row_positions[0] < 0
            or row_positions[-1] >= matrix.shape[0]
            or not np.array_equal(
                source_line_numbers,
                tfidf_source_lines[row_positions],
            )
        ):
            raise ValueError("Explanation rows do not match the persisted source mapping.")

        records = self._read_selected_records(
            row_positions,
            source_line_numbers,
            str(dataset_output["sha256"]),
            int(dataset_output["record_count"]),
        )
        return ExplanationData(matrix, terms, records)

    def _read_selected_records(
        self,
        row_positions: np.ndarray,
        source_line_numbers: np.ndarray,
        expected_sha256: str,
        expected_count: int,
    ) -> list[ExplanationRecord]:
        digest = hashlib.sha256()
        records: list[ExplanationRecord] = []
        selected = 0
        row_count = 0
        with self._dataset_path.open("rb") as dataset:
            for row_position, raw_record in enumerate(dataset):
                digest.update(raw_record)
                if (
                    selected < row_positions.size
                    and row_position == int(row_positions[selected])
                ):
                    try:
                        value = json.loads(raw_record)
                    except (UnicodeDecodeError, json.JSONDecodeError) as error:
                        raise ValueError(
                            f"Canonical processed row {row_position} is invalid JSON."
                        ) from error
                    if not isinstance(value, dict):
                        raise ValueError(
                            f"Canonical processed row {row_position} is not an object."
                        )
                    records.append(
                        self._record(
                            value,
                            row_position,
                            int(source_line_numbers[selected]),
                        )
                    )
                    selected += 1
                row_count += 1
        if (
            row_count != expected_count
            or digest.hexdigest() != expected_sha256
            or selected != row_positions.size
        ):
            raise ValueError("Canonical processed dataset failed checksum or row checks.")
        return records

    @staticmethod
    def _record(
        value: dict[str, Any],
        row_position: int,
        source_line_number: int,
    ) -> ExplanationRecord:
        source = value.get("source")
        parsed = value.get("parsed")
        text = value.get("text")
        categorical = value.get("categorical")
        numeric = value.get("numeric")
        source_line_value = source.get("line_number") if isinstance(source, dict) else None
        if not isinstance(source, dict) or (
            not isinstance(source_line_value, int)
            or isinstance(source_line_value, bool)
            or source_line_value != source_line_number
        ):
            raise ValueError(
                f"Canonical processed row {row_position} has invalid source mapping."
            )
        if (
            not isinstance(parsed, dict)
            or not isinstance(text, dict)
            or not isinstance(categorical, dict)
            or not isinstance(numeric, dict)
        ):
            raise TypeError(f"Canonical processed row {row_position} lacks features.")
        severity = parsed.get("severity")
        logger = parsed.get("logger")
        event_category = categorical.get("event_category")
        operation = categorical.get("operation_name")
        normalized_message = text.get("normalized_message")
        original_message = text.get("original_message")
        message_length = numeric.get("message_character_length")
        if (
            not isinstance(severity, str)
            or not isinstance(logger, str)
            or not isinstance(event_category, str)
            or (operation is not None and not isinstance(operation, str))
            or not isinstance(normalized_message, str)
            or not isinstance(original_message, str)
            or not isinstance(message_length, int)
            or isinstance(message_length, bool)
            or message_length < 0
        ):
            raise ValueError(f"Canonical processed row {row_position} has invalid fields.")
        return ExplanationRecord(
            source_row_position=row_position,
            source_line_number=source_line_number,
            severity=severity,
            logger=logger,
            event_category=event_category,
            operation_name=operation,
            normalized_message=normalized_message,
            original_message=original_message,
            message_length=message_length,
        )

    @staticmethod
    def _read_json_object(path: Path) -> dict[str, Any]:
        value = CanonicalExplanationSource._read_json(path)
        if not isinstance(value, dict):
            raise TypeError(f"JSON artifact is not an object: {path.name}")
        return value

    @staticmethod
    def _read_json(path: Path) -> Any:
        with path.open(encoding="utf-8") as source:
            return json.load(source)
