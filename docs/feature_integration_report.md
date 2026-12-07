# Phase 5.4 Structured and Text Feature Integration Report

## Scope and input validation

This is a sparse representation integration experiment for LogHub HDFS v1.
It combines the existing Phase 5.3 text matrix with selected fields in the
canonical `hdfs_v1_features_v1` records. It does not fit a clustering model,
reduce dimensions, use anomaly labels, or modify the processed dataset or
reference TF-IDF artifacts.

The implementation is
[`feature_integration.py`](../ml_engine/src/log_cluster/features/feature_integration.py).
It read the exact feature paths in
[`feature_schema.md`](./feature_schema.md) and
[`extraction.py`](../ml_engine/src/log_cluster/features/extraction.py):

| Candidate | Processed schema path | Included representation |
|---|---|---|
| Severity | `parsed.severity` | Sparse one-hot |
| Logger/component | `parsed.logger` | Sparse one-hot |
| Event category | `categorical.event_category` | Sparse one-hot |
| Operation | `categorical.operation_name` | Sparse one-hot; `null` is a distinct category |
| Message length | `numeric.message_character_length` | Standardized numeric |
| Token count | `numeric.whitespace_token_count` | Standardized numeric |
| Block ID count | `numeric.block_id_count` | Standardized occurrence count; raw IDs excluded |
| Endpoint count | `numeric.ip_endpoint_count` | Standardized endpoint occurrence count; raw addresses and ports excluded |

The only text matrix input is the persisted TF-IDF matrix. Source line numbers
are used exclusively as an alignment key and persisted row map. The code does
not read source raw lines, block-ID values, endpoint identities, timestamps,
the unverified third integer field, or anomaly labels as model inputs.

The canonical processed dataset hash was
`d5e6e7e8bcee85631a9a183b6b2d18ea4e62eec3ea784da6ac46dacdfbe1cb3f`;
its 300,000 records and `fa79741135d4b25e2c10b0cb139ea4a7e535950b483e1a436559f75056554b1e`
source-line stream were checked against the TF-IDF metadata. Each JSONL
record's `source.line_number` was compared with the persisted 300,000-row
TF-IDF mapping at the same row index, and strict ordering and the stream
checksum were checked. The resulting mapping hash was
`ac825b4302eae2f351a10b4ca3b46308e10fcf703e85cac3496ebd8fc10ac11c`.

The baseline TF-IDF matrix remained CSR, shape `(300,000, 14,068)`, with
5,118,864 nonzeros and SHA-256
`62304957f4390da8d4e439bb30df01cc3a40d7fd6d6b46e5d64f77cb55a6b85e`.
The original TF-IDF artifact manifest and all of its listed files passed
integrity verification before and after the integration run.

## Encoding and weighting

One-hot blocks use `OneHotEncoder(handle_unknown="ignore")`. Missing values
have their own category, not the same code as an unseen value; future unseen
categories are assigned an out-of-range code and ignored by the encoder.
Within this sample there were no missing categorical values and no unknown
severity or event-category values. Open-set logger and operation values are
retained as observed categories; future unseen values follow the same
ignore-unknown policy.

The four numeric columns are standardized with sample-fitted
`StandardScaler(with_mean=True, with_std=True)`, cast to `float32`, then
represented as sparse CSR. Centering makes the endpoint-count column
nonzero for zero-endpoint rows as well. This densifies only a 300,000-by-4
numeric working block (not the TF-IDF matrix); the full TF-IDF matrix is never
converted to a dense array.

Default weights are explicit and intentionally unequal:

| Block | Configured weight | Applied scale when grouped |
|---|---:|---:|
| TF-IDF | 1.0 | 1.0 |
| Categorical | 0.5 | 0.25 for four fields (`weight / sqrt(field count)`) |
| Numeric | 0.25 | 0.125 for four fields (`weight / sqrt(field count)`) |

Single-field ablations apply the configured category or numeric weight
directly. Two weight-sensitivity variants double the categorical block or
the numeric block independently. Weights express representation scale, not a
claim that the default or either alternative is optimal. The integrated
matrix is not globally row-normalized; downstream similarity comparisons
must choose and evaluate their normalization explicitly.

## Numeric distributions and categorical coverage

| Numeric feature | Min | Max | Mean | Std. dev. | Unique values | Nonzero raw rows |
|---|---:|---:|---:|---:|---:|---:|
| Message length | 46 | 261 | 92.67079 | 21.03143 | 90 | 300,000 |
| Token count | 4 | 21 | 7.39899 | 2.06413 | 12 | 300,000 |
| Block ID count | 1 | 2 | 1.12525 | 0.33100 | 2 | 300,000 |
| Endpoint count | 0 | 3 | 0.88717 | 0.74530 | 4 | 197,850 |

Each standardized numeric column has approximately zero mean and unit
standard deviation over the sample. Block ID count has only two observed
values, so its variability is limited. Endpoint count is an occurrence
count, not a host identity. Message length counts Unicode code points in
`original_message`; token count follows `cleaned_message.split()`. These are
schema-defined measurements, but their inclusion may correlate with message
families and should be treated as an ablation.

| Categorical field | Distinct observed categories | Missing | Unknown closed-set values |
|---|---:|---:|---:|
| Severity | 2 | 0 | 0 |
| Logger/component | 9 | 0 | Not predeclared; unseen future values are ignored |
| Event category | 10 | 0 | 0 |
| Operation | 20 | 0 | Not predeclared; unseen future values are ignored |

Event categories and operation names are extractor-derived heuristics, not
ground truth. They overlap with words already present in TF-IDF and may
duplicate distinctions; this report measures representation size only.

## Representation experiment results

