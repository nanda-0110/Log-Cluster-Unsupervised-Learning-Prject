# Final Offline Clustering Analysis

## Evidence boundary

This analysis consolidates the verified Phase 7.2 experiment outputs and the
Phase 8.2 explanations. The shared comparison used the same deterministic
2,000 source rows and four existing 100-component representations. It
contains 139 completed shared runs. The separate 300,000-row reference
population has one completed K-Means run and three resource-gated skips.
The populations and their metric samples are kept distinct throughout.

The Phase 7.2 run and its detailed evidence are in
[`phase72_controlled_20261202T190652Z`](../storage/artifacts/clustering_hdfs_v1/phase72_controlled_20261202T190652Z/),
the
[experiment report](./clustering_experiment_report.md), and the
[algorithm comparison](./clustering_algorithm_comparison.md). Verified
explanations are in the
[Phase 8.2 artifact root](../storage/artifacts/cluster_explainability_hdfs_v1/phase82_explainability_20261202T201137Z/)
and summarized in the
[explainability report](./cluster_explainability_report.md).

## Representations

The four approved Phase 6.5 candidates were each reduced to 100 components.
The structured-block weights below are the existing manifest settings, not
new variants:

| Representation | Original dimensions / nonzeros | Categorical weight | Numeric weight | Clustering input |
|---|---:|---:|---:|---:|
| TF-IDF reference | 14,068 / 5,118,864 | — | — | 100 components |
| TF-IDF + categorical | 14,109 / 6,318,864 | 0.25 | — | 100 components |
| TF-IDF + numeric | 14,072 / 6,318,864 | — | 0.125 | 100 components |
| Default combined | 14,113 / 7,518,864 | 0.25 | 0.125 | 100 components |

These are 300,000-row original sparse input shapes. Every shared fit used
the same ordered 2,000 source rows after SVD. Adding structured blocks
changes feature-space dimensions and the reduced distance geometry; the
resulting score differences do not by themselves identify a better
representation.

## Shared-subset metrics and operating profile

The following ranges aggregate the declared configurations across
representations. They are descriptive ranges, not rankings. DBSCAN/HDBSCAN
internal metrics exclude noise and can therefore describe different inlier
populations; high scores are not directly comparable to metrics calculated
on all rows.

| Algorithm | Clusters / noise | Silhouette range | Davies–Bouldin range | Calinski–Harabasz range | Fit time median / maximum |
|---|---|---:|---:|---:|---:|
| K-Means | 2–8; no noise | 0.237–0.751 | 0.865–2.208 | 382–1,286 | 0.098 / 0.194 s |
| MiniBatch K-Means | 2–8; no noise | 0.229–0.751 | 0.865–2.347 | 355–1,286 | 0.101 / 0.203 s |
| DBSCAN | 10–37; 0.35–16.25% noise | 0.704–1.000 | 0.0019–0.828 | 255–3.069e9 | 0.103 / 0.128 s |
| Agglomerative | 2–8; no noise | 0.185–0.750 | 0.855–2.296 | 186–1,271 | 0.253 / 0.304 s |
| HDBSCAN | 13–77; 0.25–13.4% noise | 0.839–0.992 | 0.121–0.741 | 589–1.313e5 | 0.381 / 0.560 s |

K-Means and MiniBatch K-Means produced no noise and generally larger
clusters; their minimum cluster sizes across runs were 95–962 and 95–966,
respectively. DBSCAN clusters ranged from 5–30 records at the minimum and
311–713 at the maximum. HDBSCAN minimum cluster sizes ranged from 5–27 and
maximum sizes from 120–314. Agglomerative minimum cluster sizes ranged
from 2–658 and maximum sizes from 312–1,771. These distributions show
fragmentation differences, not usefulness.

K-Means seed-pair ARI ranged from −0.084 to 1.000 (median 0.888);
MiniBatch K-Means ranged from 0.443 to 1.000 (median 0.907). These are
configuration-specific comparisons on the shared source rows. Exact
reference repeats for DBSCAN, Agglomerative, and HDBSCAN reproduced labels,
but do not test stability under different samples or parameter choices.

The four full SVD arrays were not copied into the experiment folders. A
shared input matrix was 2,000 × 100 float32 (800,000 bytes). Resource
preflight checked RAM and disk estimates, but peak process memory was not
measured; these estimates are not memory-safety guarantees. The completed
shared fits had as little as about 552 MiB available physical memory at
preflight. The full-reference seed-43 K-Means run and both full-reference
MiniBatch runs were skipped because available memory (about 654–657 MiB)
was below estimated work plus reserve (about 740 MiB). DBSCAN/HDBSCAN were
capped at 5,000 rows and Agglomerative at 2,000.

## Separate full-reference result

One TF-IDF-reference K-Means fit (`k=8`, seed 42) completed on the
300,000-row processed dataset in 27.635 seconds. It produced eight
clusters, with minimum/maximum/average sizes of 20,146 / 46,777 / 37,500.
Its metrics were evaluated on a deterministic 1,000-row metric sample:
silhouette 0.7201, Davies–Bouldin 1.0286, and Calinski–Harabasz 527.47.
These values describe that sampled evaluation of that single fit; they are
not directly compared with the shared 2,000-row runs and provide no
full-population seed-stability evidence.

## Explanation-derived statistical observations

Across the 139 shared explanation outputs, recurring dominant cluster
profile categories included block deletion, block reception, packet
response, and block allocation. Frequent dominant loggers included
`dfs.FSNamesystem`, `dfs.DataNode$PacketResponder`, and
`dfs.DataNode$DataXceiver`; INFO was dominant in most profile instances.
These totals count overlapping profile outputs, not unique rows.

Noise appeared in 66 shared density-based outputs. Its most frequent
dominant category profiles were block deletion and data transfer, and its
most frequent dominant loggers were `dfs.FSDataset` and
`dfs.FSNamesystem`. This identifies patterns in the configurations'
noise assignments; noise is not treated as an ordinary cluster or as a
confirmed anomaly.

In the separate full-reference K-Means explanation, several clusters had
strong dominant event-category/logger combinations (for example,
block-reception profiles associated with DataNode components and
block-storage-update profiles associated with the NameSystem). Such
regularities may be useful for operational browsing, but the profiles and
tokens are statistical summaries. Human review is required before assigning
operational meaning.

## Interpretation and limitations

The structured feature blocks alter the reduced distance geometry and
cluster assignments. Existing Phase 6.5 candidates retain the
TF-IDF-only reference, categorical and numeric ablations, and default
combined representation; no representation is selected as superior by
these scores. Explained variance across feature spaces is not clustering
quality evidence, and internal metric values across different
representations do not isolate the effect of feature blocks.

High conditional silhouette values and low Davies–Bouldin values in some
density configurations coincide with many small clusters and
configuration-dependent noise populations. Very high Calinski–Harabasz
values also occur in fragmented outputs. No single metric, cluster count,
or low noise ratio establishes meaningful structure. The experiment is
not an anomaly-detection evaluation; anomaly labels were not used.

## Verification

The complete ML-engine suite passed (146 tests); Ruff and mypy passed, and
Pylance reported no diagnostics in the changed Python modules or tests. All
140 explanation artifacts and the run manifest passed integrity checks.
The protected baseline comparison found all 3,341 recorded files unchanged,
including Phase 5/6 artifacts, Phase 7.2 outputs, the canonical processed
dataset, and the original HDFS log. Protected directory inventories had no
missing or additional files. Source-row alignment and identifier masking
were checked by the runner/verifiers and focused tests.
