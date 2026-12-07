"""Verified Phase 7.2 artifact loading and non-destructive explanation runs."""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
from scipy.sparse import csr_matrix, load_npz  # type: ignore[import-untyped]

from log_cluster.analytics.cluster_explainability import (
    ClusterExplanationAccumulator,
    ExplanationRecord,
    persist_cluster_explanation,
    verify_cluster_explanation_directory,
)
from log_cluster.clustering.artifacts import (
    load_clustering_artifact,
)
from log_cluster.clustering.engine import _array_sha256, _matrix_sha256
from log_cluster.clustering.experiment_runner import (
    load_selected_representations,
    verify_experiment_artifact_directory,
    verify_shared_selection_artifact_directory,
)
from log_cluster.config.paths import (
    DEFAULT_FINAL_DATASET_METADATA_PATH,
    DEFAULT_FINAL_DATASET_PATH,
    PROJECT_ROOT,
)
from log_cluster.features.vectorization import (
    DEFAULT_TFIDF_ARTIFACT_DIR,
    load_vectorizer,
    verify_artifact_directory,
)

PHASE72_RUN_ROOT = (
    PROJECT_ROOT
    / "storage"
    / "artifacts"
    / "clustering_hdfs_v1"
    / "phase72_controlled_20261202T190652Z"
)
CLUSTER_EXPLANATION_ARTIFACT_ROOT = (
    PROJECT_ROOT / "storage" / "artifacts" / "cluster_explainability_hdfs_v1"
)
_REPRESENTATION_NAMES = {
    "tfidf_reference",
    "tfidf_plus_categorical",
    "tfidf_plus_numeric",
    "tfidf_plus_combined",
}


