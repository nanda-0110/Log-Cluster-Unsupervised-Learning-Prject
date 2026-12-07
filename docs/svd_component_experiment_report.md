# Phase 6.3 Truncated SVD Component Experiment Report

## Scope and input

The planned TF-IDF-only component-count runs were performed on the existing
Phase 5.3 HDFS v1 reference. No feature-integration matrix was fitted in this
phase; no PCA or clustering was run; anomaly labels were not accessed.

| Input property | Verified value |
|---|---|
| Artifact directory | `storage/artifacts/tfidf_hdfs_v1/` |
| Matrix | `tfidf_matrix.npz`, SciPy CSR |
| Shape / dtype | 300,000 × 14,068 / `float32` |
| Nonzeros / CSR storage | 5,118,864 / 42,150,916 bytes |
| Matrix content SHA-256 | `62304957f4390da8d4e439bb30df01cc3a40d7fd6d6b46e5d64f77cb55a6b85e` |
| Feature-name order SHA-256 | `39fc3f1a1348f51bc6c1316c88517c7d16f97824fa0bc15c77caf59742ad346f` |
| Source-line stream SHA-256 | `fa79741135d4b25e2c10b0cb139ea4a7e535950b483e1a436559f75056554b1e` |
| Processed dataset SHA-256 | `d5e6e7e8bcee85631a9a183b6b2d18ea4e62eec3ea784da6ac46dacdfbe1cb3f` |
| Runtime | Python 3.12.10, scikit-learn 1.9.1, NumPy 2.5.5, SciPy 1.18.1 |

All runs used the existing `fit_tfidf_reference()` implementation and the
same randomized-SVD configuration except for component count:
`random_state=42`, `algorithm="randomized"`, `n_iter=7`,
`n_oversamples=10`, `power_iteration_normalizer="QR"`, and `tol=0.0`.
Runs were sequential, with each configuration written to a separate
directory under
[`component_experiments`](../storage/artifacts/svd_hdfs_v1/component_experiments/).
The Phase 6.2 100-component artifact remains in its original directory.

## Observed results

The explained-variance columns below show the final component's individual
variance and variance ratio, plus the cumulative ratio through the final
component. Each artifact's `metadata.json` records the full per-component
`explained_variance`, `explained_variance_ratio`, and cumulative-ratio
arrays; those files are the exact numerical record.

| Components | Input dimensions | Output dimensions | Last explained variance | Last explained-variance ratio | Cumulative ratio | Fit seconds | Transform seconds | Output dtype | Output array bytes | Output NPY bytes | Model bytes | Repeat hash |
|---:|---:|---:|---:|---:|---:|---:|---:|---|---:|---:|---:|---|
| 50 | 300,000 × 14,068 | 300,000 × 50 | 0.0009714133921 | 0.0011808266863 | 0.9097993682 | 4.7388 | 0.0647 | float32 | 60,000,000 | 60,000,128 | 1,295,921 | Match |
| 100 | 300,000 × 14,068 | 300,000 × 100 | 0.0001308162027 | 0.0001590170286 | 0.9581464803 | 13.2258 | 0.0985 | float32 | 120,000,000 | 120,000,128 | 2,745,979 | Match |
| 200 | 300,000 × 14,068 | 300,000 × 200 | 0.0000174967354 | 0.0000212686100 | 0.9605912876 | 29.3227 | 0.2061 | float32 | 240,000,000 | 240,000,128 | 5,953,583 | Match |
| 300 | 300,000 × 14,068 | 300,000 × 300 | 0.0000156055085 | 0.0000189696802 | 0.9628325490 | 45.2268 | 0.3224 | float32 | 360,000,000 | 360,000,128 | 9,204,344 | Match |
| 500 | 300,000 × 14,068 | 300,000 × 500 | 0.0000136430563 | 0.0000165841702 | 0.9664927301 | 78.6869 | 0.5229 | float32 | 600,000,000 | 600,000,128 | 15,977,382 | Match |

The 80% cumulative-variance checkpoint was first reached at component 9,
and 90% at component 42, in each independently fitted configuration. These
are descriptive thresholds, not selection rules. Since each component-count
run is independently randomized with the same seed, its component sequence
is not assumed to be a strict prefix of another run.

Peak process memory was not measured reliably and is omitted. The dense
output storage sizes above are exact array measurements, not estimates of
total working memory or evidence that the fitting process is memory-safe.

## Conditional 500-component resource decision

Immediately before the 500-component run, Windows reported 16,782,102,528
bytes of physical RAM, 5,222,879,232 bytes available, and 459,930,726,400
bytes free on the output drive. The 500-component output itself was
expected to occupy 600,000,000 bytes as `float32`. A randomized fit can also
hold tall work arrays; a `300,000 × (500 + 10)` float32 work array is about
612 MB. This dimensional estimate is not a measured peak or an upper bound.

Given the observed available RAM and free disk, the experiment was allowed
to proceed sequentially. It completed and its output/model/manifests
verified. No process-level memory-safety claim is made; peak memory remains
unmeasured.

## Reproducibility and preservation

Each of the five saved experiment directories passed
`verify_svd_artifact_directory()`. Each configuration was then fitted again
with the same parameters; output SHA-256, full explained-variance arrays,
and explained-variance-ratio arrays matched its saved artifact exactly.
The output hashes are recorded in the corresponding experiment metadata.

The Phase 6.3 100-component output hash exactly matches the Phase 6.2
artifact (`0d151e2a0a041c94f76c9ffac6a5bd30eb9f81a86d7ed5df567293974e76526c`);
its full variance arrays match as well. Fit and transform times vary slightly
between runs and are reported separately.

The Phase 5.3 TF-IDF artifact verifier passed before and after the
experiments. The Phase 5.4 integration verifier passed, and its source-line
array matched the TF-IDF row map element-for-element. The processed dataset
checksum remained equal to its recorded value. No Phase 5 artifact was
overwritten, no anomaly labels were used, and the original HDFS log was not
modified.

## Experiment artifact directories

| Configuration | Artifact directory |
|---:|---|
| 50 components | [`50_components`](../storage/artifacts/svd_hdfs_v1/component_experiments/50_components/) |
| 100 components | [`100_components`](../storage/artifacts/svd_hdfs_v1/component_experiments/100_components/) |
| 200 components | [`200_components`](../storage/artifacts/svd_hdfs_v1/component_experiments/200_components/) |
| 300 components | [`300_components`](../storage/artifacts/svd_hdfs_v1/component_experiments/300_components/) |
| 500 components | [`500_components`](../storage/artifacts/svd_hdfs_v1/component_experiments/500_components/) |

