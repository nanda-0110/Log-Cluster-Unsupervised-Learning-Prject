# Phase 6.2 Truncated SVD Implementation Specification

## Scope

The implementation provides reusable sparse-input Truncated SVD for the
Log - Cluster ML engine. The initial persisted run is a 100-component
implementation smoke test on the existing HDFS v1 TF-IDF reference. It is
not a selection of the best component count and makes no clustering-quality
claim. No PCA, clustering, feature tuning, or anomaly-label use is included.

The module is
[`dimensionality_reduction.py`](../ml_engine/src/log_cluster/reduction/dimensionality_reduction.py)
in the existing `log_cluster.reduction` package. The package uses the
already-declared scikit-learn, SciPy, NumPy, and joblib dependencies; no
dependency was added.

## Input artifact identity

The implementation verified the Phase 5.3 artifact directory with its
existing `verify_artifact_directory()` routine before fitting. The exact
reference input was:

| Property | Value |
|---|---|
| Artifact directory | `storage/artifacts/tfidf_hdfs_v1/` |
| Matrix file and format | `tfidf_matrix.npz`, SciPy CSR |
| Matrix shape / dtype | 300,000 × 14,068 / `float32` |
| Nonzeros / CSR storage | 5,118,864 / 42,150,916 bytes |
| Matrix content SHA-256 | `62304957f4390da8d4e439bb30df01cc3a40d7fd6d6b46e5d64f77cb55a6b85e` |
| Feature names | `feature_names.json`, in TF-IDF column order |
| Feature names SHA-256 | `39fc3f1a1348f51bc6c1316c88517c7d16f97824fa0bc15c77caf59742ad346f` |
| Source-line mapping | `source_line_numbers.npy`, 300,000 ordered rows |
| Source-line stream SHA-256 | `fa79741135d4b25e2c10b0cb139ea4a7e535950b483e1a436559f75056554b1e` |
| Processed dataset SHA-256 | `d5e6e7e8bcee85631a9a183b6b2d18ea4e62eec3ea784da6ac46dacdfbe1cb3f` |

The dataset is the deterministic, ordered 300,000-record HDFS v1 initial
sample (`hdfs_v1_features_v1`, Algorithm R, seed 42). The fit consumes only
the persisted matrix and ordered feature names. Source-line numbers are
carried as provenance for output alignment, not passed to the reducer.
Neither anomaly labels nor the original HDFS log are read by the reduction
implementation.

## Reusable API and validation

`SVDConfig` explicitly controls `n_components`, `random_state`, randomized
algorithm settings, and tolerance. The Phase 6.2 fit used:

| Parameter | Value |
|---|---|
| `n_components` | 100 |
| `algorithm` | `randomized` |
| `random_state` | 42 |
| `n_iter` | 7 |
| `n_oversamples` | 10 |
| `power_iteration_normalizer` | `QR` |
| `tol` | 0.0 |

`fit_transform_sparse()` accepts canonical finite CSR matrices, requires
unique nonempty feature names matching the matrix columns, and requires the
component count to be positive and less than both input dimensions. It
rejects empty or all-zero fit input, non-CSR input, non-finite values,
unsorted/noncanonical CSR, invalid configurations, and mismatched feature
names with explicit errors. It records the input CSR hash before and after
the fit to detect mutation.

`SVDModelBundle.transform()` applies a fitted reducer to later CSR batches
only when their feature count and ordered feature-name hash match the fit.
It does not refit. Zero rows in an otherwise compatible transform batch are
allowed and map to zero component scores. Reloaded joblib artifacts must
come from a trusted location; the artifact verifier checks listed checksums
before loading the model.

## Output and integrity format

The initial run is stored separately under
[`storage/artifacts/svd_hdfs_v1/tfidf_reference_100_components/`](../storage/artifacts/svd_hdfs_v1/tfidf_reference_100_components/).
It does not overwrite Phase 5.3 or Phase 5.4 artifacts. The directory
contains:

| File | Purpose |
|---|---|
| `svd_model.joblib` | Fitted `SVDModelBundle` and `TruncatedSVD` estimator. |
| `transformed_matrix.npy` | Dense row-by-component scores, written without pickle. |
| `feature_names.json` | Exact input column names and order expected at transform time. |
| `source_line_numbers.npy` | Row-to-source-line mapping copied into the SVD result scope. |
| `metadata.json` | Parameters, runtime versions, input identities, output dimensions/storage/hash, explained variance, and timings. |
| `artifact_manifest.json` | SHA-256 for each other output file. |

Input references in metadata include the Phase 5.3 manifest checksum and
matrix, feature-name, and source-line file checksums; content hashes; sample
and dataset identity; schema; and source-line stream hash. The output
manifest protects the reducer, scores, names, source map, and metadata.
`verify_svd_artifact_directory()` checks these file hashes, the fitted model
configuration and feature count, output shape/dtype/hash, explained-variance
metadata, and source-line mapping. It loads the scores with memory mapping
for integrity validation instead of eagerly copying the full dense output.

## Dense output and resource observations

Truncated SVD consumes the original CSR matrix without converting it to a
dense matrix. Its row-by-component result is dense. At 300,000 rows,
100 `float32` components require 120,000,000 bytes for the array alone.
The persisted NPY file is 120,000,128 bytes. This output-size calculation
does **not** establish that the fitting process is memory-safe: estimator
workspaces, loaded CSR data, model persistence, and validation have
additional memory costs.

Observed for this single smoke run:

| Measurement | Result |
|---|---:|
| Fit duration | 12.7713 seconds |
| Transform duration | 0.1051 seconds |
| Output | 300,000 × 100 `float32`, dense |
| Output array storage | 120,000,000 bytes |
| Output NPY file | 120,000,128 bytes |
| Compressed joblib model | 2,745,979 bytes |
| Sum of explained-variance ratios | 0.9581464803 |
| Peak memory | Not measured |

The variance result is specific to this sample, fitted input, library
versions, and configuration. It does not show that 100 components are
optimal or that any downstream clusters would improve.

## Reproducibility and preservation checks

The 100-component fit was repeated with the same input and configuration.
The persisted and repeated score SHA-256 values matched exactly:
`0d151e2a0a041c94f76c9ffac6a5bd30eb9f81a86d7ed5df567293974e76526c`.
Explained variance and explained-variance ratios also matched. The Phase 5.3
TF-IDF artifact verifier passed before and after the repeated fit; the
Phase 5.4 integration verifier passed; their source-line arrays matched
element-for-element. The processed dataset checksum remained equal to its
recorded SHA-256.

This exact repeat was on the same environment (Python 3.12.10,
scikit-learn 1.9.1, NumPy 2.5.5, SciPy 1.18.1). Cross-version or
cross-hardware bitwise equality is not asserted. The Phase 5 artifacts and
canonical dataset are inputs only and remain unchanged.