def run_phase82_explainability(
    run_root: Path = PHASE72_RUN_ROOT,
    *,
    output_parent: Path = CLUSTER_EXPLANATION_ARTIFACT_ROOT,
    dataset_path: Path = DEFAULT_FINAL_DATASET_PATH,
    dataset_metadata_path: Path = DEFAULT_FINAL_DATASET_METADATA_PATH,
    tfidf_artifact_dir: Path = DEFAULT_TFIDF_ARTIFACT_DIR,
) -> Path:
    """Explain every completed Phase 7.2 run in a new checksummed artifact root."""
    run_root = run_root.resolve()
    output_parent = output_parent.resolve()
    dataset_path = dataset_path.resolve()
    dataset_metadata_path = dataset_metadata_path.resolve()
    tfidf_artifact_dir = tfidf_artifact_dir.resolve()
    _validate_output_location(output_parent)
    if not run_root.is_dir():
        raise FileNotFoundError(f"Phase 7.2 artifact root does not exist: {run_root}")

    started = time.perf_counter()
    phase72_manifest_path = run_root / "run_manifest.json"
    phase72_manifest = _read_json_object(phase72_manifest_path)
    if (
        phase72_manifest.get("anomaly_labels_used") is not False
        or phase72_manifest.get("source_line_numbers_used_as_features") is not False
        or phase72_manifest.get("peak_process_memory_measured") is not False
    ):
        raise ValueError("Phase 7.2 run metadata does not satisfy isolation requirements.")

    entries = phase72_manifest.get("experiment_artifacts")
    if not isinstance(entries, list) or not entries:
        raise ValueError("Phase 7.2 run manifest has no experiment entries.")
    processed_metadata = _read_json_object(dataset_metadata_path)
    expected_dataset = _dataset_identity(processed_metadata)
    tfidf_metadata = verify_artifact_directory(tfidf_artifact_dir)
    tfidf_dataset = tfidf_metadata.get("dataset")
    tfidf_matrix_metadata = tfidf_metadata.get("matrix")
    if (
        not isinstance(tfidf_dataset, dict)
        or not isinstance(tfidf_matrix_metadata, dict)
        or tfidf_dataset.get("sha256") != expected_dataset["sha256"]
        or tfidf_dataset.get("record_count") != expected_dataset["record_count"]
    ):
        raise ValueError("TF-IDF artifact does not reference the canonical processed data.")
    tfidf_matrix = load_npz(tfidf_artifact_dir / "tfidf_matrix.npz")
    if not isinstance(tfidf_matrix, csr_matrix):
        raise ValueError("Persisted explanation TF-IDF input must be CSR.")
    tfidf_terms_value = json.loads(
        (tfidf_artifact_dir / "feature_names.json").read_text(encoding="utf-8")
    )
    if not isinstance(tfidf_terms_value, list) or any(
        not isinstance(term, str) for term in tfidf_terms_value
    ):
        raise ValueError("Persisted TF-IDF feature names are invalid.")
    vectorizer = load_vectorizer(tfidf_artifact_dir / "vectorizer.joblib")
    tfidf_terms = vectorizer.get_feature_names_out().tolist()
    if tfidf_terms != tfidf_terms_value:
        raise ValueError("TF-IDF vocabulary order does not match persisted feature names.")
    tfidf_source_lines = np.load(
        tfidf_artifact_dir / "source_line_numbers.npy",
        mmap_mode="r",
        allow_pickle=False,
    )
    if (
        tfidf_matrix.shape
        != (expected_dataset["record_count"], len(tfidf_terms))
        or tfidf_source_lines.shape != (expected_dataset["record_count"],)
    ):
        raise ValueError("TF-IDF rows, source mapping, and terms do not align.")

    representations = load_selected_representations()
    if set(representations) != _REPRESENTATION_NAMES:
        raise ValueError("Loaded representations do not match the approved candidate set.")
    for representation in representations.values():
        if not np.array_equal(representation.source_line_numbers, tfidf_source_lines):
            raise ValueError("SVD and TF-IDF source-row maps do not match.")

    shared_selection_dir = run_root / "shared_subset_selection"
    selection = verify_shared_selection_artifact_directory(shared_selection_dir)
    shared_row_positions = np.load(
        shared_selection_dir / "source_row_indices.npy",
        allow_pickle=False,
    )
    shared_source_lines = np.load(
        shared_selection_dir / "source_line_numbers.npy",
        allow_pickle=False,
    )
    if (
        selection.get("sample_count") != shared_row_positions.size
        or not np.array_equal(
            shared_source_lines,
            tfidf_source_lines[shared_row_positions],
        )
    ):
        raise ValueError("Shared subset rows do not match the selected source mapping.")

    prepared = _verify_phase72_entries(run_root, entries, representations)
    shared_entries = [
        item for item in prepared if item["experiment"]["population"] == "shared_subset_2000"
    ]
    full_entries = [
        item for item in prepared if item["experiment"]["population"] == "full_reference_300000"
    ]
    completed_full = [
        item for item in full_entries if item["experiment"]["status"] == "completed"
    ]
    if len(completed_full) != 1:
        raise ValueError("Expected exactly one completed full-reference Phase 7.2 run.")
    if any(
        item["experiment"]["status"] == "completed"
        and item["experiment"]["representation"]["name"] not in _REPRESENTATION_NAMES
        for item in prepared
    ):
        raise ValueError("Phase 7.2 run contains an unapproved representation.")
    if not shared_entries:
        raise ValueError("No shared-subset runs are available for explanation.")

    full_item = completed_full[0]
    full_model = _load_model(full_item)
    full_row_positions = full_item["row_positions"]
    if not np.array_equal(
        full_row_positions,
        np.arange(expected_dataset["record_count"], dtype=np.int64),
    ):
        raise ValueError("The full-reference experiment is not in canonical row order.")
    full_accumulator = _make_accumulator(full_item, full_model, full_row_positions)

    output_parent.mkdir(parents=True, exist_ok=True)
    run_timestamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    explanation_run_id = f"phase82_explainability_{run_timestamp}"
    final_root = output_parent / explanation_run_id
    if final_root.exists():
        raise FileExistsError(f"Explanation run already exists: {final_root}")

    shared_position_set = {int(position) for position in shared_row_positions}
    shared_records: dict[int, ExplanationRecord] = {}
    dataset_digest = hashlib.sha256()
    source_digest = hashlib.sha256()
    previous_line_number = 0
    processed_count = 0

    with tempfile.TemporaryDirectory(
        prefix=f".{explanation_run_id}-", dir=output_parent
    ) as temporary_root:
        staged_root = Path(temporary_root) / explanation_run_id
        staged_root.mkdir()

        with dataset_path.open("rb") as dataset:
            for row_position, raw_record in enumerate(dataset):
                dataset_digest.update(raw_record)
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
                if value.get("schema_version") != processed_metadata.get(
                    "schema_version"
                ):
                    raise ValueError(
                        f"Canonical processed row {row_position} has an invalid schema."
                    )
                source = value.get("source")
                if not isinstance(source, dict):
                    raise ValueError(
                        f"Canonical processed row {row_position} has no source mapping."
                    )
                source_line = source.get("line_number")
                if (
                    not isinstance(source_line, int)
                    or isinstance(source_line, bool)
                    or source_line <= previous_line_number
                    or row_position >= expected_dataset["record_count"]
                    or source_line != int(tfidf_source_lines[row_position])
                ):
                    raise ValueError(
                        f"Canonical source mapping failed at row {row_position}."
                    )
                previous_line_number = source_line
                source_digest.update(f"{source_line}\n".encode("ascii"))
                record = _explanation_record(value, row_position, source_line)
                full_accumulator.add(record)
                if row_position in shared_position_set:
                    shared_records[row_position] = record
                processed_count += 1

        if (
            processed_count != expected_dataset["record_count"]
            or dataset_digest.hexdigest() != expected_dataset["sha256"]
            or source_digest.hexdigest()
            != expected_dataset["selected_line_numbers_sha256"]
            or set(shared_records) != shared_position_set
        ):
            raise ValueError("Canonical dataset checksum, row mapping, or selected rows failed.")

        output_entries: list[dict[str, Any]] = []
        full_payload = full_accumulator.finalize(
            tfidf_matrix,
            tfidf_terms,
            _explanation_metadata(
                phase72_manifest,
                full_item,
                tfidf_metadata,
                expected_dataset,
                tfidf_artifact_dir,
            ),
        )
        output_entries.append(
            _persist_one_explanation(staged_root, full_item, full_payload)
        )
        del full_accumulator, full_model

        for item in shared_entries:
            experiment = item["experiment"]
            if experiment["status"] != "completed":
                output_entries.append(_skipped_output_entry(item))
                continue
            if not np.array_equal(item["row_positions"], shared_row_positions):
                raise ValueError("Shared experiment does not use the verified shared rows.")
            if not np.array_equal(item["source_lines"], shared_source_lines):
                raise ValueError("Shared experiment source-line mapping changed.")
            model = _load_model(item)
            accumulator = _make_accumulator(item, model, item["row_positions"])
            for local_position, row_position_value in enumerate(item["row_positions"]):
                row_position = int(row_position_value)
                record = shared_records[row_position]
                if record.source_line_number != int(item["source_lines"][local_position]):
                    raise ValueError("Shared explanation record lost source-row alignment.")
                accumulator.add(record)
            payload = accumulator.finalize(
                tfidf_matrix,
                tfidf_terms,
                _explanation_metadata(
                    phase72_manifest,
                    item,
                    tfidf_metadata,
                    expected_dataset,
                    tfidf_artifact_dir,
                ),
            )
            output_entries.append(_persist_one_explanation(staged_root, item, payload))
            del accumulator, model

        for item in full_entries:
            if item["experiment"]["status"] != "completed":
                output_entries.append(_skipped_output_entry(item))

        run_manifest = {
            "artifact_format_version": 1,
            "run_id": explanation_run_id,
            "created_at_utc": datetime.now(UTC).isoformat(),
            "source_phase72_run_id": phase72_manifest["run_id"],
            "source_phase72_run_manifest_sha256": _sha256_file(phase72_manifest_path),
            "source_phase72_run_root": str(run_root),
            "processed_dataset_sha256": expected_dataset["sha256"],
            "tfidf_artifact_manifest_sha256": _sha256_file(
                tfidf_artifact_dir / "artifact_manifest.json"
            ),
            "shared_subset_count": int(shared_row_positions.size),
            "completed_explanation_count": sum(
                item["status"] == "completed" for item in output_entries
            ),
            "skipped_resource_count": sum(
                item["status"] == "skipped_resource" for item in output_entries
            ),
            "failed_explanation_count": sum(
                item["status"] == "failed" for item in output_entries
            ),
            "anomaly_labels_used": False,
            "source_line_numbers_used_as_features": False,
            "peak_process_memory_measured": False,
            "duration_seconds": time.perf_counter() - started,
            "experiments": output_entries,
        }
        _write_json(staged_root / "run_manifest.json", run_manifest)
        _write_json(
            staged_root / "artifact_manifest.json",
            {
                "artifact_format_version": 1,
                "files": {
                    "run_manifest.json": _sha256_file(
                        staged_root / "run_manifest.json"
                    )
                },
            },
        )
        verify_explanation_run_directory(staged_root)
        os.replace(staged_root, final_root)

    verify_explanation_run_directory(final_root)
    return final_root


