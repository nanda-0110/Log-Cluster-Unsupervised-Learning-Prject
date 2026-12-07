# Phase 6.1 Dimensionality-Reduction Experiment Plan

## Purpose and boundaries

This plan specifies a future controlled evaluation of dimensionality
reduction for the HDFS v1 feature artifacts. It does not execute fits,
create transformed matrices, change existing artifacts, use anomaly labels,
or start Phase 6.2. Follow the [dimensionality-reduction
strategy](./dimensionality_reduction_strategy.md) for rationale and verified
input facts.

## Preflight and immutable inputs

Before any experiment:

1. Verify the TF-IDF and integration artifact manifests and each listed file.
   Record the exact SHA-256 of every input matrix and feature-name file used.
2. Confirm CSR format, matrix shape, dtype, feature count, unique ordered
   feature names, and 300,000-row count.
3. Confirm each representation's source-line array matches the TF-IDF row
   map element-for-element and matches the recorded source-line hash.
4. Confirm the processed dataset/sample identity and schema recorded by the
   TF-IDF metadata. Do not reload or rewrite the canonical dataset for a
   matrix-only reduction fit.
5. Confirm excluded inputs remain absent: source line as a feature, raw
   block IDs, endpoint identities, unverified timestamp magnitudes, and
   anomaly labels.
6. Write all future outputs to a new, versioned reduction artifact
   directory. Never overwrite either Phase 5 artifact directory.

If any check fails, stop before fitting and report the exact mismatch.

## Truncated-SVD experiment matrix

Use the existing persisted CSR matrices without changing their values or
weights:

| Run group | Input artifact | Shape | SVD component counts |
|---|---|---:|---|
| Reference | TF-IDF baseline | 300,000 × 14,068 | 50, 100, 200, 300 |
| Categorical ablation | TF-IDF + categorical | 300,000 × 14,109 | 50, 100, 200, 300 |
| Numeric ablation | TF-IDF + numeric | 300,000 × 14,072 | 50, 100, 200, 300 |
| Default combined | TF-IDF + categorical + numeric | 300,000 × 14,113 | 50, 100, 200, 300 |
| Category-weight sensitivity | Combined, category-heavy | 300,000 × 14,113 | 100, 300 |
| Numeric-weight sensitivity | Combined, numeric-heavy | 300,000 × 14,113 | 100, 300 |

This is 20 core fits if all gates pass. The 500-component extension is a
separate, conditional stage: run it sequentially on each of the four main
inputs only after reviewing measured fit time, output size, and peak working
set at 300 components. Add 500-component weight-sensitivity runs only if
the initial sensitivity results justify that additional cost. Do not hold
multiple input matrices or dense outputs simultaneously.

Use one explicit parameter set for the primary comparison:

| Parameter | Planned value |
|---|---|
| Estimator | `sklearn.decomposition.TruncatedSVD` |
| `algorithm` | `"randomized"` |
| `n_components` | Per run grid above |
| `n_iter` | `7` |
| `n_oversamples` | `10` |
| `power_iteration_normalizer` | `"QR"` |
| `random_state` | `42` |
| Input | Existing CSR matrix, unchanged |
| Output | Dense component scores; preserve measured dtype, target `float32` if supported |

Record exact library versions, OS, CPU/thread configuration, elapsed fit and
transform times, and the full effective estimator parameters. Do not alter
the random seed, weighting, or input ordering within the comparison. If a
library-version compatibility issue forces a parameter change, treat it as
a separately recorded experiment rather than silently substituting a
default.

## PCA diagnostic (optional, isolated)

PCA is not part of the main representation comparison and must never receive
the full TF-IDF or integrated matrices. If the small-block diagnostic is
approved after the SVD resource pilot:

- Input only the existing standardized four-column numeric block from the
  integration artifacts; verify its ordered feature names and checksum.
- Convert only that `300,000 × 4` block to a dense array, record its dtype
  and exact allocation size, and center with the declared PCA estimator.
- Evaluate 2, 3, and 4 components; record the selected solver and exact
  scikit-learn version after confirming its behavior for this input.
- Compare explained and cumulative variance with no anomaly labels and make
  no claim that the result improves clustering.

