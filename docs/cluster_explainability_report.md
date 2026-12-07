# Cluster Explainability Report

## Scope and persisted outputs

Explanations were generated from the verified Phase 7.2 run
[`phase72_controlled_20261202T190652Z`](../storage/artifacts/clustering_hdfs_v1/phase72_controlled_20261202T190652Z/)
and persisted separately at
[`phase82_explainability_20261202T201137Z`](../storage/artifacts/cluster_explainability_hdfs_v1/phase82_explainability_20261202T201137Z/).
The run took 83.95 seconds and contains 842 files totaling 12,846,140 bytes.

| Input population | Completed explanations | Resource skips |
|---|---:|---:|
| Shared 2,000-row subset | 139 | 0 |
| Full 300,000-row reference | 1 | 3 |
| **Total** | **140** | **3** |

There were no explanation failures. Each completed experiment has its own
profiles, text summaries, representatives, noise summary, metadata, and
checksummed manifest. The three Phase 7.2 resource skips were retained as
skips; they were not fitted or explained. The shared runs use the same
persisted source rows and the same four approved 100-component
representations.

## Verified implementation behavior

- All 140 completed explanation artifacts and the run-level manifest passed
  integrity verification. The run verifier confirms 140 completed, three
  skipped, and zero failed entries.
- Every explanation records the source experiment checksum, algorithm
  configuration, representation, dataset checksum, and input row/source-line
  map checksums. The runner checked those source mappings against the
  clustering artifacts, SVD maps, TF-IDF map, and canonical processed data.
- The canonical processed dataset and upstream experiment artifacts were
  read-only. Source-line numbers are references, not model features.
- All 3,341 files in the pre-work protected snapshot matched their original
  SHA-256 values, including the Phase 5/6 artifact roots, the Phase 7.2
  experiment root, canonical processed data and metadata, and the original
  HDFS log. Protected directory inventories also had no missing or added
  files.
- Noise label `-1` is summarized separately and excluded from ordinary
  cluster profiles. No anomaly labels were used.
- Persisted explanation strings passed the block-ID, IPv4/IPv6, port, and
  recognized-job-ID masking check. Original-message text is emitted only in
  masked form; source data itself is not altered.
- Synthetic tests verify deterministic output, cluster/noise separation,
  centroid and median representative selection, row alignment, masking,
  invalid-input rejection, persistence, and tamper detection.

## Shared-subset profile observations

Across 139 overlapping experiment outputs, 2,108 cluster-profile instances
were produced. Their observed cluster sizes ranged from 2 to 1,771 records.
Noise appeared in 66 shared runs, all from the density-based families in
this run. Across those noise summaries, the most frequent dominant
event-category profile was `block_deletion` (34 summaries), followed by
`data_transfer` (12), `block_storage_update` (9), and `block_allocation`
(8). `dfs.FSDataset` and `dfs.FSNamesystem` were the two most frequent
dominant logger values in those noise summaries.

Across all shared cluster-profile instances, the most frequent dominant
category labels were `block_deletion` (588 profiles), `block_reception`
(451), `packet_response` (299), and `block_allocation` (253).
`dfs.FSNamesystem` and `dfs.DataNode$PacketResponder` were frequent
dominant loggers. `INFO` was the dominant severity in 2,017 profiles and
`WARN` in 91.

These are counts of *profile instances across repeated, overlapping
experiments*, not counts of unique source records or independent samples.
They describe recurring statistical facets in the generated explanations;
they do not establish operational meaning, anomaly status, or cluster
quality. Noise summaries similarly describe records assigned `-1` by each
specific configuration; they do not identify confirmed anomalies.

## Separate full-reference illustration

The only completed full-reference explanation is the TF-IDF-reference
K-Means run (`k=8`, seed 42). It is not compared as though it used the
shared 2,000-row population. Its eight profiles partition the 300,000
processed rows. Dominant category/logger pairs and profile sizes included:

| Cluster | Records (% of fit rows) | Dominant profile facets |
|---:|---:|---|
| 0 | 21,097 (7.0%) | `data_transfer`; mainly `dfs.DataNode$DataXceiver`; mixed INFO/WARN |
| 1 | 45,463 (15.2%) | `block_reception`; `dfs.DataNode$PacketResponder`; INFO |
| 2 | 46,263 (15.4%) | `block_storage_update`; `dfs.FSNamesystem`; INFO |
| 3 | 45,481 (15.2%) | `packet_response`; `dfs.DataNode$PacketResponder`; INFO |
| 4 | 37,574 (12.5%) | `block_deletion`; `dfs.FSDataset`; INFO |
| 5 | 46,777 (15.6%) | `block_reception`; `dfs.DataNode$DataXceiver`; INFO |
| 6 | 37,199 (12.4%) | `block_deletion`; `dfs.FSNamesystem`; INFO |
| 7 | 20,146 (6.7%) | Mainly `block_allocation`, with `block_verification`; mixed INFO/WARN |

The token summaries for these profiles include terms such as `received`,
`terminating`, `deleting`, and `allocateblock`, consistent with the
structured event-category/logger fields. This correspondence is a useful
human-inspection lead, not proof that a profile has one definitive meaning.
Cluster 0's mixture of INFO and WARN records also illustrates that a
cluster is not a severity label. All representative original messages in
the persisted artifacts are masked.

## Limitations

Representatives for DBSCAN, HDBSCAN, and Agglomerative are selected by
Euclidean distance to a component-wise SVD-space median. That is a
deterministic central-record heuristic, not a density center, model
centroid, or true medoid. TF-IDF terms are post-hoc lexical summaries and
are not model attribution. The explanations do not validate semantic
coherence, explain causality, or measure anomaly-detection performance.
Peak memory was not measured.