def verify_explanation_run_directory(run_dir: Path) -> dict[str, Any]:
    """Verify root manifest and every persisted per-experiment explanation."""
    run_dir = run_dir.resolve()
    manifest = _read_json_object(run_dir / "artifact_manifest.json")
    files = manifest.get("files")
    if (
        manifest.get("artifact_format_version") != 1
        or not isinstance(files, dict)
        or set(files) != {"run_manifest.json"}
        or _sha256_file(run_dir / "run_manifest.json") != files["run_manifest.json"]
    ):
        raise ValueError("Explanation-run manifest is missing or invalid.")
    run_manifest = _read_json_object(run_dir / "run_manifest.json")
    experiments = run_manifest.get("experiments")
    if (
        not isinstance(experiments, list)
        or run_manifest.get("anomaly_labels_used") is not False
        or run_manifest.get("source_line_numbers_used_as_features") is not False
    ):
        raise ValueError("Explanation-run metadata is invalid.")
    completed = 0
    skipped = 0
    for item in experiments:
        if not isinstance(item, dict):
            raise ValueError("Explanation-run entry is malformed.")
        status = item.get("status")
        if status == "completed":
            relative = Path(str(item.get("relative_path", "")))
            if relative.is_absolute() or ".." in relative.parts:
                raise ValueError("Explanation-run entry has an invalid artifact path.")
            explanation_dir = run_dir / relative
            metadata = verify_cluster_explanation_directory(explanation_dir)
            if (
                _sha256_file(explanation_dir / "artifact_manifest.json")
                != item.get("artifact_manifest_sha256")
                or metadata.get("input_experiment_sha256")
                != item.get("input_experiment_sha256")
            ):
                raise ValueError("Explanation-run entry provenance is inconsistent.")
            completed += 1
        elif status == "skipped_resource":
            if item.get("relative_path") is not None:
                raise ValueError("Skipped experiment unexpectedly references output.")
            skipped += 1
        else:
            raise ValueError("Explanation-run entry has an unsupported status.")
    if (
        completed != run_manifest.get("completed_explanation_count")
        or skipped != run_manifest.get("skipped_resource_count")
        or run_manifest.get("failed_explanation_count") != 0
    ):
        raise ValueError("Explanation-run counts do not match its entries.")
    return run_manifest


