# Phase 7 Representation Selection

## Initial candidate set

Use the existing 100-component Phase 6.4 artifacts as the bounded initial
representation set:

| Role | Representation | Artifact |
|---|---|---|
| Reference baseline | TF-IDF-only | [`tfidf_reference/100_components`](../storage/artifacts/svd_hdfs_v1/representation_comparison/tfidf_reference/100_components/) |
| Categorical ablation | TF-IDF + categorical | [`tfidf_plus_categorical/100_components`](../storage/artifacts/svd_hdfs_v1/representation_comparison/tfidf_plus_categorical/100_components/) |
| Numeric ablation | TF-IDF + numeric | [`tfidf_plus_numeric/100_components`](../storage/artifacts/svd_hdfs_v1/representation_comparison/tfidf_plus_numeric/100_components/) |
| Combined candidate | TF-IDF + categorical + numeric, default Phase 5.4 weights | [`tfidf_plus_combined/100_components`](../storage/artifacts/svd_hdfs_v1/representation_comparison/tfidf_plus_combined/100_components/) |

The TF-IDF-only representation remains the mandatory reference. The two
single-block representations permit separate categorical and numeric
ablations, while default combined is one recorded integrated candidate.
This four-item set directly addresses the feature-block comparisons already
validated in Phases 5.5 and 6.4 without multiplying every later algorithm
run across all weight variants.

## Why these candidates

Phase 6.4 confirms all four inputs have the same 300,000 source-aligned
rows, exact persisted weights, and reproducible 100-component outputs. Their
input shapes and nonzeros are:

| Representation | Input shape | Nonzeros | Applied categorical / numeric scale |
|---|---:|---:|---|
| TF-IDF-only | 300,000 × 14,068 | 5,118,864 | — / — |
| Categorical | 300,000 × 14,109 | 6,318,864 | 0.25 / — |
| Numeric | 300,000 × 14,072 | 6,318,864 | — / 0.125 |
| Default combined | 300,000 × 14,113 | 7,518,864 | 0.25 / 0.125 |

Each SVD score artifact has 300,000 × 100 float32 values, or
120,000,000 array bytes. These candidates are selected for baseline and
ablation coverage, not because their explained-variance ratios rank
clustering utility. Ratios from distinct feature spaces do not provide
comparable evidence of clustering quality.

## Deferred variants

- **Combined, category-heavy** and **combined, numeric-heavy** remain
  sensitivity analyses. Defer them from the initial algorithm comparison;
  revisit only if a later, declared experiment has a specific block-weight
  question.
- **TF-IDF 50 components** is a useful lower-storage sensitivity against
  the 100-component baseline. It is not a separate feature representation
  and need not be run across every algorithm by default.
- **200, 300, and 500 components** increase dense score storage to 240,
  360, and 600 MB per 300,000 rows respectively. The TF-IDF-only 100 to
  200 comparison showed a modest within-input explained-variance increase
  relative to doubling storage. Higher counts are deferred unless a later
  result gives a concrete reason to pay that cost.
- No SVD result identifies a best component count or representation for
  clustering. The later clustering phase must preserve label-free
  evaluation and must not use anomaly labels to choose among candidates.

## Provenance and constraints

All candidate arrays are in the Phase 6.4
[`representation_comparison`](../storage/artifacts/svd_hdfs_v1/representation_comparison/)
tree with checksummed manifests and aligned source-line arrays. Repeated
fits and reloaded transforms were exact in the recorded environment.
Source-line numbers remain provenance, never features. Phase 5.3/5.4 and
6.2/6.3 artifacts and the canonical dataset remain unchanged.

This is a candidate-set recommendation only. It reports no clustering
quality, parameter tuning, or anomaly-label result.
