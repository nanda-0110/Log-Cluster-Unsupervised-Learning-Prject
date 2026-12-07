# Controlled Clustering Algorithm Comparison

## Summary

This comparison uses only the 139 persisted 2,000-row shared-subset runs in
[`phase72_controlled_20261202T190652Z`](../storage/artifacts/clustering_hdfs_v1/phase72_controlled_20261202T190652Z/),
across the four existing 100-component Phase 6.5 representations. The
separate full-reference K-Means result is excluded because it used a
different row population and metric sample. This is descriptive evidence
from a bounded initial comparison, not a ranking or winner selection.

## Observed algorithm trade-offs

| Algorithm | Shared-subset fit time, median (max) | Cluster/noise observations | Internal metric ranges across configurations | Stability / repeatability | Practical limits in this run |
|---|---:|---|---|---|---|
| K-Means | 0.098 s (0.194 s) | 2–8 clusters; no noise; smallest cluster 95–962 | Silhouette 0.237–0.751; Davies–Bouldin 0.865–2.208; Calinski–Harabasz 382–1,286 | Seed-pair ARI −0.084–1.000, median 0.888 | Prediction supported by the engine; one 300,000-row TF-IDF run completed, but its paired seed was resource-skipped. |
| MiniBatch K-Means | 0.101 s (0.203 s) | 2–8 clusters; no noise; smallest cluster 95–966 | Silhouette 0.229–0.751; Davies–Bouldin 0.865–2.347; Calinski–Harabasz 355–1,286 | Seed-pair ARI 0.443–1.000, median 0.907 | Prediction supported; all full-reference runs were resource-skipped, so large-scale behavior was not established. |
| DBSCAN | 0.103 s (0.128 s) | 10–37 non-noise clusters; 0.35–16.25% noise; smallest cluster 5–30 | Silhouette 0.704–1.000; Davies–Bouldin 0.0019–0.828; Calinski–Harabasz 255–3.069e9 | TF-IDF reference exact-repeat pair had identical labels; no cross-seed stability test | Conditional metrics exclude noise and use different inlier populations by configuration; engine limits it to 5,000 rows and estimated pairwise admission. |
| Agglomerative | 0.252 s (0.304 s) | 2–8 clusters; no noise; smallest cluster 2–658 | Silhouette 0.185–0.750; Davies–Bouldin 0.855–2.296; Calinski–Harabasz 186–1,271 | TF-IDF reference exact-repeat pair had identical labels; no cross-seed stability test | Fixed cluster count; dense input and 2,000-row cap; computational and memory costs limit scale. |
| HDBSCAN | 0.370 s (0.560 s) | 13–77 clusters; 0.25–13.4% noise; smallest cluster 5–27 | Silhouette 0.839–0.992; Davies–Bouldin 0.121–0.741; Calinski–Harabasz 589–1.313e5 | TF-IDF reference exact-repeat pair had identical labels; no cross-seed stability test | Noise-excluded metrics vary in their evaluated inlier populations; engine limit is 5,000 rows. No prediction operation is claimed. |

The internal metric ranges span representations and declared parameter
configurations. In particular, DBSCAN/HDBSCAN scores are calculated after
excluding noise and therefore may describe different sets of rows; they
must not be treated as directly equivalent to scores using all 2,000 rows.
Across the four feature spaces, the same source rows were used, but the
distance geometry changes. Metric values from distinct feature spaces
remain descriptive and do not establish which representation clusters
better.

Very high Calinski–Harabasz values (up to 3.069e9) coincided with
density-based configurations producing many small clusters. Small
Davies–Bouldin or high silhouette values in these runs do not by themselves
establish meaningful groups. A low noise ratio or high cluster count is
also not evidence of quality.

## Representation observations

The detailed representation-by-algorithm metric summaries are in the
[experiment report](./clustering_experiment_report.md). Within the
K-Means variants, median silhouette values ranged from 0.5496–0.6011 for
K-Means and 0.5581–0.5873 for MiniBatch K-Means across the four
representations and configured `k` values. Those ranges are configuration
aggregates, not representation rankings. DBSCAN and HDBSCAN showed
representation-dependent noise and cluster counts, including HDBSCAN
producing 32–77 clusters for the default combined and numeric
representations versus 13–43 for reference and categorical representations.
These differences describe how the existing structured features changed
the 100-dimensional distance neighborhoods; they do not establish more
useful clusters.

The required TF-IDF-only baseline remains necessary for later controlled
comparisons. The categorical, numeric, and default combined candidates
remain useful ablations because they isolate the existing feature blocks.
No candidate is selected as superior from these internal scores.

## Stability and repeatability interpretation

Seed comparisons cover K-Means and MiniBatch K-Means at `k={2,5,8}` for
each representation using seeds 42 and 43. The pooled ARI ranges are broad,
especially for K-Means, so a single seed cannot be treated as evidence of
stability. Some configurations agree strongly; others do not. This
variation is evidence only for these exact sample/configuration/seed
pairs.

DBSCAN, Agglomerative, and HDBSCAN were each repeated with the same
reference configuration and produced identical labels. Exact repeats test
repeatability in this environment, not stability under sample changes,
parameter perturbations, or alternate implementations.

## Verified observations versus recommendations

**Verified observations**

- All 139 shared-subset runs used exactly the same 2,000 source rows and
  100-component inputs for each representation.
- No shared-subset configuration failed; all metric values were
  calculable. Three full-reference configurations were skipped by
  resource preflight, and no algorithm-level error was recorded.
- Runtime and artifact sizes were small for these 2,000-row experiments,
  but peak memory was not measured.
- The single full-reference K-Means run is a separate observation and
  provides no cross-algorithm or stability comparison.

**Recommendations**

- Retain K-Means and MiniBatch K-Means as scalable-baseline candidates,
  but do not infer full-scale MiniBatch behavior from the shared sample or
  claim K-Means seed stability from the incomplete full-scale pair.
- Keep density-based algorithms restricted to their documented sample and
  resource limits. Review their noise-excluded metric populations and
  cluster-size distributions together rather than ranking by a single
  internal score.
- Keep Agglomerative as a small-sample comparator, not a large-population
  candidate.
- Preserve the TF-IDF reference and the three selected feature-block
  candidates for any later, separately authorized validation. Do not
  discard a representation based on this experiment's internal metrics.
- No winner, best parameter set, anomaly detector, or downstream cluster
  interpretation is selected here. The next phase must define its own
  label-free validation questions and must not treat anomaly labels as
  unsupervised evidence.

No explainability, API, or frontend implementation is included.