def _verify_phase72_entries(
    run_root: Path,
    entries: list[Any],
    representations: dict[str, Any],
) -> list[dict[str, Any]]:
    prepared: list[dict[str, Any]] = []
    seen_paths: set[str] = set()
    for entry in entries:
        if not isinstance(entry, dict):
            raise ValueError("Phase 7.2 experiment entry is malformed.")
        relative_value = entry.get("relative_path")
        if not isinstance(relative_value, str):
            raise ValueError("Phase 7.2 experiment path is missing.")
        relative_path = Path(relative_value)
        if (
            relative_path.is_absolute()
            or ".." in relative_path.parts
            or relative_value in seen_paths
        ):
            raise ValueError("Phase 7.2 experiment path is unsafe or duplicated.")
        seen_paths.add(relative_value)
        experiment_dir = run_root / relative_path
        experiment = verify_experiment_artifact_directory(experiment_dir)
        artifact_manifest_hash = _sha256_file(
            experiment_dir / "artifact_manifest.json"
        )
        if (
            experiment.get("status") != entry.get("status")
            or experiment.get("algorithm") != entry.get("algorithm")
            or artifact_manifest_hash != entry.get("artifact_manifest_sha256")
            or experiment.get("anomaly_labels_used") is not False
            or experiment.get("source_line_numbers_used_as_model_features") is not False
        ):
            raise ValueError("Phase 7.2 manifest and experiment metadata do not agree.")
        item: dict[str, Any] = {
            "experiment_dir": experiment_dir,
            "experiment": experiment,
            "entry": entry,
        }
        if experiment["status"] == "completed":
            representation_name = experiment["representation"]["name"]
            experiment_id = experiment.get("experiment_id")
            population = experiment.get("population")
            if (
                not isinstance(experiment_id, str)
                or not experiment_id
                or Path(experiment_id).name != experiment_id
                or "/" in experiment_id
                or "\\" in experiment_id
                or population not in {"shared_subset_2000", "full_reference_300000"}
            ):
                raise ValueError("Experiment output path components are invalid.")
            representation = representations.get(representation_name)
            if representation is None:
                raise ValueError("Experiment references an unverified representation.")
            row_positions = np.load(
                experiment_dir / "fit_source_row_indices.npy",
                mmap_mode="r",
                allow_pickle=False,
            )
            source_lines = np.load(
                experiment_dir / "clustering" / "source_line_numbers.npy",
                mmap_mode="r",
                allow_pickle=False,
            )
            if not np.array_equal(
                source_lines,
                representation.source_line_numbers[row_positions],
            ):
                raise ValueError("Experiment source-line mapping differs from SVD input.")
            matrix = (
                representation.scores
                if experiment["population"] == "full_reference_300000"
                else representation.scores[row_positions]
            )
            if _matrix_sha256(matrix) != experiment.get("input_matrix_sha256"):
                raise ValueError("Experiment input-matrix checksum failed verification.")
            item.update(
                {
                    "representation": representation,
                    "row_positions": np.asarray(row_positions, dtype=np.int64),
                    "source_lines": np.asarray(source_lines, dtype=np.int64),
                }
            )
        prepared.append(item)
    return prepared


