# Clustering Evaluation Specification

## Scope and input contract

The reusable evaluation API is implemented in
[`evaluation.py`](../ml_engine/src/log_cluster/clustering/evaluation.py) and
exported by
[`log_cluster.clustering`](../ml_engine/src/log_cluster/clustering/__init__.py).
It consumes a dense, finite NumPy feature matrix and the integer cluster
labels produced for exactly those rows. Sparse matrices are rejected rather
than densified. Source-line numbers and anomaly labels are not metric inputs.

The API returns:

- Silhouette score, Davies-Bouldin index, and Calinski-Harabasz index.
- Cluster count and non-noise cluster-size mapping.
- Noise count and noise ratio.
- Minimum, maximum, and average non-noise cluster size.
- The exact input-relative positions included in metric calculations.
- Per-metric and overall evaluation duration.

Each metric has a numeric value or an explicit reason it could not be
calculated. Invalid shapes, non-integer labels, invalid negative labels,
non-finite features, invalid sample limits, and unsupported sparse inputs
raise explicit errors.

## Noise policy

Label `-1` is noise, never an ordinary cluster. Noise rows are excluded from
all three internal metrics and from cluster-size statistics. Noise count and
noise ratio use the full fitted label array as denominator. If no non-noise
rows remain, or fewer than two non-noise clusters are present, metric values
are null with a reason. The same applies if a bounded metric sample cannot
contain a valid multi-cluster sample.

This policy is applied consistently to DBSCAN and HDBSCAN outputs. The
evaluation API also excludes `-1` if another estimator supplies it.

## Deterministic bounded sampling

When all non-noise input rows fit within `max_samples`, every such row is
used. Otherwise, a NumPy `default_rng(random_state)` stratified sample is
selected with at least one row per cluster and proportional allocation of
remaining sample slots. All three metrics use the same selected positions.
The positions are returned and persisted by the experiment runner; they
index the experiment's fit input and can be mapped to source lines through
the persisted row map.

For the 2,000-row comparison, the metric cap is 2,000, so no additional
sample is drawn. The optional full-reference experiment caps internal metric
calculations at 1,000 non-noise rows. This bounds silhouette's pairwise work;
the sampled internal metrics describe that deterministic metric subset, not
the full dataset.

## Stability and repeatability

`compare_clustering_stability()` computes Adjusted Rand Index between two
integer label arrays fitted on identical ordered rows. K-Means and
MiniBatch K-Means experiments use seeds 42 and 43; their cross-seed ARI is
recorded as sample/configuration-specific stability evidence. It is not a
quality score and is not generalized to other samples or configurations.

The chosen reference/default configurations for DBSCAN, Agglomerative, and
HDBSCAN are repeated once with the same configuration. Their label identity
and ARI are recorded as deterministic repeatability checks, not stochastic
stability. Other deterministic configurations are run once and explicitly
marked as not having a repeatability measurement.

## Persistence and provenance

Each successful run is persisted independently beneath the new
`storage/artifacts/clustering_hdfs_v1/phase72_controlled_<UTC timestamp>/`
root. The existing clustering artifact stores its fitted estimator, labels,
and source-line mapping. The experiment envelope adds:

- Algorithm/configuration, seed, and parameter basis.
- Representation name, SVD component count, artifact path, SVD-manifest
  checksum, full score-array content checksum, and full source-map checksum.
- Fit-row positions and metric-row positions, each stored and checksummed.
- Metric values/reasons, cluster/noise statistics, fit/evaluation durations,
  repeatability data, and resource preflight estimates.
- A manifest covering the experiment metadata, sample-index files, and
  nested clustering manifest.

The matrix checksum in the clustering model identifies the exact matrix
passed to that fit (the selected subset for cross-algorithm experiments).
The representation's full persisted score-array checksum is recorded
separately. Existing Phase 5/6 artifact roots are not write destinations.

## Resource controls and limitations

Before each fit the runner estimates dense input, output/model, pairwise
algorithm, and metric-sampling storage. It queries available physical RAM
with Windows `GlobalMemoryStatusEx` and available output-drive space. Runs
are refused when those measurements are unavailable or estimated working
bytes plus the configured 256 MiB reserve exceed the current available RAM;
output estimates must also leave a 100 MiB disk reserve. DBSCAN/HDBSCAN
remain subject to the clustering engine's 5,000-row and 256,000,000-byte
pairwise admission gates. Agglomerative remains capped at 2,000 rows.

These are preflight estimates, not measured peak memory or guarantees of
memory safety. The runner records that peak process memory was not measured.
It is a Windows-specific experiment runner; an unavailable platform-specific
preflight causes a recorded resource skip rather than an unbounded run.

## Public functions

```python
from log_cluster.clustering import (
    cluster_summary,
    compare_clustering_stability,
    evaluate_clustering,
)

evaluation = evaluate_clustering(scores, labels, random_state=42, max_samples=2_000)
summary = cluster_summary(labels)
agreement = compare_clustering_stability(first_run_labels, second_run_labels)
```

See the
[clustering engine specification](./clustering_engine_specification.md)
for supported estimator inputs and estimator-specific safeguards.