All experiment rows retain 300,000 source-aligned documents. Densities below
are `nnz / (rows * columns)` as percentages; sparsity is `100 - density`.
CSR bytes are in-memory `data + indices + indptr`; compressed size is the
persisted `.npz` size where the composite was written. Single-field
ablations were measured without saving duplicate composite matrices; their
individual CSR blocks are persisted separately.

| Representation | Added structured features | Configured block weight | Shape (rows × columns) | Nonzeros | Density | Sparsity | CSR bytes | Compressed matrix bytes | Compose seconds |
|---|---:|---|---:|---:|---:|---:|---:|---:|---:|
| TF-IDF baseline | 0 | TF-IDF 1.0 | 300,000 × 14,068 | 5,118,864 | 0.121289% | 99.878711% | 42,150,916 | 1,695,187 (existing Phase 5.3 artifact) | 0 (reused) |
| + severity | 2 | categorical 0.5 | 300,000 × 14,070 | 5,418,864 | 0.128379% | 99.871621% | 44,550,916 | Not persisted individually | 0.082 |
| + logger | 9 | categorical 0.5 | 300,000 × 14,077 | 5,418,864 | 0.128315% | 99.871685% | 44,550,916 | Not persisted individually | 0.121 |
| + event category | 10 | categorical 0.5 | 300,000 × 14,078 | 5,418,864 | 0.128306% | 99.871694% | 44,550,916 | Not persisted individually | 0.098 |
| + operation | 20 | categorical 0.5 | 300,000 × 14,088 | 5,418,864 | 0.128215% | 99.871785% | 44,550,916 | Not persisted individually | 0.090 |
| + all categorical | 41 | categorical 0.5 (applied 0.25) | 300,000 × 14,109 | 6,318,864 | 0.149287% | 99.850713% | 51,750,916 | 1,850,832 | 0.097 |
| + message length | 1 | numeric 0.25 | 300,000 × 14,069 | 5,418,864 | 0.128388% | 99.871612% | 44,550,916 | Not persisted individually | 0.066 |
| + token count | 1 | numeric 0.25 | 300,000 × 14,069 | 5,418,864 | 0.128388% | 99.871612% | 44,550,916 | Not persisted individually | 0.068 |
| + block ID count | 1 | numeric 0.25 | 300,000 × 14,069 | 5,418,864 | 0.128388% | 99.871612% | 44,550,916 | Not persisted individually | 0.067 |
| + endpoint count | 1 | numeric 0.25 | 300,000 × 14,069 | 5,418,864 | 0.128388% | 99.871612% | 44,550,916 | Not persisted individually | 0.067 |
| + all numeric | 4 | numeric 0.25 (applied 0.125) | 300,000 × 14,072 | 6,318,864 | 0.149679% | 99.850321% | 51,750,916 | 2,074,473 | 0.082 |
| + categories and numerics | 45 | categorical 0.5, numeric 0.25 | 300,000 × 14,113 | 7,518,864 | 0.177587% | 99.822413% | 61,350,916 | 2,230,471 | 0.106 |
| Combined, category-heavy | 45 | categorical 1.0, numeric 0.25 | 300,000 × 14,113 | 7,518,864 | 0.177587% | 99.822413% | 61,350,916 | 2,230,395 | 0.114 |
| Combined, numeric-heavy | 45 | categorical 0.5, numeric 0.5 | 300,000 × 14,113 | 7,518,864 | 0.177587% | 99.822413% | 61,350,916 | 2,229,608 | 0.129 |

Compose time measures construction of the sparse matrix from already
vectorized and fitted structured blocks, not JSONL loading, feature fitting,
artifact persistence, or a full end-to-end batch transform. The complete
300,000-row pipeline and artifact write took 10.59 seconds in this run.
Peak memory was not reported because reliable process peak measurement was
not available.

## Interpretation and limitations

- Every candidate remains sparse: the combined matrix has 7,518,864 stored
  values in 4,233,900,000 possible cells (density 0.177587%). No dense
  conversion of TF-IDF occurred.
- Four categorical blocks add 41 columns and 1.2 million nonzeros; together
  they raise CSR storage by about 9.6 MB over text-only. The numeric group
  adds four columns and 1.2 million standardized nonzeros; because centered
  columns are mostly dense, it has a similar CSR storage increase despite
  having few columns.
- Combining both groups gives 45 added columns and 2.4 million added
  nonzeros. Weight changes alter matrix values and content hashes but not
  dimensions or nonzero counts in these runs.
- The standalone event/operation categories are heuristic and text-correlated.
  Severity and logger can introduce component-based separation. Numeric
  lengths/counts can encode message shape. These effects have not been
  evaluated with clustering, so no combination is claimed to improve
  clustering.
- No semantic interpretation is assigned to the third parsed integer or
  timestamps, and no raw identity values are included.

## Persisted artifacts and reproducibility

Integration outputs are separate from the reference at
[`storage/artifacts/feature_integration_hdfs_v1/`](../storage/artifacts/feature_integration_hdfs_v1/).
They include individual sparse categorical/numeric blocks, the fitted
categorical encoders and numeric scaler, source-line mapping, feature names,
metadata, and separately persisted categorical-only, numeric-only, and
combined/weight-sensitivity CSR matrices. The artifact manifest checksums
every output except the manifest itself. The saved matrices and feature-name
arrays passed CSR, dimension, hash, and column-alignment checks.

A second full run in a temporary output directory reproduced matrix hashes
for all 14 representations and reproduced the source-line mapping hash. The
reference TF-IDF artifact manifest and listed files remained unchanged.
Execution and integrity checks are recorded in the accompanying artifact
metadata. No clustering, dimensionality reduction, database changes, or
Phase 5.5 work was performed.
