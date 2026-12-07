# Phase 6.4 SVD Representation Comparison Report

## Scope and method

This phase compares Truncated SVD on the six already-persisted HDFS v1
representations from Phases 5.3-5.5. No feature variant was created or
reweighted. Each run used the same deterministic, ordered 300,000-row sample,
the exact persisted CSR matrix and feature order, and a fresh experiment
directory. The TF-IDF-only input is the required reference.

The primary comparison uses 100 components. The 200-component secondary
comparison was run after checking the available physical memory and output
disk space. Runs were sequential and used the existing
[`dimensionality_reduction.py`](../ml_engine/src/log_cluster/reduction/dimensionality_reduction.py)
implementation:

| Parameter | Value |
|---|---|
| Estimator | `sklearn.decomposition.TruncatedSVD` |
| Algorithm | `randomized` |
| Components | 100 primary; 200 secondary |
| `random_state` | 42 |
| `n_iter` | 7 |
| `n_oversamples` | 10 |
| `power_iteration_normalizer` | `QR` |
| `tol` | 0.0 |
| Native numerical thread limit | 1 |
| Runtime | Python 3.12.10; scikit-learn 1.9.1; NumPy 2.5.5; SciPy 1.18.1 |

The six inputs are listed below with their exact persisted dimensions,
weights, and source paths. Applied scales are from the Phase 5.4 metadata;
the structured field groups have 41 categorical and four numeric columns.
`—` means the block is absent, not a zero-weight block.

| Representation | Input shape | Nonzeros | Sparsity | CSR bytes | Compressed input bytes | Configured weights (text / categorical / numeric) | Applied block scales (text / categorical / numeric) | Persisted input matrix |
|---|---:|---:|---:|---:|---:|---|---|---|
| TF-IDF reference | 300,000 × 14,068 | 5,118,864 | 99.878711% | 42,150,916 | 1,695,187 | 1.0 / — / — | 1.0 / — / — | [`tfidf_matrix.npz`](../storage/artifacts/tfidf_hdfs_v1/tfidf_matrix.npz) |
| TF-IDF + categorical | 300,000 × 14,109 | 6,318,864 | 99.850713% | 51,750,916 | 1,850,832 | 1.0 / 0.5 / 0.25 | 1.0 / 0.25 / — | [`matrix.npz`](../storage/artifacts/feature_integration_hdfs_v1/tfidf_plus_categorical/matrix.npz) |
| TF-IDF + numeric | 300,000 × 14,072 | 6,318,864 | 99.850321% | 51,750,916 | 2,074,473 | 1.0 / 0.5 / 0.25 | 1.0 / — / 0.125 | [`matrix.npz`](../storage/artifacts/feature_integration_hdfs_v1/tfidf_plus_numeric/matrix.npz) |
| TF-IDF + categorical + numeric | 300,000 × 14,113 | 7,518,864 | 99.822413% | 61,350,916 | 2,230,471 | 1.0 / 0.5 / 0.25 | 1.0 / 0.25 / 0.125 | [`matrix.npz`](../storage/artifacts/feature_integration_hdfs_v1/tfidf_plus_combined/matrix.npz) |
| Combined, category-heavy | 300,000 × 14,113 | 7,518,864 | 99.822413% | 61,350,916 | 2,230,395 | 1.0 / 1.0 / 0.25 | 1.0 / 0.5 / 0.125 | [`matrix.npz`](../storage/artifacts/feature_integration_hdfs_v1/tfidf_plus_combined_category_heavy/matrix.npz) |
| Combined, numeric-heavy | 300,000 × 14,113 | 7,518,864 | 99.822413% | 61,350,916 | 2,229,608 | 1.0 / 0.5 / 0.5 | 1.0 / 0.25 / 0.25 | [`matrix.npz`](../storage/artifacts/feature_integration_hdfs_v1/tfidf_plus_combined_numeric_heavy/matrix.npz) |

The fitted TF-IDF input uses the existing 300,000-row HDFS v1 sample. Its
matrix content hash is
`62304957f4390da8d4e439bb30df01cc3a40d7fd6d6b46e5d64f77cb55a6b85e`;
the dataset checksum is
`d5e6e7e8bcee85631a9a183b6b2d18ea4e62eec3ea784da6ac46dacdfbe1cb3f`.
All representations use the same source-line array hash
`ac825b4302eae2f351a10b4ca3b46308e10fcf703e85cac3496ebd8fc10ac11c`
and source-line stream hash
`fa79741135d4b25e2c10b0cb139ea4a7e535950b483e1a436559f75056554b1e`.