This diagnostic is optional because the numeric block has only four
features; four components do not reduce its dimension, while fewer may
discard information. Do not extend PCA to one-hot categorical or full
integrated matrices in this plan.

## Execution and resource protocol

1. Run one configuration at a time in a fresh process. Load one CSR input,
   fit one reducer, transform once, calculate metrics, persist the
   separately versioned result, release memory, and then start the next
   configuration.
2. Measure fit time and transform time separately using a monotonic clock.
   Also record end-to-end time for load, fit, transform, and artifact write.
3. Measure input CSR storage, model artifact size, dense output shape/dtype,
   output bytes, and compressed artifact size. For `float32`, the score
   arrays require approximately 60 MB at 50 components, 120 MB at 100,
   240 MB at 200, 360 MB at 300, and 600 MB at 500 (decimal units), before
   working buffers and serialization.
4. Measure peak process working set with a reliable OS-level mechanism in
   a fresh process when available. Record the measurement method and
   sampling interval. Do not substitute Python allocation tracing for
   native-library peak memory; omit peak memory if unavailable or
   unreliable.
5. Stop an experiment before the next component count if it exceeds the
   approved memory/runtime budget. Do not retry with smaller batches or
   altered solver settings without recording a distinct configuration.
6. Preserve only the experiment outputs required by the approved plan.
   Keep temporary arrays and models out of the Phase 5 directories.

## Metrics and validation criteria

For every run record:

- Input representation name, CSR shape/nnz/dtype, matrix SHA-256, feature
  names/order hash, configured and applied feature-block weights, and
  source-line mapping hash.
- Effective SVD parameters, runtime/library versions, seed, thread settings,
  fit/transform/end-to-end seconds, and peak memory only when reliable.
- `n_components`, output shape and dtype, dense output bytes, persisted
  reducer size, transformed-output size, and SHA-256 checksums.
- `explained_variance_`, `explained_variance_ratio_`, cumulative explained
  variance, and the first tested component count at or above 80% and 90%,
  if reached. A threshold not reached must be reported as not reached.

Accept an output only if:

1. The input remains CSR and its pre-fit hash is unchanged.
2. The reducer has the expected number of components and its component
   matrix has shape `(n_components, input_columns)`.
3. Transformed scores have shape `(300,000, n_components)`, finite values,
   and a recorded dtype.
4. The reducer, output, input matrix, ordered feature names, sample identity,
   and source-line mapping are tied together by a manifest with checksums.
5. Reloading the persisted reducer and applying `transform` to the same
   input reproduces the saved scores exactly in a fixed software/thread
   environment, or meets a documented numerical tolerance if exact equality
   is not stable. Record the comparison method and maximum absolute error.
6. An independent repeated fit with the same configuration reproduces the
   component scores and variance metrics in the same environment. If
   numerical libraries or hardware differ, compare using a declared
   tolerance and report the environment difference; do not claim
   cross-platform bitwise reproducibility.

The SVD scores are dense, so validation must not call `toarray()` or
`todense()` on the full input. Shape/finite-value checks and score hashes do
not demonstrate clustering quality.

## Interpretation and decision record

Compare component counts within each input representation and report
variance captured alongside runtime, memory, and artifact cost. Interpret
variance curves in light of each input's weighting: structured block scales
change the variance landscape. Do not compare a weighted variant as if it
were the same input as the text-only baseline.

No component count is selected in advance. The 80% and 90% cumulative
variance values are descriptive; they are not mandatory acceptance
thresholds and do not replace downstream evaluation. Any recommendation
for a later clustering phase must preserve the TF-IDF-only result as the
reference and must be based on authorized, label-free clustering
experiments. Anomaly labels must not enter component selection.

Document unresolved results explicitly: variance not captured by the
candidate grid, memory/runtime gates not met, unstable numerical output,
unexamined residual path-token influence, and any limitations caused by
fitting on the 300,000-record sample rather than the full HDFS v1 corpus.

## Phase boundary

Phase 6.1 ends with this strategy and experiment plan. It does not authorize
fitting SVD or PCA, writing transformed arrays, choosing clustering
parameters, running clustering, or beginning Phase 6.2.
