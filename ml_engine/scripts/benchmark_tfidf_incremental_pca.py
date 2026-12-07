"""Run a reproducible 20,000-row Incremental PCA benchmark on TF-IDF only."""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

import numpy as np
from scipy.sparse import csr_matrix, load_npz  # type: ignore[import-untyped]

from log_cluster.features.vectorization import (
    DEFAULT_TFIDF_ARTIFACT_DIR,
    _json_sha256,
    _matrix_sha256,
    _numpy_array_sha256,
    _sha256_file,
    verify_artifact_directory,
)
from log_cluster.reduction.pca import (
    DEFAULT_PCA_ARTIFACT_ROOT,
    PCAConfig,
    fit_transform_sparse,
    load_pca_model,
    persist_pca_result,
    verify_pca_artifact_directory,
)

SAMPLE_SIZE = 20_000
SAMPLE_SEED = 42
N_COMPONENTS = 100
BATCH_SIZE = 1_024
ARTIFACT_DIR = (
    DEFAULT_PCA_ARTIFACT_ROOT
    / "benchmarks"
    / "tfidf_reference_20k_100_components_seed_42"
)


def main() -> None:
    benchmark_started = time.perf_counter()
    source_metadata = verify_artifact_directory(DEFAULT_TFIDF_ARTIFACT_DIR)
    matrix = load_npz(DEFAULT_TFIDF_ARTIFACT_DIR / "tfidf_matrix.npz")
    if not isinstance(matrix, csr_matrix):
        raise TypeError("The TF-IDF reference input is not a CSR matrix.")

    feature_names = _read_feature_names(
        DEFAULT_TFIDF_ARTIFACT_DIR / "feature_names.json"
    )
    source_lines = np.load(
        DEFAULT_TFIDF_ARTIFACT_DIR / "source_line_numbers.npy",
        allow_pickle=False,
    )
    if (
        matrix.shape[0] != source_lines.size
        or matrix.shape[1] != len(feature_names)
        or matrix.shape[0] < SAMPLE_SIZE
        or source_metadata["matrix"]["sha256"] != _matrix_sha256(matrix)
    ):
        raise ValueError("The TF-IDF matrix, metadata, or row mapping is inconsistent.")
    if ARTIFACT_DIR.exists():
        raise FileExistsError(
            f"Benchmark artifact already exists; refusing to overwrite: {ARTIFACT_DIR}"
        )

    sample_positions = np.sort(
        np.random.default_rng(SAMPLE_SEED).choice(
            matrix.shape[0],
            size=SAMPLE_SIZE,
            replace=False,
        )
    )
    sample_matrix = matrix[sample_positions].tocsr()
    sample_source_lines = source_lines[sample_positions]
    if not isinstance(sample_matrix, csr_matrix):
        raise TypeError("The selected TF-IDF sample is not a CSR matrix.")

    result = fit_transform_sparse(
        sample_matrix,
        feature_names,
        PCAConfig(n_components=N_COMPONENTS, batch_size=BATCH_SIZE),
    )
    sample_reference = {
        "representation": "tfidf_reference",
        "artifact_dir": str(DEFAULT_TFIDF_ARTIFACT_DIR.resolve()),
        "artifact_manifest_sha256": _sha256_file(
            DEFAULT_TFIDF_ARTIFACT_DIR / "artifact_manifest.json"
        ),
        "matrix_sha256": _matrix_sha256(sample_matrix),
        "feature_names_sha256": _json_sha256(feature_names),
        "source_line_numbers_array_sha256": _numpy_array_sha256(
            sample_source_lines
        ),
        "benchmark_scope": "20,000-row reproducible TF-IDF sample",
        "sample_method": "numpy.default_rng choice without replacement, sorted by source row",
        "sample_seed": str(SAMPLE_SEED),
        "sample_size": str(SAMPLE_SIZE),
        "sample_positions_sha256": _numpy_array_sha256(sample_positions),
        "source_matrix_sha256": str(source_metadata["matrix"]["sha256"]),
    }
    result.metadata["benchmark"] = {
        "sample_size": SAMPLE_SIZE,
        "sample_seed": SAMPLE_SEED,
        "sample_method": sample_reference["sample_method"],
        "sample_positions_sha256": sample_reference["sample_positions_sha256"],
    }

    persist_started = time.perf_counter()
    persisted_metadata = persist_pca_result(
        result,
        ARTIFACT_DIR,
        feature_names,
        sample_source_lines,
        sample_reference,
    )
    persist_seconds = time.perf_counter() - persist_started

    reload_started = time.perf_counter()
    verified_metadata = verify_pca_artifact_directory(ARTIFACT_DIR)
    loaded_model = load_pca_model(ARTIFACT_DIR)
    reloaded_scores = np.load(
        ARTIFACT_DIR / "pca_transformed_matrix.npy",
        mmap_mode="r",
        allow_pickle=False,
    )
    reloaded_source_lines = np.load(
        ARTIFACT_DIR / "source_line_numbers.npy",
        mmap_mode="r",
        allow_pickle=False,
    )
    reloaded_transform = loaded_model.transform(sample_matrix, feature_names)
    reload_transform_seconds = time.perf_counter() - reload_started

    if (
        reloaded_scores.shape != (SAMPLE_SIZE, N_COMPONENTS)
        or not np.array_equal(reloaded_source_lines, sample_source_lines)
        or not np.allclose(reloaded_scores, result.scores, rtol=1e-6, atol=1e-7)
        or not np.allclose(reloaded_transform, reloaded_scores, rtol=1e-6, atol=1e-7)
        or verified_metadata != persisted_metadata
    ):
        raise RuntimeError("The saved PCA model, scores, or row mapping failed reload checks.")

    cumulative = verified_metadata["cumulative_explained_variance_ratio"]
    report: dict[str, Any] = {
        "artifact_dir": str(ARTIFACT_DIR.resolve()),
        "source_representation": "tfidf_reference",
        "source_shape": list(matrix.shape),
        "sample_size": SAMPLE_SIZE,
        "sample_seed": SAMPLE_SEED,
        "sample_method": sample_reference["sample_method"],
        "sample_positions_sha256": sample_reference["sample_positions_sha256"],
        "source_line_numbers_sha256": sample_reference[
            "source_line_numbers_array_sha256"
        ],
        "output_shape": list(reloaded_scores.shape),
        "n_components": N_COMPONENTS,
        "batch_size": BATCH_SIZE,
        "explained_variance_ratio": verified_metadata["explained_variance_ratio"],
        "cumulative_explained_variance_ratio": cumulative,
        "cumulative_variance_after_100_components": cumulative[-1],
        "processing_duration_seconds": verified_metadata[
            "processing_duration_seconds"
        ],
        "fit_seconds": verified_metadata["fit_seconds"],
        "transform_seconds": verified_metadata["transform_seconds"],
        "persist_seconds": persist_seconds,
        "reload_and_transform_seconds": reload_transform_seconds,
        "total_benchmark_seconds": time.perf_counter() - benchmark_started,
        "memory_usage": verified_metadata["memory_usage"],
        "batching": verified_metadata["batching"],
        "row_alignment_verified": True,
        "model_and_output_reload_verified": True,
        "output_checksum": verified_metadata["output"]["sha256"],
        "runtime": verified_metadata["runtime"],
    }
    print(json.dumps(report, indent=2, allow_nan=False))


def _read_feature_names(path: Path) -> list[str]:
    try:
        values = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as error:
        raise ValueError(f"Could not read feature names from {path}.") from error
    if not isinstance(values, list):
        raise ValueError("TF-IDF feature names must be a JSON array.")
    feature_names = [value for value in values if isinstance(value, str) and value]
    if len(feature_names) != len(values):
        raise ValueError("TF-IDF feature names contain invalid entries.")
    return feature_names


if __name__ == "__main__":
    main()
