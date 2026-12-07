# Phase 5.5 Feature Validation Report

## Executive summary

The Phase 5.3 TF-IDF baseline and Phase 5.4 structured integrations were
validated against the canonical 300,000-row HDFS v1 processed dataset. All
representations retain the same source-line order; persisted matrices and
feature-name mappings pass their manifests and shape/hash checks. A second
full integration run reproduced all 14 representation matrix hashes,
categorical category ordering, numeric distributions, source-line mapping,
and persisted feature-name hashes.

The TF-IDF-only representation remains the required reference for later
dimensionality reduction. Categorical and numeric integrations remain
experimental ablations: this phase measured structural consistency,
redundancy, and storage, not clustering quality. No feature variant is
claimed to produce better clusters.

## Verified inputs and preservation

| Item | Verified value |
|---|---|
| Processed dataset | 300,000 rows, schema `hdfs_v1_features_v1` |
| Processed dataset SHA-256 | `d5e6e7e8bcee85631a9a183b6b2d18ea4e62eec3ea784da6ac46dacdfbe1cb3f` |
| Source-line stream hash | `fa79741135d4b25e2c10b0cb139ea4a7e535950b483e1a436559f75056554b1e` |
| Persisted row-map array hash | `ac825b4302eae2f351a10b4ca3b46308e10fcf703e85cac3496ebd8fc10ac11c` |
| TF-IDF reference | 300,000 × 14,068 CSR; 5,118,864 nonzeros |
| TF-IDF CSR content hash | `62304957f4390da8d4e439bb30df01cc3a40d7fd6d6b46e5d64f77cb55a6b85e` |
| TF-IDF feature-name hash | `39fc3f1a1348f51bc6c1316c88517c7d16f97824fa0bc15c77caf59742ad346f` |

During the row audit, each processed record's source line was compared with
the persisted TF-IDF row map at the same row index. Source lines were
strictly increasing, and both the stream and array hashes matched. The
processed dataset's SHA-256 was unchanged after validation.

The TF-IDF manifest and every listed file were hashed before and after the
audit; all remained byte-for-byte unchanged. The same check was made for all
Phase 5.4 integration files. Repeat-run artifacts were written only to a
temporary directory and removed afterward; neither the TF-IDF nor Phase 5.4
artifact directories were overwritten.

## Representation consistency

- All 14 representations in the experiment metadata have exactly 300,000
  rows. The five persisted integration matrices also have 300,000 rows and
  match the persisted source-line mapping length.
- Baseline feature names are unique. Feature names reconstructed from the
  ordered category maps, numeric names, and TF-IDF feature list were unique
  for all 14 variants. Saved feature-name hashes for persisted variants
  matched the reconstructed order and the second full run.
- Each saved matrix reloads as CSR. Matrix dimensions, CSR-content hashes,
  feature-name count/hashes, structured-block dimensions, scaler/encoder
  dimensions, row-map integrity, and artifact-manifest checksums passed.
- Repeat runs matched matrix hashes for all 14 variants and matched category
  ordering, numeric distributions, row-map hash, and saved feature-name
  hashes.
- Neither production vectorization module calls `toarray()` or `todense()`.
  TF-IDF and final integration matrices remain sparse. The existing
  implementation intentionally materializes only the four-column numeric
  working block (300,000 × 4) for centering/standardization; this is not a
  dense conversion of the TF-IDF matrix.
- The structured builder reads only explicit schema paths for severity,
  logger, event category, operation, and the four count/length features.
  Source line numbers are used for alignment only. It does not read raw
  block-ID values, IP/port identities, raw lines, timestamps, the unverified
  third parsed integer, or anomaly labels as feature inputs. No anomaly
  labels entered feature construction or selection.

### Categorical missing and unknown handling

The canonical sample has zero missing values for severity, logger, event
category, and operation, and zero unknown values for the closed-set severity
and event-category checks. Future values not seen during fit are encoded
with an out-of-range code and ignored by `OneHotEncoder(handle_unknown=
"ignore")`.

The audit found a diagnostic edge case: `None` was counted as both missing
and unknown when that feature had no missing category during fit. The
categorical code mapper was corrected to count missing and unknown
separately. A missing value is encoded as its own one-hot column only if it
was observed during fitting; otherwise it is counted as missing and yields
an all-zero row for that feature, just like other unseen values. A focused
test now covers this policy. The sample had no missing values, so this fix
does not change any persisted Phase 5.4 feature block, matrix, or hash.

## Identifier leakage review

Structural checks of all baseline and reconstructed integrated feature names
found:

| Check | Result |
|---|---:|
| Standard HDFS raw block-ID-shaped terms (`blk_<digits>`) | 0 |
| IPv4-shaped terms | 0 |
| Source-line fields in structured feature names | 0 |
| Anomaly-label fields used by the builder | 0 |