def _load_model(item: dict[str, Any]) -> Any:
    model = load_clustering_artifact(item["experiment_dir"] / "clustering")
    if (
        model.algorithm != item["experiment"]["algorithm"]
        or model.config != item["experiment"]["configuration"]
        or not np.array_equal(model.source_line_numbers, item["source_lines"])
    ):
        raise ValueError("Loaded clustering model does not match experiment metadata.")
    return model


def _make_accumulator(
    item: dict[str, Any],
    model: Any,
    row_positions: np.ndarray,
) -> ClusterExplanationAccumulator:
    experiment = item["experiment"]
    matrix = (
        item["representation"].scores
        if experiment["population"] == "full_reference_300000"
        else item["representation"].scores[row_positions]
    )
    return ClusterExplanationAccumulator(
        matrix,
        model.labels,
        row_positions,
        model.source_line_numbers,
        algorithm=model.algorithm,
        estimator=model.estimator,
    )


def _explanation_metadata(
    phase72_manifest: dict[str, Any],
    item: dict[str, Any],
    tfidf_metadata: dict[str, Any],
    dataset_identity: dict[str, Any],
    tfidf_artifact_dir: Path,
) -> dict[str, Any]:
    experiment = item["experiment"]
    experiment_dir = item["experiment_dir"]
    representation = experiment["representation"]
    return {
        "explanation_method": (
            "Fitted centroids for K-Means variants; otherwise nearest actual "
            "record to component-wise median in the input SVD feature space."
        ),
        "input_experiment_id": experiment["experiment_id"],
        "input_experiment_sha256": _sha256_file(experiment_dir / "experiment.json"),
        "input_experiment_manifest_sha256": _sha256_file(
            experiment_dir / "artifact_manifest.json"
        ),
        "input_clustering_manifest_sha256": _sha256_file(
            experiment_dir / "clustering" / "artifact_manifest.json"
        ),
        "input_matrix_sha256": experiment["input_matrix_sha256"],
        "source_phase72_run_id": phase72_manifest["run_id"],
        "source_phase72_population": experiment["population"],
        "source_row_positions_sha256": _array_sha256(item["row_positions"]),
        "source_line_numbers_sha256": _array_sha256(item["source_lines"]),
        "source_mapping_artifact": (
            "Input clustering artifact source_line_numbers.npy; references only."
        ),
        "source_row_positions_artifact": (
            "Input experiment fit_source_row_indices.npy; references only."
        ),
        "representation": {
            "name": representation["name"],
            "component_count": representation["component_count"],
            "artifact_path": representation["artifact_path"],
            "artifact_manifest_sha256": representation["artifact_manifest_sha256"],
            "source_matrix_sha256": representation["source_artifact_matrix_sha256"],
        },
        "configuration": experiment["configuration"],
        "random_seed": experiment.get("random_seed"),
        "processed_dataset_sha256": dataset_identity["sha256"],
        "tfidf_artifact_manifest_sha256": _sha256_file(
            tfidf_artifact_dir / "artifact_manifest.json"
        ),
        "tfidf_matrix_sha256": tfidf_metadata["matrix"]["sha256"],
        "tfidf_feature_names_sha256": tfidf_metadata["feature_names_sha256"],
        "tfidf_term_method": (
            "Mean persisted TF-IDF values over each cluster's aligned source rows; "
            "post-hoc lexical description, not model attribution."
        ),
        "dataset_row_count": dataset_identity["record_count"],
        "fit_duration_seconds": experiment["fit_duration_seconds"],
        "anomaly_labels_used": False,
        "source_line_numbers_used_as_features": False,
    }


