# Phase 6.1 Dimensionality-Reduction Strategy

> **Historical planning document:** This strategy records the Phase 6.1
> assessment and is superseded for the active pipeline by the Incremental PCA
> implementation described in [the ML pipeline](./ml_pipeline.md). The SVD
> measurements and artifacts discussed below remain historical; they are not
> PCA results.

## Scope and evidence

This document defines the reduction strategy for the HDFS v1 feature
representations. It is planning only: no reducer has been fitted, no
transformed matrix has been created, and no existing data or artifacts have
been changed. Anomaly labels are excluded from fitting, component selection,
and evaluation.

The strategy is based on the existing [feature engineering
strategy](./feature_engineering_strategy.md), [TF-IDF
specification](./tfidf_specification.md), [TF-IDF experiment
report](./tfidf_experiment_report.md), [feature integration
report](./feature_integration_report.md), [feature validation
report](./feature_validation_report.md), and [feature experiment
comparison](./feature_experiment_comparison.md); the implementations in
[`vectorization.py`](../ml_engine/src/log_cluster/features/vectorization.py)
and
[`feature_integration.py`](../ml_engine/src/log_cluster/features/feature_integration.py);
and the manifests and metadata under
[`tfidf_hdfs_v1`](../storage/artifacts/tfidf_hdfs_v1/) and
[`feature_integration_hdfs_v1`](../storage/artifacts/feature_integration_hdfs_v1/).
At the time of the Phase 6.1 review, the ML engine had no SVD or PCA
implementation.

## Verified input representations

The fitted TF-IDF reference uses the deterministic, ordered 300,000-record
HDFS v1 initial sample (Algorithm R, seed 42), not the full source corpus. Its
metadata records schema `hdfs_v1_features_v1`, the dataset and sample
checksums, and the source-line stream hash. The existing Phase 5 validation
report records that source-line order matches across the representation
artifacts.

| Input | Shape | Nonzeros | CSR storage | Input block scales |
|---|---:|---:|---:|---|
| TF-IDF reference | 300,000 × 14,068 | 5,118,864 | 42,150,916 bytes | Text 1.0 |
| TF-IDF + categorical | 300,000 × 14,109 | 6,318,864 | 51,750,916 bytes | Text 1.0; categorical applied scale 0.25 |
| TF-IDF + numeric | 300,000 × 14,072 | 6,318,864 | 51,750,916 bytes | Text 1.0; numeric applied scale 0.125 |
| TF-IDF + categorical + numeric | 300,000 × 14,113 | 7,518,864 | 61,350,916 bytes | Text 1.0; categorical 0.25; numeric 0.125 |
| Combined, category-heavy | 300,000 × 14,113 | 7,518,864 | 61,350,916 bytes | Text 1.0; categorical 0.5; numeric 0.125 |
| Combined, numeric-heavy | 300,000 × 14,113 | 7,518,864 | 61,350,916 bytes | Text 1.0; categorical 0.25; numeric 0.25 |

Weights above are the applied scales recorded in Phase 5.4 metadata. The
categorical group has 41 columns and the numeric group has four. The
integrated matrices are sparse CSR, but are not globally row-normalized.
Their input hashes and feature-name order must be treated as part of the
reduction configuration; matrices must not be reconstructed with guessed
weights. The three combined weight variants differ in values even though
their shapes and nonzero counts match.

All candidates retain the same 300,000-row mapping. Source-line numbers are
provenance and alignment keys only, never reducer features. Raw block IDs,
IP/port identities, timestamps with unverified semantics, and anomaly labels
remain excluded. The TF-IDF vocabulary includes residual `_task_`, `part-`,
and `subdir` path-derived tokens; their possible quasi-identifier or
high-influence behavior remains unresolved.

## Primary approach: Truncated SVD

`sklearn.decomposition.TruncatedSVD` is the primary candidate because it
operates on sparse input without centering it. It can consume the existing
CSR matrices without converting the full feature matrix to dense form.
Unlike centered PCA, its component directions are derived from the
uncentered input; this is a meaningful distinction for nonnegative TF-IDF
and for the already weighted integrated matrices.

Use the TF-IDF-only representation as the mandatory reference. Compare it
with the persisted categorical-only, numeric-only, and default combined
matrices. Keep the category-heavy and numeric-heavy combined representations
as secondary weight-sensitivity runs. Do not treat any variant as preferred
before results; variance captured is a representation diagnostic, not
evidence of better clusters.

Use staged component counts:

- **Core grid:** 50, 100, 200, and 300 components for each of the four main
  representations.
- **Extended grid:** 500 components only after the 300-component runs pass
  runtime and memory gates. Run it on the four main representations, then on
  weight-sensitivity variants only if their 100- and 300-component results
  warrant the extra cost.
- **Weight sensitivity:** category-heavy and numeric-heavy combined
  representations at 100 and 300 components initially.

These are experiment candidates, not an asserted optimum or a variance
target. The grid ranges from strong compression to a more expressive latent
space while keeping the dense output bounded enough to measure. A
300,000-row `float32` output requires approximately 60, 120, 240, 360, and
600 million bytes for 50, 100, 200, 300, and 500 components, respectively,
before temporary working memory and serialization overhead. The 500
component case is therefore conditional, and runs must be sequential.

For reproducible randomized SVD, record and explicitly set
`algorithm="randomized"`, `n_iter=7`, `n_oversamples=10`,
`power_iteration_normalizer="QR"`, and a fixed `random_state=42`; record the
scikit-learn, NumPy, and SciPy versions and numerical thread settings as
well. These settings are a controlled starting point, not a performance
claim. Use the same ordered input matrix and its verified content hash for
each fit.

Truncated SVD returns a **dense** row-by-component representation even when
its input is sparse. The fit must never call `toarray()` or `todense()` on the
full input. Measure and persist the transformed output separately from the
unchanged CSR source. If output size or working memory exceeds the agreed
budget, stop that configuration or use a bounded, row-batched transform
written to a disk-backed array; do not hold several dense outputs in memory.

Report `explained_variance_`, `explained_variance_ratio_`, and cumulative
explained-variance ratio for every fit. These values describe the
uncentered-SVD representation and depend on the input variant and its block
scales. Report the first tested component count reaching 80% and 90%
cumulative explained variance, if any; these are descriptive checkpoints,
not required thresholds or selection rules. If a target is not reached in
the tested grid, say so rather than extrapolating. No cluster-quality claim
can be made from explained variance.

## PCA and other methods

Conventional PCA centers input features. Scikit-learn's sparse-input support
is solver- and version-dependent; many PCA solver paths require dense input,
and explicitly centering a large sparse matrix would destroy its sparsity.
For scale, a dense `float32` array of the TF-IDF baseline shape alone would
require 16,881,600,000 bytes (about 15.7 GiB); `float64` would require twice
that, before solver workspaces or copies. The combined representation is
slightly larger. This is not a safe full-matrix operation under the
project's stated memory constraints. Do not densify the full TF-IDF or
integrated matrix for PCA.

PCA is at most an optional diagnostic for the four-column standardized
numeric block, not a production alternative to Truncated SVD. Its dense
`300,000 × 4` `float32` input is about 4.8 MB, so explicit conversion of
that isolated block is bounded. If pursued later, compare 2, 3, and 4
components, document PCA's centering, verify the fitted scaler/input
identity, and report component variances. Four components provide no
dimensionality reduction; fewer components may discard information.
The Phase 5.5 evidence shows some numeric/text redundancy, but does not
establish that PCA improves a downstream result. Recheck the selected
scikit-learn version's sparse solver behavior before any PCA implementation.

Do not add another method or dependency in this phase. Random projection
could be considered only as a separately justified fallback if measured SVD
runtime is unacceptable; it would not provide explained-variance values and
would require its own distance-preservation and reproducibility validation.
No evidence currently justifies that extra branch.

## Selection principles and risks

1. Keep the original TF-IDF CSR matrix and its manifest as the immutable
   reference.
2. Select no component count from vocabulary reduction, explained variance,
   or artifact size alone. Evaluate cluster behavior only in a later,
   explicitly authorized phase, without anomaly labels.
3. Keep categorical-only, numeric-only, and combined reductions as
   independently traceable ablations; do not merge their learned components
   into the TF-IDF baseline.
4. Record block weights, input hashes, feature order, and row mapping with
   each reducer. A changed input matrix or weight is a new experiment.
5. Account for dense outputs and SVD workspaces in addition to the small
   sparse input storage. Measure peak memory with a reliable OS-level
   process measurement where available; omit it if the measurement cannot
   be trusted.
6. Interpret results as sample-based. The 300,000-record fit sample does not
   establish full-corpus variance structure or generalization to future
   records.

No PCA/SVD fit, transformed matrix, cluster experiment, or Phase 6.2 work is
part of Phase 6.1.