## Results

All transformed outputs are dense `float32` arrays with 300,000 rows. The
complete per-component `explained_variance_`, `explained_variance_ratio_`,
cumulative variance, input/output hashes, runtime metadata, and effective
configuration are retained in each run's `metadata.json`.

| Representation | Components | Input dimensions / nnz | Transformed dimensions | Cumulative explained-variance ratio | Fit (s) | Transform (s) | Score bytes | NPY file bytes | Model bytes | Repeat and integrity |
|---|---:|---|---|---:|---:|---:|---:|---:|---:|---|
| TF-IDF reference | 100 | 300,000 × 14,068 / 5,118,864 | 300,000 × 100 | 0.9581362409 | 23.796 | 0.160 | 120,000,000 | 120,000,128 | 2,727,164 | Exact / pass |
| TF-IDF + categorical | 100 | 300,000 × 14,109 / 6,318,864 | 300,000 × 100 | 0.9645137809 | 18.792 | 0.161 | 120,000,000 | 120,000,128 | 2,684,156 | Exact / pass |
| TF-IDF + numeric | 100 | 300,000 × 14,072 / 6,318,864 | 300,000 × 100 | 0.9610089910 | 19.234 | 0.120 | 120,000,000 | 120,000,128 | 2,798,900 | Exact / pass |
| Combined | 100 | 300,000 × 14,113 / 7,518,864 | 300,000 × 100 | 0.9664339197 | 19.343 | 0.178 | 120,000,000 | 120,000,128 | 2,807,990 | Exact / pass |
| Combined, category-heavy | 100 | 300,000 × 14,113 / 7,518,864 | 300,000 × 100 | 0.9763529183 | 19.543 | 0.137 | 120,000,000 | 120,000,128 | 2,788,198 | Exact / pass |
| Combined, numeric-heavy | 100 | 300,000 × 14,113 / 7,518,864 | 300,000 × 100 | 0.9715861266 | 18.771 | 0.126 | 120,000,000 | 120,000,128 | 2,776,340 | Exact / pass |
| TF-IDF reference | 200 | 300,000 × 14,068 / 5,118,864 | 300,000 × 200 | 0.9605759310 | 27.660 | 0.193 | 240,000,000 | 240,000,128 | 5,905,940 | Exact / pass |
| TF-IDF + categorical | 200 | 300,000 × 14,109 / 6,318,864 | 300,000 × 200 | 0.9667886529 | 27.798 | 0.229 | 240,000,000 | 240,000,128 | 5,812,147 | Exact / pass |
| TF-IDF + numeric | 200 | 300,000 × 14,072 / 6,318,864 | 300,000 × 200 | 0.9634923340 | 37.999 | 0.293 | 240,000,000 | 240,000,128 | 5,876,264 | Exact / pass |
| Combined | 200 | 300,000 × 14,113 / 7,518,864 | 300,000 × 200 | 0.9687252963 | 41.458 | 0.314 | 240,000,000 | 240,000,128 | 5,901,132 | Exact / pass |
| Combined, category-heavy | 200 | 300,000 × 14,113 / 7,518,864 | 300,000 × 200 | 0.9780599965 | 36.263 | 0.328 | 240,000,000 | 240,000,128 | 5,906,736 | Exact / pass |
| Combined, numeric-heavy | 200 | 300,000 × 14,113 / 7,518,864 | 300,000 × 200 | 0.9735292248 | 35.572 | 0.285 | 240,000,000 | 240,000,128 | 5,884,756 | Exact / pass |

The `Exact / pass` result means the reloaded model transformed the same CSR
input to scores exactly equal to the saved output, an independent same-seed
fit reproduced the score hash and variance arrays exactly, output and model
shapes passed validation, and each directory's checksummed manifest
verified. Maximum absolute transform/repeat difference was zero. One
200-component categorical-only run had been persisted when the first runner
process stopped; that directory was left unchanged and independently passed
the same reload and repeated-fit checks during resumption.

### Artifact locations

Each SVD run is isolated under
[`representation_comparison`](../storage/artifacts/svd_hdfs_v1/representation_comparison/):

```text
<representation>/<100_components|200_components>/
    artifact_manifest.json
    feature_names.json
    metadata.json
    source_line_numbers.npy
    svd_model.joblib
    transformed_matrix.npy
```

