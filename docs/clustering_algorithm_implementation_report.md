# Phase 7.1 Clustering Algorithm Implementation Report

## Implemented

Added a modular, estimator-independent clustering layer in
[`ml_engine/src/log_cluster/clustering/`](../ml_engine/src/log_cluster/clustering/):

- `engine.py` provides immutable configs and fitting/validation for
  scikit-learn K-Means, MiniBatch K-Means, DBSCAN, Agglomerative Clustering,
  and scikit-learn HDBSCAN.
- `artifacts.py` persists models, integer labels, source-row maps, metadata,
  and checksummed manifests; it verifies before loading and protects Phase 5
  and Phase 6 artifact roots from write destinations.
- `__init__.py` exports the public API.
- `ml_engine/tests/test_clustering.py` exercises supported operations using
  small synthetic dense and sparse fixtures.

No dependency was added. Runtime inspection showed `hdbscan` (the separate
package) is absent but `sklearn.cluster.HDBSCAN` is available under the
project's pinned scikit-learn 1.9.1, so that implementation is used. It
supports the engine's declared dense/CSR inputs and does not claim
prediction support.

## Algorithm behavior and limits

| Algorithm | Implemented operations | Input/resource behavior |
|---|---|---|
| K-Means | Fit, labels, cluster sizes, deterministic repeat with explicit seed, prediction | Dense NumPy or canonical CSR. Explicit cluster count, seed, init, `n_init`, `max_iter`, and tolerance. |
| MiniBatch K-Means | Fit, labels, cluster sizes, explicit seed, prediction | Dense NumPy or canonical CSR. Explicit batch size and iteration controls. Appropriate for larger in-memory input; no streaming `partial_fit` API is introduced. |
| DBSCAN | Fit, labels, cluster/noise counts | Dense or supported-metric CSR. Hard 5,000-sample and 256 MB pairwise-estimate gates. `-1` is noise; unseen-row prediction is unsupported. |
| Agglomerative | Fit, labels, cluster sizes | Dense only. Hard 2,000-sample and 256 MB pairwise-estimate gates. Ward linkage requires Euclidean metric; unseen-row prediction is unsupported. |
| HDBSCAN | Fit, labels, cluster/noise counts | Dense or supported-metric CSR. Hard 5,000-sample and 256 MB pairwise-estimate gates. No prediction operation is claimed. |

The resource estimate is a guardrail, not measured process memory or a
proven upper bound. DBSCAN/HDBSCAN neighborhood behavior and
Agglomerative's computational cost remain data-dependent. The algorithms
must not be dispatched to unrestricted full-dataset runs by this API.
Agglomerative clustering is intentionally kept to very small samples.

All inputs are checked for dimensions, numerical type, finite values, and
canonical CSR structure. The source-row map is separately validated,
copied, persisted, and checked; it is never passed to an estimator. There
is no anomaly-label input parameter. The engine never densifies a full or
multi-row sparse input. The pinned scikit-learn K-Means implementations do
convert selected single-row centroid vectors during sparse initialization;
a focused test enforces the one-row bound. DBSCAN and HDBSCAN tests observe
no `.toarray()` calls. Agglomerative explicitly rejects CSR because the
installed scikit-learn implementation requires dense data.

## Persistence and integrity

Artifacts use the established checksummed-manifest convention under the
new-only default
[`clustering_hdfs_v1`](../storage/artifacts/clustering_hdfs_v1/) root.
Persistence refuses overwrite and blocks destinations inside the Phase 5
and Phase 6 artifact roots. The synthetic tests verify model/labels reload,
prediction where supported, exact source-row mapping, manifest integrity,
tamper detection, and the protected-path guard. No real HDFS clustering
output was generated.

Input metadata includes the content SHA-256, representation identifier,
optional original artifact/manifest reference, sample/feature counts,
random seed when supported, configuration, execution duration, runtime
versions, cluster/noise counts, prediction capability, label artifact
hashes, and source-row mapping identity.

## Verification

| Check | Result |
|---|---|
| Focused clustering tests | 26 passed |
| Complete ML-engine test suite | 127 passed |
| Ruff | Passed |
| mypy | Passed |
| Phase 5.3 / 5.4 artifact checks | Verified and unchanged |
| Phase 6.2 / 6.3 / 6.4 artifact checks | Verified and unchanged |
| Canonical processed dataset checksum | Unchanged |
| Original HDFS log | Unchanged |
| Source-row alignment | Preserved by row-count/value mapping tests |
| Anomaly labels in construction or clustering | Not accepted or used |
| Full-scale clustering / quality comparison | Not run |

The test suite uses only small synthetic inputs. Full-scale resource
behavior, clustering metrics, suitable density thresholds, cluster counts,
and downstream usefulness are intentionally unresolved for a later phase.
