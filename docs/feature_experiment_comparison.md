# Phase 5.5 Feature Experiment Comparison

## Comparison basis

Configurations and weights below are taken from the persisted Phase 5.4
metadata and
[`feature_integration.py`](../ml_engine/src/log_cluster/features/feature_integration.py),
not inferred from vocabulary size. All 14 variants use the 300,000-row
Phase 5.3 TF-IDF reference in the same row order. The baseline uses 14,068
text columns and 5,118,864 nonzeros.

Density is `nnz / (rows * columns)` and sparsity is its complement. CSR
storage is `data + indices + indptr`; compressed bytes are recorded only for
persisted composite matrices. Single-field ablations were measured
transiently, and their structured component blocks are persisted; composite
NPZ sizes for those ablations are not available and are not estimated.
Compose time measures matrix composition from fitted blocks, not JSONL
loading or feature fitting. Peak memory was not reliably measured.

## All evaluated representations

| Representation | Added structured columns | Configured weights (text / categorical / numeric) | Shape | Nonzeros | Density | Sparsity | CSR bytes | Compressed bytes | Compose seconds |
|---|---:|---|---:|---:|---:|---:|---:|---:|---:|
| TF-IDF reference | 0 | 1.0 / — / — | 300,000 × 14,068 | 5,118,864 | 0.121289% | 99.878711% | 42,150,916 | 1,695,187 (reference artifact) | Reused |
| + severity | 2 | 1.0 / 0.5 / — | 300,000 × 14,070 | 5,418,864 | 0.128379% | 99.871621% | 44,550,916 | Not persisted | 0.082 |
| + logger | 9 | 1.0 / 0.5 / — | 300,000 × 14,077 | 5,418,864 | 0.128315% | 99.871685% | 44,550,916 | Not persisted | 0.121 |
| + event category | 10 | 1.0 / 0.5 / — | 300,000 × 14,078 | 5,418,864 | 0.128306% | 99.871694% | 44,550,916 | Not persisted | 0.098 |
| + operation | 20 | 1.0 / 0.5 / — | 300,000 × 14,088 | 5,418,864 | 0.128215% | 99.871785% | 44,550,916 | Not persisted | 0.090 |
| TF-IDF + all categorical | 41 | 1.0 / 0.5 / — (applied 0.25) | 300,000 × 14,109 | 6,318,864 | 0.149287% | 99.850713% | 51,750,916 | 1,850,832 | 0.097 |
| + message length | 1 | 1.0 / — / 0.25 | 300,000 × 14,069 | 5,418,864 | 0.128388% | 99.871612% | 44,550,916 | Not persisted | 0.066 |
| + token count | 1 | 1.0 / — / 0.25 | 300,000 × 14,069 | 5,418,864 | 0.128388% | 99.871612% | 44,550,916 | Not persisted | 0.068 |
| + block-ID count | 1 | 1.0 / — / 0.25 | 300,000 × 14,069 | 5,418,864 | 0.128388% | 99.871612% | 44,550,916 | Not persisted | 0.067 |
| + endpoint count | 1 | 1.0 / — / 0.25 | 300,000 × 14,069 | 5,418,864 | 0.128388% | 99.871612% | 44,550,916 | Not persisted | 0.067 |
| TF-IDF + all numeric | 4 | 1.0 / — / 0.25 (applied 0.125) | 300,000 × 14,072 | 6,318,864 | 0.149679% | 99.850321% | 51,750,916 | 2,074,473 | 0.082 |
| Combined | 45 | 1.0 / 0.5 / 0.25 (applied 0.25 / 0.125) | 300,000 × 14,113 | 7,518,864 | 0.177587% | 99.822413% | 61,350,916 | 2,230,471 | 0.106 |
| Combined, category-heavy | 45 | 1.0 / 1.0 / 0.25 (applied 0.5 / 0.125) | 300,000 × 14,113 | 7,518,864 | 0.177587% | 99.822413% | 61,350,916 | 2,230,395 | 0.114 |
| Combined, numeric-heavy | 45 | 1.0 / 0.5 / 0.5 (applied 0.25 / 0.25) | 300,000 × 14,113 | 7,518,864 | 0.177587% | 99.822413% | 61,350,916 | 2,229,608 | 0.129 |

Categorical-only and numeric-only row groups correspond to all four
categorical or all four numeric features. The single-field rows are
one-feature ablations. The default group scale is divided by the square root
of the number of fields, so a four-field group uses a smaller per-field
multiplier than a one-field ablation. Text remains at weight 1.0.

