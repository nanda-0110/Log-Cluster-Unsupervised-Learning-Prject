# Phase 6.5 Final Dimensionality-Reduction Validation

## Scope and evidence

This report consolidates the reusable sparse Truncated SVD implementation
(Phase 6.2), the TF-IDF component-count experiment (Phase 6.3), and the
six-representation comparison (Phase 6.4). The fitted sample is the
deterministic, ordered 300,000-record HDFS v1 sample. No PCA, clustering,
parameter tuning, or anomaly-label evaluation is included.

The Phase 5.3 TF-IDF manifest and the Phase 5.4 integration manifest and
persisted matrices were verified. All Phase 6.2 and Phase 6.3 SVD manifests,
and each of the 12 Phase 6.4 manifests, were verified using the repository
SVD verifier. Phase 6.4's
[`comparison_audit.json`](../storage/artifacts/svd_hdfs_v1/representation_comparison/comparison_audit.json)
records input/output hashes, dimensions, timings, exact repeated-fit and
reloaded-transform checks, source mapping, resource preflight, and
preservation checks. Phase 6.4 outputs were exactly reproducible in the
recorded environment; this does not assert cross-platform reproducibility.

## Component-count comparison: TF-IDF reference

The Phase 6.3 component series uses the unchanged 300,000 × 14,068
float32 CSR reference (5,118,864 nonzeros, 42,150,916 CSR bytes). All runs
used randomized Truncated SVD with seed 42, seven iterations, ten
oversamples, QR power normalization, and tol 0.0.

| Components | Output array | NPY file | Model file | Cumulative explained-variance ratio | Fit (s) | Transform (s) | Repeat |
|---:|---:|---:|---:|---:|---:|---:|---|
| 50 | 60,000,000 B | 60,000,128 B | 1,295,921 B | 0.9097993682 | 4.7388 | 0.0647 | Exact |
| 100 | 120,000,000 B | 120,000,128 B | 2,745,979 B | 0.9581464803 | 13.2258 | 0.0985 | Exact |
| 200 | 240,000,000 B | 240,000,128 B | 5,953,583 B | 0.9605912876 | 29.3227 | 0.2061 | Exact |
| 300 | 360,000,000 B | 360,000,128 B | 9,204,344 B | 0.9628325490 | 45.2268 | 0.3224 | Exact |
| 500 | 600,000,000 B | 600,000,128 B | 15,977,382 B | 0.9664927301 | 78.6869 | 0.5229 | Exact |

Within the TF-IDF-only experiments, 100 components are a reasonable
**default candidate** for an initial downstream comparison: relative to 50,
the observed cumulative ratio rises from 0.9098 to 0.9581 for an additional
60,000,000 score bytes. This is a resource/variance trade-off, not a
clustering-quality result. Keep 50 components as a lower-storage sensitivity
candidate. A 200-component run can be reserved for a later explicit
sensitivity question; its TF-IDF-only ratio rises by only about 0.24
percentage points over the independently fitted 100-component run while
doubling score storage. The 300- and 500-component outputs cost more and
show smaller incremental changes in these measurements; no evidence here
requires carrying them into an initial clustering comparison.

The component-count fits are independent randomized fits, not nested
component prefixes. Their cumulative ratios are empirical summaries from
the sample and must not be interpreted as a selector or target.

## Representation comparison

The following values are from the persisted Phase 6.4 artifacts, with
matching fit configuration and 100- and 200-component comparisons:

| Representation | Input shape / nnz | Applied categorical / numeric scale | Cumulative ratio (100 / 200) | Fit seconds (100 / 200) | Score bytes (100 / 200) |
|---|---|---|---|---|---|
| TF-IDF reference | 300,000 × 14,068 / 5,118,864 | — / — | 0.9581362409 / 0.9605759310 | 23.796 / 27.660 | 120M / 240M |
| TF-IDF + categorical | 300,000 × 14,109 / 6,318,864 | 0.25 / — | 0.9645137809 / 0.9667886529 | 18.792 / 27.798 | 120M / 240M |
| TF-IDF + numeric | 300,000 × 14,072 / 6,318,864 | — / 0.125 | 0.9610089910 / 0.9634923340 | 19.234 / 37.999 | 120M / 240M |
| Default combined | 300,000 × 14,113 / 7,518,864 | 0.25 / 0.125 | 0.9664339197 / 0.9687252963 | 19.343 / 41.458 | 120M / 240M |
| Combined, category-heavy | 300,000 × 14,113 / 7,518,864 | 0.5 / 0.125 | 0.9763529183 / 0.9780599965 | 19.543 / 36.263 | 120M / 240M |
| Combined, numeric-heavy | 300,000 × 14,113 / 7,518,864 | 0.25 / 0.25 | 0.9715861266 / 0.9735292248 | 18.771 / 35.572 | 120M / 240M |