The 12-run integrity, provenance, reproducibility, and preservation audit is stored in
[`comparison_audit.json`](../storage/artifacts/svd_hdfs_v1/representation_comparison/comparison_audit.json).
Per-run resource preflight values are included in each SVD `metadata.json`.
The pre-existing Phase 6.2 SVD reference and Phase 6.3 component experiments
remain in their original directories.

## Resource and integrity observations

- At each run preflight, available physical memory ranged from
  3,860,324,352 to 5,188,763,648 bytes; free output-drive space ranged from
  456,492,089,344 to 458,416,373,760 bytes. The check confirmed that free
  physical memory exceeded the expected dense score bytes plus input CSR
  array storage, and that free disk exceeded the expected score-array size.
- Runs were sequential. Score arrays alone occupy 120,000,000 bytes at 100
  components and 240,000,000 bytes at 200 components. These are output
  storage measurements, not total working-set measurements.
- Peak process memory was not measured. SVD workspaces and other process
  allocations were not bounded by the preflight; no memory-safety claim is
  made.
- All 12 SVD artifact manifests verified. The repeated-fit and reloaded
  transform checks were exact for all configurations.
- Input hashes remained stable during fitting. Every output source-line
  array matched its persisted source map, and that map matched the TF-IDF
  reference element-for-element.
- Before/after snapshots confirmed that all files in the Phase 5.3 TF-IDF,
  Phase 5.4 integration, Phase 6.2 SVD, and Phase 6.3 SVD artifact
  directories were unchanged. The processed dataset retained checksum
  `d5e6e7e8bcee85631a9a183b6b2d18ea4e62eec3ea784da6ac46dacdfbe1cb3f`;
  the original `Data/raw/hdfs/HDFS.log` checksum was unchanged as well.
- The Phase 5.4 metadata explicitly excludes anomaly labels and
  `source.line_number` as model features. The reducer received only the
  persisted CSR matrix and ordered feature names; source lines were used
  only for row alignment and provenance. No anomaly labels were used.

## Interpretation and candidate representations

Adding categorical or numeric blocks adds 41 or four columns respectively
and 1,200,000 stored nonzeros per block group. The combined representations
add 45 columns and 2,400,000 nonzeros over TF-IDF-only. The numeric columns
are standardized and centered in the existing integration artifact; their
applied group scale is 0.125 in the default configuration. Category-heavy
and numeric-heavy variants have the same dimensions and nonzero count as
default combined, but their values differ according to the persisted
weights. No representation was reconstructed or assigned a guessed weight.

The 100-component scores use 120 MB of array storage and the 200-component
scores use 240 MB; saved model artifacts are approximately 2.68-2.81 MB and
5.81-5.91 MB respectively. Increasing from 100 to 200 components gives
modest additional cumulative variance within each representation while
doubling score storage. Fit durations ranged from 18.771 to 23.796 seconds
at 100 components and 27.660 to 41.458 seconds at 200 components in these
single-threaded runs.

Every reported cumulative ratio is specific to its input feature space,
sample, weighting, library environment, and randomized fit. Ratios across
different representations are **not directly comparable evidence of
clustering quality**. The increase from 100 to 200 components describes
additional variance represented within that input only; it is not evidence
that the extra dimensions are useful to clustering. No clustering
experiments or anomaly-label evaluation were performed.

For a later, separately authorized clustering phase, the TF-IDF-only run is
the reference; categorical-only and numeric-only runs are controlled
ablations; default combined and the two weighted combined runs are
sensitivity candidates. These are candidates for comparison, not a ranking
or recommendation that one representation clusters better. The sample
scope and residual path-derived TF-IDF token risks documented in Phase 5.5
remain relevant.

## Verification

| Check | Result |
|---|---|
| Complete ML-engine test suite | 101 passed |
| Ruff (`src` and `tests`) | All checks passed |
| mypy | No issues in 26 source files |
| All 12 SVD manifests and output shapes | Passed |
| Reloaded transform and repeated-fit reproducibility | Exact for all 12 |
| Source-row alignment | Preserved element-for-element |
| Phase 5.3 / 5.4 artifact preservation | Passed |
| Phase 6.2 / 6.3 artifact preservation | Passed |
| Canonical processed dataset checksum | Unchanged |
| Original HDFS log | Unchanged |
| Anomaly labels in feature inputs | Excluded |
| PCA or clustering run | No |
