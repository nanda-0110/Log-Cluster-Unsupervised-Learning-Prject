# Cluster Explainability Specification

## Scope and input contract

Phase 8.2 explains only the persisted Phase 7.2 experiment outputs. It does
not fit a clustering model, change an assignment, select a parameter, or use
anomaly labels. The runner validates the Phase 7.2 experiment manifests,
clustering artifacts, selected 100-component SVD representations, shared
2,000-row mapping, TF-IDF artifact, canonical processed-dataset checksum,
and source-line mappings before writing explanations.

The explanation input matrix and labels must have the same ordered rows.
Source-row positions and original source-line numbers are provenance only;
they are never feature columns. Explanatory fields are read post hoc from the
canonical processed rows: severity, logger, event category, recognized
operation, normalized/original message, and message length. Raw-line,
parsed-identifier, endpoint-identity, and anomaly-label values are not
accessed for explanation or persisted.

## Output contract

Each completed experiment receives an independent, non-overwriting artifact
directory containing:

- `cluster_profiles.json`: cluster ID, record count, share of assigned and
  total fit rows, dominant severity/logger/category/recognized-operation
  counts, and message-length summary.
- `cluster_text_explanations.json`: representative normalized messages,
  frequent meaningful tokens, and top post-hoc TF-IDF terms.
- `representative_records.json`: bounded source-row/source-line references,
  masked original messages, normalized messages, and distance to the
  representative reference.
- `noise_summary.json`: a separate summary for label `-1`, or an explicit
  zero-noise record. Noise is never emitted as an ordinary cluster.
- `explanation_metadata.json`: algorithm/configuration, representation,
  input experiment and matrix checksums, source-map checksums, upstream
  artifact references, selection methods, isolation flags, and dataset
  identity.
- `artifact_manifest.json`: SHA-256 checksums for the five JSON outputs.

The run directory has a manifest covering its run metadata and a status entry
for every Phase 7.2 experiment. Resource-skipped input runs remain skipped
and receive no explanation artifact. The verifier checks every child
manifest, provenance link, profile/noise count, and persisted string for
unmasked identifiers.

## Representative and text methods

- K-Means and MiniBatch K-Means representatives are actual records nearest
  to the fitted cluster centroid.
- DBSCAN, HDBSCAN, and Agglomerative representatives are actual records
  nearest in Euclidean distance to the component-wise feature median of the
  cluster in its SVD input space. This is a deterministic central-record
  heuristic; it is not an estimator centroid or a true medoid, and it does
  not assume that density-based algorithms have centroids.
- Frequent tokens are counted from normalized messages and ranked by
  document support, occurrence count, then token.
- TF-IDF terms are mean weights from the existing aligned TF-IDF matrix over
  each cluster's source rows. They are post-hoc lexical summaries, not
  attribution of an SVD component or a clustering decision.
- Message lengths summarize the original message's Unicode code-point
  length; they do not include the entire raw log line.

All emitted text, including original-message excerpts, is masked for
recognized HDFS block IDs, IPv4/IPv6 addresses, attached IPv4 ports, and
recognized job IDs. The canonical dataset is read-only and remains
unchanged. Explanations identify statistical regularities; they do not claim
that a frequent token or category is a cluster's definitive meaning.

## Limits and interpretation

The runner processes the 300,000-row canonical dataset once to explain the
full-reference fit and to retain records for the shared subset. Shared
experiment explanations use the exact persisted 2,000 source rows. It
reuses the existing 100-component matrices and TF-IDF CSR artifact; it does
not densify the original high-dimensional sparse matrix. No peak-memory
measurement is made by this phase.

Profiles are descriptive and depend on the upstream representation,
algorithm, parameters, and sample population. Shared-subset results must
not be presented as full-dataset results. A single full-reference model is
not evidence of cluster stability or anomaly-detection accuracy.