## Feature-block dimensions and behavior

| Block | Field count | Fitted columns | Nonzeros | Encoding / scale | Main limitation |
|---|---:|---:|---:|---|---|
| TF-IDF | 1 text source | 14,068 | 5,118,864 | Existing float32 L2-normalized CSR | Residual task/part path tokens remain in the vocabulary. |
| Categorical: severity | 1 | 2 | 300,000 | One-hot, weight 0.5 alone / 0.25 in four-field group | INFO dominates WARN by sample frequency. |
| Categorical: logger | 1 | 9 | 300,000 | One-hot, weight 0.5 alone / 0.25 grouped | Nine observed components with a long tail; rare logger categories are present. |
| Categorical: event category | 1 | 10 | 300,000 | One-hot, weight 0.5 alone / 0.25 grouped | Heuristic derived from message text; rarest category has 2 rows. |
| Categorical: operation | 1 | 20 | 300,000 | One-hot, weight 0.5 alone / 0.25 grouped | Heuristic derived from message text; overlaps event and text features. |
| Numeric: message length | 1 | 1 | 300,000 | StandardScaler, weight 0.25 alone / 0.125 grouped | Strong correlation (0.824) with TF-IDF active-column count. |
| Numeric: token count | 1 | 1 | 300,000 | StandardScaler, weight 0.25 alone / 0.125 grouped | Correlates with message length and text active-column count. |
| Numeric: block-ID count | 1 | 1 | 300,000 | StandardScaler, weight 0.25 alone / 0.125 grouped | Only values 1 and 2; count is not an identifier. |
| Numeric: endpoint count | 1 | 1 | 300,000 after centering | StandardScaler, weight 0.25 alone / 0.125 grouped | Raw endpoint count is zero for 102,150 rows; centering makes the standardized column dense. |

Each categorical group has one active one-hot value per row on this sample,
including nullable operation where a missing category is fit. There were no
missing candidate values in these 300,000 rows. If a missing category was
not observed at fit time, future nulls and other unseen categories both map
to all-zero for that feature, but the code tracks missing and unknown counts
separately. This behavior is tested; existing matrices are unaffected.

## Storage, reproducibility, and leakage

Persisted grouped matrices are under
[`storage/artifacts/feature_integration_hdfs_v1/`](../storage/artifacts/feature_integration_hdfs_v1/).
The five saved composites are categorical-only, numeric-only, combined,
category-heavy, and numeric-heavy. Their CSR matrices, feature names, and
metadata passed the manifest and shape/hash checks. Individual ablation
blocks, encoders, scaler, and source-line map are separately checksummed.
The original TF-IDF artifacts remain in
[`storage/artifacts/tfidf_hdfs_v1/`](../storage/artifacts/tfidf_hdfs_v1/)
and were not changed.

All 14 matrix hashes reproduced on a second full run. Baseline and
integrated feature names are unique and stable; saved feature-name hashes
match their persisted matrices. The processed data and both existing
artifact directories were unchanged.

No source-line identifiers, raw `blk_<digits>` block IDs, IPv4 identities,
or anomaly labels were found in generated feature names or used as input
columns. Source lines serve only to verify row alignment. The text
representation does contain many feature names with `_task_`, `part-`, and
`subdir` substrings; these are residual path-derived terms rather than
block/IP identities, but their possible quasi-identifier behavior remains
unresolved. Their removal would require a separately versioned tokenizer
and was not attempted here.

## Comparison and recommendation

The additions are small in column count relative to TF-IDF but add nonzeros
for every row in most blocks. The combined representation adds 45 columns,
2,400,000 nonzeros, and 19,200,000 bytes of in-memory CSR storage relative
to the baseline. Its compressed matrix is about 2.23 MB. Numeric centering
accounts for dense values within a small four-column numeric block, not
dense text features.

Keep TF-IDF-only as the reference. Carry categorical-only and numeric-only
as separate controlled candidates; retain combined and the two block-weight
variants as secondary sensitivity candidates. In particular, numeric
weights should be revisited alongside row-wise similarity behavior because
the weighted numeric norm has a long tail and can exceed the TF-IDF row norm
for some records.

All these recommendations concern reproducibility, consistency, and
resource/semantic risks only. No clustering or dimensionality-reduction
experiment has been performed, so no representation is declared superior.
