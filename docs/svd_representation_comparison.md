# Phase 6.4 SVD Representation Comparison

## Summary

The six persisted Phase 5 representations were compared with the reusable
randomized Truncated SVD implementation at 100 and 200 components. Each
representation retains 300,000 aligned rows. Inputs and weights are taken
from their original manifests; no new feature variant was created.

| Representation | Input dimensions | nnz | Applied categorical / numeric scale | Cumulative ratio (100) | Cumulative ratio (200) |
|---|---:|---:|---|---:|---:|
| TF-IDF reference | 300,000 × 14,068 | 5,118,864 | — / — | 0.9581362409 | 0.9605759310 |
| TF-IDF + categorical | 300,000 × 14,109 | 6,318,864 | 0.25 / — | 0.9645137809 | 0.9667886529 |
| TF-IDF + numeric | 300,000 × 14,072 | 6,318,864 | — / 0.125 | 0.9610089910 | 0.9634923340 |
| Combined | 300,000 × 14,113 | 7,518,864 | 0.25 / 0.125 | 0.9664339197 | 0.9687252963 |
| Combined, category-heavy | 300,000 × 14,113 | 7,518,864 | 0.5 / 0.125 | 0.9763529183 | 0.9780599965 |
| Combined, numeric-heavy | 300,000 × 14,113 | 7,518,864 | 0.25 / 0.25 | 0.9715861266 | 0.9735292248 |

Text weight is 1.0 in all representations. Phase 5.4 manifests store
categorical weight 0.5 and numeric weight 0.25 for both single-block
ablations; only the included block is applied (categorical 0.25 or numeric
0.125 after the four-field scaling rule). The combined variants use the
effective weights shown above. Full input paths, dimensions, sparsity,
timings, output/model sizes, and per-component variance arrays are in the
[detailed report](./svd_representation_comparison_report.md) and each
experiment's metadata.

## Cost and interpretation

Every output is dense `float32`: 120,000,000 score bytes at 100 components
and 240,000,000 at 200. Model sizes were 2.68-2.81 MB and 5.81-5.91 MB,
respectively. Fit times were 18.771-23.796 seconds at 100 and
27.660-41.458 seconds at 200; transforms took 0.120-0.178 seconds and
0.193-0.328 seconds. All runs used random seed 42, seven iterations, ten
oversamples, QR power normalization, and one native numerical thread.

Structured blocks add a relatively small number of columns but add
1.2 million stored nonzeros per block group. Thus representation changes
affect both the input variance structure and its sparsity. Cumulative
explained-variance ratios are conditional on each distinct feature space and
weighting: comparisons across feature spaces do not establish clustering
quality. No representation is declared superior.

The TF-IDF-only result remains the reference; categorical-only and
numeric-only are ablations; default combined and the two recorded weighted
variants are sensitivity candidates for a future, authorized clustering
comparison. No PCA or clustering was run in Phase 6.4.

All 12 output artifacts passed integrity and exact reproducibility checks.
Source-row alignment was preserved, anomaly labels were excluded, and
Phase 5.3, 5.4, 6.2, and 6.3 artifacts and the canonical processed dataset
were unchanged. Peak process memory was not measured, so no memory-safety
claim is made. See the [comparison audit](../storage/artifacts/svd_hdfs_v1/representation_comparison/comparison_audit.json)
and [detailed verification report](./svd_representation_comparison_report.md).
