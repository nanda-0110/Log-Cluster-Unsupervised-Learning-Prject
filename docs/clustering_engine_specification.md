# Clustering Engine Specification

## Scope and package boundary

The Phase 7.1 clustering engine is an independent Python package module under
[`log_cluster.clustering`](../ml_engine/src/log_cluster/clustering/). It has
no FastAPI or frontend dependencies and does not run HDFS-scale experiments.
The common entry point is `fit_clustering(matrix, config, ...)`; the
algorithm-specific immutable configs and fitted result are exported from the
package. `validate_clustering_config()` exposes sample- and algorithm-aware
configuration validation.

The API accepts a dense two-dimensional `numpy.ndarray` or canonical,
finite `scipy.sparse.csr_matrix`. It requires an integer source-row mapping
with one unique positive value per row. The row map is copied and retained
as provenance only; there is no argument for labels and the source mapping
is never passed to an estimator. Empty dimensions, fewer than two rows,
non-numeric or complex input, non-finite values, noncanonical CSR, invalid
source mappings, and incompatible configurations fail explicitly.

The engine never converts the full sparse input to dense. In the pinned
scikit-learn implementation, sparse K-Means and MiniBatch K-Means
initialization convert selected single-row centroid candidates to dense
vectors; the engine's tests assert that those estimator conversions never
span more than one CSR row. This is a bounded library-internal operation,
not conversion of a batch or the input matrix. DBSCAN and HDBSCAN CSR tests
observe no `.toarray()` calls. In particular,
Agglomerative Clustering currently requires dense input in the pinned
scikit-learn version; a CSR input is rejected rather than implicitly
materialized. SVD component arrays are ordinary dense NumPy inputs and can
be fitted through the same interface.

## Common model operations

`fit_clustering()` returns a `ClusteringModel` with:

- `labels`: one integer label per row, retaining input row order.
- `cluster_info`: actual cluster count and sizes plus `noise_count`; label
  `-1` is excluded from cluster counts and counted as noise.
- `metadata`: structured configuration, input identity, source mapping
  identity, cluster statistics, runtime, duration, and capability details.
- `predict(matrix)`: available for K-Means and MiniBatch K-Means. For
  DBSCAN, Agglomerative, and HDBSCAN it raises `NotImplementedError`, not a
  fabricated prediction.

Estimators with a random seed use the configured integer seed. DBSCAN,
Agglomerative, and HDBSCAN do not expose a random seed in the supported
scikit-learn API; their deterministic settings and runtime/library versions
are recorded, but no cross-version numerical identity is promised.

## Algorithm capabilities

| Algorithm | Sparse CSR | Dense | Prediction | Resource restriction |
|---|---|---|---|---|
| K-Means | Yes | Yes | Yes | Cluster count must be 2..sample count; seed and initialization are explicit. |
| MiniBatch K-Means | Yes | Yes | Yes | Cluster count, batch size, seed, initialization, and iteration controls are explicit. |
| DBSCAN | Yes, for supported sparse metrics | Yes | No | Maximum 5,000 samples and 256,000,000-byte dense-pairwise estimate. |
| Agglomerative | No | Yes | No | Maximum 2,000 samples and 256,000,000-byte dense-pairwise estimate. |
| HDBSCAN | Yes, for supported sparse metrics | Yes | No | Maximum 5,000 samples and 256,000,000-byte dense-pairwise estimate. |

Supported DBSCAN/HDBSCAN metrics are limited to validated standard
distances. Sparse inputs permit only metrics confirmed compatible by the
installed scikit-learn implementation. Ward linkage is accepted only with
Euclidean distance. Other invalid metric/linkage combinations are rejected
before fitting.

The sample and pairwise thresholds are hard gates in the implementation.
The pairwise byte figure is a conservative dimensional estimate used for
admission control; it is **not** a measured peak allocation or upper bound
on total runtime memory. Algorithms can use additional data structures and
working memory. No process-level memory profile or memory-safety claim is
provided. The caller must pass an already bounded sample to DBSCAN,
Agglomerative, and HDBSCAN.

Agglomerative clustering can be computationally expensive even below the
sample cap. Its implementation computes a full tree on the accepted sample;
it must remain a small-sample diagnostic and must not be used as an
unrestricted 300,000-row operation.

## Configuration and example

Configuration dataclasses:

- `KMeansConfig`: cluster count, integer `random_state`, initialization
  (`k-means++` or `random`), `n_init`, maximum iterations, and tolerance.
- `MiniBatchKMeansConfig`: the K-Means settings plus batch size and
  no-improvement limit.
- `DBSCANConfig`: positive epsilon, minimum samples, and explicit metric.
- `AgglomerativeConfig`: cluster count, linkage, and explicit metric.
- `HDBSCANConfig`: minimum cluster size/samples, metric, and selection
  method.

Example:

```python
import numpy as np

from log_cluster.clustering import KMeansConfig, fit_clustering

scores = np.array([[0.0, 0.1], [0.1, 0.0], [5.0, 5.1], [5.1, 5.0]])
source_rows = np.array([14, 28, 42, 56], dtype=np.int64)
result = fit_clustering(
    scores,
    KMeansConfig(n_clusters=2, random_state=42, n_init=10),
    source_line_numbers=source_rows,
    input_representation="example_svd_100",
    input_artifact_reference={
        "artifact_path": "trusted/input/reference",
        "artifact_manifest_sha256": "recorded-manifest-checksum",
    },
)
```

In normal use the caller supplies the actual input artifact path/checksum.
The engine computes and records an input content checksum for dense arrays or
CSR contents whether or not an external artifact reference is supplied.
Source-row identifiers should not be appended to `scores`.

## Persistence

`persist_clustering_result(result, artifact_dir)` writes to a new directory
and refuses to overwrite an existing directory. It also refuses destinations
inside the protected Phase 5 and Phase 6 artifact roots. The default
destination root is
[`storage/artifacts/clustering_hdfs_v1`](../storage/artifacts/clustering_hdfs_v1/);
this phase's tests write only into temporary directories and do not create
full-scale clustering artifacts.

Each persisted result contains:

```text
cluster_model.joblib
cluster_labels.npy
source_line_numbers.npy
metadata.json
artifact_manifest.json
```

Metadata records algorithm/configuration/seed, input representation and
content checksum, external input artifact reference, sample and feature
counts, actual cluster/noise statistics, execution duration/runtime,
prediction support, label-file identity, source-row mapping checksum, and
the explicit exclusions for anomaly labels and source row IDs. Input
references accept only artifact/checksum identity fields; arbitrary payloads
such as label arrays are rejected. The manifest
hashes the model, labels, source map, and metadata. The verifier checks the
manifest, output dimensions/content hashes, label statistics, source-map
alignment identity, and metadata exclusions. `load_clustering_artifact()`
verifies first and then loads the joblib model; as with the SVD code, only
load artifacts from trusted locations.

Large arrays are stored as files and never placed in SQLite. There is no
database, API, or frontend integration.

## HDBSCAN availability

The project already pins scikit-learn 1.9.1, whose `sklearn.cluster.HDBSCAN`
implementation was present and exercised with both dense and CSR fixtures.
The separate `hdbscan` Python package was not installed and is unnecessary
for this foundation. No dependency was added. HDBSCAN does not expose
prediction in the configured use and is not reported as prediction-capable.
