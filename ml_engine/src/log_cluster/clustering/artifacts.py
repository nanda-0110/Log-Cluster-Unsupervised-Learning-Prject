"""Checksummed persistence for fitted clustering labels and models."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import tempfile
from pathlib import Path
from typing import Any

import joblib  # type: ignore[import-untyped]
import numpy as np

from log_cluster.clustering.engine import ClusteringModel, _array_sha256
from log_cluster.config.paths import PROJECT_ROOT

_MANIFEST_FILES = (
    "cluster_model.joblib",
    "cluster_labels.npy",
    "source_line_numbers.npy",
    "metadata.json",
)
CLUSTERING_ARTIFACT_ROOT = (
    PROJECT_ROOT / "storage" / "artifacts" / "clustering_hdfs_v1"
)
_PROTECTED_ARTIFACT_ROOTS = (
    PROJECT_ROOT / "storage" / "artifacts" / "tfidf_hdfs_v1",
    PROJECT_ROOT / "storage" / "artifacts" / "feature_integration_hdfs_v1",
    PROJECT_ROOT / "storage" / "artifacts" / "svd_hdfs_v1",
    PROJECT_ROOT / "storage" / "artifacts" / "pca_hdfs_v1",
)


def persist_clustering_result(
    result: ClusteringModel,
    artifact_dir: Path,
) -> dict[str, Any]:
    """Persist a clustering result atomically without replacing an artifact."""
    artifact_dir = artifact_dir.resolve()
    if any(
        artifact_dir == protected.resolve()
        or protected.resolve() in artifact_dir.parents
        for protected in _PROTECTED_ARTIFACT_ROOTS
    ):
        raise ValueError("Clustering artifacts cannot be written into Phase 5 or Phase 6 paths.")
    if artifact_dir.exists():
        raise FileExistsError(f"Clustering artifact already exists: {artifact_dir}")
    output_parent = artifact_dir.parent
    output_parent.mkdir(parents=True, exist_ok=True)
    stage_dir = Path(
        tempfile.mkdtemp(prefix=f".{artifact_dir.name}-", dir=output_parent)
    )
    try:
        model_path = stage_dir / "cluster_model.joblib"
        labels_path = stage_dir / "cluster_labels.npy"
        source_lines_path = stage_dir / "source_line_numbers.npy"
        joblib.dump(result.estimator, model_path, compress=3)
        np.save(labels_path, result.labels, allow_pickle=False)
        np.save(source_lines_path, result.source_line_numbers, allow_pickle=False)
        metadata = {
            **result.metadata,
            "artifacts": {
                "model_file": model_path.name,
                "model_file_sha256": _sha256_file(model_path),
                "model_file_size_bytes": model_path.stat().st_size,
                "labels_file": labels_path.name,
                "labels_file_sha256": _sha256_file(labels_path),
                "labels_file_size_bytes": labels_path.stat().st_size,
                "labels_array_sha256": _array_sha256(result.labels),
                "source_line_numbers_file": source_lines_path.name,
                "source_line_numbers_file_sha256": _sha256_file(source_lines_path),
                "source_line_numbers_file_size_bytes": source_lines_path.stat().st_size,
                "source_line_numbers_array_sha256": _array_sha256(
                    result.source_line_numbers
                ),
            },
        }
        metadata_path = stage_dir / "metadata.json"
        _write_json(metadata_path, metadata)
        _write_json(
            stage_dir / "artifact_manifest.json",
            {
                "files": {
                    name: _sha256_file(stage_dir / name) for name in _MANIFEST_FILES
                }
            },
        )
        os.replace(stage_dir, artifact_dir)
    finally:
        if stage_dir.exists():
            shutil.rmtree(stage_dir)
    return verify_clustering_artifact_directory(artifact_dir)


def verify_clustering_artifact_directory(artifact_dir: Path) -> dict[str, Any]:
    """Verify manifest hashes, labels, source mapping, and run metadata."""
    artifact_dir = artifact_dir.resolve()
    manifest = _read_json_object(artifact_dir / "artifact_manifest.json")
    metadata = _read_json_object(artifact_dir / "metadata.json")
    files = manifest.get("files")
    if not isinstance(files, dict) or set(files) != set(_MANIFEST_FILES):
        raise ValueError("Clustering artifact manifest has missing or unexpected entries.")
    for filename, expected_hash in files.items():
        if not isinstance(filename, str) or Path(filename).name != filename:
            raise ValueError("Clustering manifest contains an invalid file path.")
        if not isinstance(expected_hash, str) or _sha256_file(
            artifact_dir / filename
        ) != expected_hash:
            raise ValueError(f"Clustering artifact checksum mismatch: {filename}.")

    labels = np.load(
        artifact_dir / "cluster_labels.npy",
        mmap_mode="r",
        allow_pickle=False,
    )
    source_lines = np.load(
        artifact_dir / "source_line_numbers.npy",
        mmap_mode="r",
        allow_pickle=False,
    )
    input_metadata = metadata.get("input")
    artifacts = metadata.get("artifacts")
    cluster_metadata = metadata.get("clusters")
    source_metadata = metadata.get("source_row_mapping")
    if not isinstance(input_metadata, dict):
        raise ValueError("Clustering metadata is missing its input record.")
    if not isinstance(artifacts, dict):
        raise ValueError("Clustering metadata is missing its artifact record.")
    if not isinstance(cluster_metadata, dict):
        raise ValueError("Clustering metadata is missing its cluster record.")
    if not isinstance(source_metadata, dict):
        raise ValueError("Clustering metadata is missing its source-row record.")
    if (
        not isinstance(expected_count := input_metadata.get("sample_count"), int)
        or isinstance(expected_count, bool)
        or not isinstance(input_metadata.get("feature_count"), int)
        or isinstance(input_metadata.get("feature_count"), bool)
        or input_metadata["feature_count"] < 1
    ):
        raise ValueError("Clustering metadata is missing required records.")
    if (
        labels.ndim != 1
        or source_lines.ndim != 1
        or labels.size != expected_count
        or source_lines.size != expected_count
        or labels.dtype.kind not in {"i", "u"}
        or source_lines.dtype.kind not in {"i", "u"}
    ):
        raise ValueError("Persisted labels or source-row mapping have invalid dimensions.")
    if (
        _array_sha256(labels) != artifacts.get("labels_array_sha256")
        or _array_sha256(source_lines)
        != artifacts.get("source_line_numbers_array_sha256")
        or source_lines.size == 0
        or np.any(source_lines < 1)
        or np.unique(source_lines).size != source_lines.size
    ):
        raise ValueError("Persisted labels or source-row mapping failed validation.")
    unique_labels, counts = np.unique(labels, return_counts=True)
    expected_cluster_sizes = {
        str(int(label)): int(count)
        for label, count in zip(unique_labels, counts, strict=True)
        if label != -1
    }
    if (
        cluster_metadata.get("cluster_count") != len(expected_cluster_sizes)
        or cluster_metadata.get("cluster_sizes") != expected_cluster_sizes
        or not isinstance(input_metadata.get("artifact_reference"), dict)
    ):
        raise ValueError("Persisted cluster statistics or input references are invalid.")
    if (
        cluster_metadata.get("noise_count") != int(np.count_nonzero(labels == -1))
        or source_metadata.get("used_as_model_feature") is not False
        or source_metadata.get("sample_count") != int(source_lines.size)
        or source_metadata.get("array_sha256")
        != artifacts.get("source_line_numbers_array_sha256")
        or metadata.get("anomaly_labels_used") is not False
        or input_metadata.get("sha256")
        != input_metadata.get("artifact_reference", {}).get("input_sha256")
    ):
        raise ValueError("Clustering metadata does not match persisted artifacts.")
    expected_artifact_hashes = {
        "model_file_sha256": "cluster_model.joblib",
        "labels_file_sha256": "cluster_labels.npy",
        "source_line_numbers_file_sha256": "source_line_numbers.npy",
    }
    if any(
        artifacts.get(metadata_key) != files.get(filename)
        for metadata_key, filename in expected_artifact_hashes.items()
    ):
        raise ValueError("Clustering file checksums in metadata do not match the manifest.")
    expected_file_sizes = {
        "model_file_size_bytes": "cluster_model.joblib",
        "labels_file_size_bytes": "cluster_labels.npy",
        "source_line_numbers_file_size_bytes": "source_line_numbers.npy",
    }
    if any(
        artifacts.get(metadata_key) != (artifact_dir / filename).stat().st_size
        for metadata_key, filename in expected_file_sizes.items()
    ):
        raise ValueError("Clustering file sizes in metadata do not match the artifacts.")
    return metadata


def load_clustering_artifact(artifact_dir: Path) -> ClusteringModel:
    """Verify then load a clustering artifact from a trusted directory."""
    artifact_dir = artifact_dir.resolve()
    metadata = verify_clustering_artifact_directory(artifact_dir)
    estimator = joblib.load(artifact_dir / "cluster_model.joblib")
    labels = np.load(artifact_dir / "cluster_labels.npy", allow_pickle=False)
    source_lines = np.load(
        artifact_dir / "source_line_numbers.npy",
        allow_pickle=False,
    )
    return ClusteringModel(
        algorithm=str(metadata["algorithm"]),
        config=dict(metadata["configuration"]),
        estimator=estimator,
        labels=labels,
        source_line_numbers=source_lines,
        input_feature_count=int(metadata["input"]["feature_count"]),
        metadata=metadata,
    )


def _write_json(path: Path, value: dict[str, Any]) -> None:
    path.write_text(
        json.dumps(value, indent=2, sort_keys=True, allow_nan=False) + "\n",
        encoding="utf-8",
    )


def _read_json_object(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"Expected a JSON object in {path}.")
    return value


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()