Weights are the existing Phase 5.4 configurations, not newly designed
settings. All comparison outputs are 300,000 × component-count dense
float32 scores. NPY files add 128 bytes to score-array sizes; saved models
were 2,684,156-2,807,990 bytes at 100 components and
5,812,147-5,906,736 bytes at 200 components. Full timings, file sizes,
per-component variance arrays, hashes, and feature block details are in the
[Phase 6.4 report](./svd_representation_comparison_report.md).

Ratios across different representations **are not comparable evidence of
clustering quality**. The block scales change each input's variance
landscape; a larger cumulative ratio does not mean that the representation
will produce more useful clusters. Phase 5.5 also documents that event and
operation fields are heuristic/text-correlated and numeric features are
partly redundant with text.

## Resource measurements and limitations

- The Phase 6.3 conditional 500-component preflight recorded
  5,222,879,232 bytes available physical memory and
  459,930,726,400 bytes free disk before that run. It completed, but peak
  process memory was not measured.
- During Phase 6.4 run preflights, available physical memory was
  3,860,324,352-5,188,763,648 bytes and free disk was
  456,492,089,344-458,416,373,760 bytes. Runs were sequential. Peak process
  memory remained unmeasured.
- Dense score storage is measured and persisted; it does not represent
  total SVD working memory. No memory-safety claim is made.
- The artifacts and exact repeats were checked with Python 3.12.10,
  scikit-learn 1.9.1, NumPy 2.5.5, and SciPy 1.18.1 for Phase 6.4. No
  cross-version or cross-hardware bitwise guarantee is asserted.
- These are sample-based representations. Results do not establish
  full-corpus variance structure or future-record behavior.
- Residual `_task_`, `part-`, and `subdir` vocabulary tokens remain a
  documented unresolved influence/quasi-identifier concern.
- Source lines are provenance only; raw block IDs, endpoint identities,
  unverified timestamp magnitudes, and anomaly labels were not reducer
  features.

## Phase 7 representation candidates

For a manageable, label-free Phase 7 experiment set, retain these existing
100-component representations:

1. **TF-IDF-only** — required reference baseline.
2. **TF-IDF + categorical** — categorical ablation.
3. **TF-IDF + numeric** — numeric ablation.
4. **Default combined** — tests the persisted default integration as one
   candidate.

Keep the 50-component TF-IDF result as a storage sensitivity option rather
than a separate mandatory feature representation. Defer the two combined
weight-sensitivity variants and 200/300/500 component choices from the
initial candidate set: their measured variance does not establish a
clustering benefit, and applying every variant to every later algorithm
would multiply resource use without Phase 7 evidence. They remain
persisted, integrity-checked options for a specifically justified later
question.

No cluster count or algorithm is selected by this SVD report. Representation
selection must be revisited only with authorized, label-free clustering
experiments; anomaly labels are not available for feature selection or
evaluation.

## Final validation

| Validation | Result |
|---|---|
| Phase 5.3 TF-IDF artifact manifest | Verified |
| Phase 5.4 integration manifest and five saved matrices | Verified |
| Phase 6.2 initial SVD artifact | Verified |
| Phase 6.3 component artifacts | All five verified |
| Phase 6.4 representation artifacts | All 12 verified |
| Phase 6.4 repeat fits and reloaded transforms | Exact; all 12 |
| Phase 6.4 source-row alignment | Preserved element-for-element |
| Phase 5.3/5.4 and Phase 6.2/6.3 preservation | Confirmed |
| Canonical processed dataset checksum | Unchanged |
| Original HDFS log | Unchanged |
| PCA or clustering | Not run |