The implementation allow-lists only the described normalized text matrix and
explicit structured feature paths; source identifiers are never appended as
columns. Severity/logger/category/operation values are component or event
attributes, not raw host IPs or block IDs.

**Residual path-token risk remains:** 8,289 TF-IDF feature names contain
`_task_`, 6,787 contain `part-`, and 192 contain `subdir`. These are residual
path/task/part tokens explicitly preserved by the tokenizer and called out in
the feature strategy. They are not raw block IDs or IP identities, but some
may act as high-cardinality quasi-identifiers and may duplicate little
semantic event information. This phase did not remove or rewrite them.
Their treatment remains an explicit downstream ablation question.

## Feature quality and redundancy checks

### Categorical support and long tail

The observed cardinalities are modest (2 severity, 9 logger, 10 event
categories, and 20 operation values), so the blocks are not large in column
count. Their supports are nevertheless skewed:

- Severity: INFO 290,263 rows; WARN 9,737.
- Event category: the two least frequent observed values are
  `block_offset_update` (2) and `packet_handling` (40).
- Logger: the least frequent observed components have 3, 48, and 198 rows.
- Operation: the least frequent values have 1, 2, 3, and 6 rows.

Each fitted one-hot field contributes one active value per row in this
sample. The groups add 41 categorical columns and 1,200,000 nonzeros. No
raw identity leakage was found, but rare categories can still be
disproportionately distinctive and need to remain separately ablatable.

Event category and operation are both derived from message patterns. Their
sample contingency has 20 nonzero event/operation pairs; 4 of 10 observed
event categories contain multiple operations. The most common operation
within each event category accounts for 68.8% of rows. This shows overlap,
but not a one-to-one duplicate mapping. Both features may still count
message distinctions already represented by TF-IDF.

### Numeric redundancy and influence

The numeric features have the following Pearson correlations in the
standardized sample (rounded):

| | Message length | Token count | Block-ID count | Endpoint count |
|---|---:|---:|---:|---:|
| Message length | 1.000 | 0.300 | 0.225 | 0.028 |
| Token count | 0.300 | 1.000 | -0.440 | 0.388 |
| Block-ID count | 0.225 | -0.440 | 1.000 | -0.450 |
| Endpoint count | 0.028 | 0.388 | -0.450 | 1.000 |

Message length and token count are related but not interchangeable in this
sample. Text length is also strongly associated with the count of active
TF-IDF columns per row: correlations are 0.824 for message length and 0.635
for token count. This is structural redundancy with text representation,
not evidence that either field harms clustering.

The configured combined numeric block has weight 0.25, divided by
`sqrt(4)`, so each standardized column is scaled by 0.125. Its weighted
per-row L2 norm has mean 0.232, median 0.244, 95th percentile 0.398, and
maximum 1.310; TF-IDF-only row norms are approximately 1.0. The numeric
group is therefore smaller than text on average but can exceed the text
norm for some rows. This tail is a reason to compare the recorded numeric
weight variants and inspect similarity behavior later; no clustering-based
dominance conclusion is possible here.

Block-ID count takes only values 1 and 2, and endpoint count takes values
0–3. These fields are occurrence counts, not entity identities. Their
limited supports and correlations make them low-dimensional but not
automatically useful. The feature schema's missing size units and
unverified timestamp/third-integer semantics remain reasons to exclude those
fields.

## Recommendations and unresolved decisions

### Engineering recommendation

1. Keep the **TF-IDF-only matrix** as the mandatory reference representation
   for subsequent dimensionality reduction.
2. Carry **TF-IDF + categorical** and **TF-IDF + numeric** as separate
   ablation candidates, not as replacements for the reference. Their
   separate artifacts make it possible to measure each block's downstream
   effect independently.
3. Keep the **combined** representation and both recorded weight variants
   as sensitivity candidates only. Compare them with text-only and
   one-block variants under a declared downstream protocol; do not select
   based on column or nonzero counts.
4. Treat the residual `_task_`, `part-`, and `subdir` token families as an
   explicit review item. If tested, use a separately versioned text
   representation and preserve the original baseline.
5. Continue to exclude raw IDs, IPs/ports, source-line identifiers,
   timestamps with unverified semantics, and anomaly labels.

### Questions requiring later experiments

- Do severity or logger help beyond message text, or primarily duplicate
  event-family distinctions?
- Does event category or operation add stable information beyond TF-IDF,
  given their derivation from the same message?
- Do message length, token count, block-ID count, or endpoint count improve
  representation behavior, and what weights avoid per-row numeric dominance?
- Do residual task/part path tokens encode meaningful context or
  quasi-identifiers?

These questions require downstream similarity/reduction and eventually
clustering experiments. This report does not answer them and makes no
cluster-quality claims.