def _persist_one_explanation(
    staged_root: Path,
    item: dict[str, Any],
    payload: dict[str, Any],
) -> dict[str, Any]:
    experiment = item["experiment"]
    relative_directory = (
        Path("experiments")
        / str(experiment["population"])
        / str(experiment["representation"]["name"])
        / str(experiment["experiment_id"])
    )
    explanation_dir = staged_root / relative_directory
    metadata = persist_cluster_explanation(payload, explanation_dir)
    return {
        "experiment_id": experiment["experiment_id"],
        "algorithm": experiment["algorithm"],
        "population": experiment["population"],
        "representation": experiment["representation"]["name"],
        "status": "completed",
        "relative_path": relative_directory.as_posix(),
        "artifact_manifest_sha256": _sha256_file(
            explanation_dir / "artifact_manifest.json"
        ),
        "input_experiment_sha256": metadata["input_experiment_sha256"],
        "cluster_count": metadata["cluster_count"],
        "noise_count": metadata["noise_count"],
    }


def _skipped_output_entry(item: dict[str, Any]) -> dict[str, Any]:
    experiment = item["experiment"]
    return {
        "experiment_id": experiment["experiment_id"],
        "algorithm": experiment["algorithm"],
        "population": experiment["population"],
        "representation": experiment["representation"]["name"],
        "status": "skipped_resource",
        "relative_path": None,
        "reason": experiment.get("failure", {}).get("message"),
    }


def _explanation_record(
    value: dict[str, Any],
    row_position: int,
    source_line_number: int,
) -> ExplanationRecord:
    parsed = value.get("parsed")
    text = value.get("text")
    categorical = value.get("categorical")
    numeric = value.get("numeric")
    if (
        not isinstance(parsed, dict)
        or not isinstance(text, dict)
        or not isinstance(categorical, dict)
        or not isinstance(numeric, dict)
    ):
        raise ValueError(f"Canonical processed row {row_position} is missing features.")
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
        raise ValueError(f"Canonical processed row {row_position} has invalid profile fields.")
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


def _dataset_identity(metadata: dict[str, Any]) -> dict[str, Any]:
    output = metadata.get("output")
    input_metadata = metadata.get("input")
    if not isinstance(output, dict) or not isinstance(input_metadata, dict):
        raise ValueError("Canonical dataset metadata is missing input/output identities.")
    dataset_sha256 = output.get("sha256")
    record_count = output.get("record_count")
    selected_lines_sha256 = input_metadata.get("selected_line_numbers_sha256")
    if (
        not isinstance(dataset_sha256, str)
        or not isinstance(record_count, int)
        or isinstance(record_count, bool)
        or record_count < 1
        or not isinstance(selected_lines_sha256, str)
    ):
        raise ValueError("Canonical dataset metadata has invalid identity fields.")
    return {
        "sha256": dataset_sha256,
        "record_count": record_count,
        "selected_line_numbers_sha256": selected_lines_sha256,
    }


def _validate_output_location(output_parent: Path) -> None:
    protected_roots = (
        PROJECT_ROOT / "storage" / "artifacts" / "tfidf_hdfs_v1",
        PROJECT_ROOT / "storage" / "artifacts" / "feature_integration_hdfs_v1",
        PROJECT_ROOT / "storage" / "artifacts" / "svd_hdfs_v1",
        PROJECT_ROOT / "storage" / "artifacts" / "pca_hdfs_v1",
        PROJECT_ROOT / "storage" / "artifacts" / "clustering_hdfs_v1",
        PROJECT_ROOT / "storage" / "processed",
        PROJECT_ROOT / "Data" / "raw",
    )
    if any(
        output_parent == protected.resolve()
        or protected.resolve() in output_parent.parents
        for protected in protected_roots
    ):
        raise ValueError("Explainability output cannot be written into protected inputs.")


def _write_json(path: Path, value: Any) -> None:
    with path.open("w", encoding="utf-8", newline="\n") as output:
        json.dump(value, output, ensure_ascii=False, indent=2, allow_nan=False)
        output.write("\n")


def _read_json_object(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"Expected a JSON object in {path}.")
    return value


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()
