# Backend and ML Engine Integration

## Scope and boundaries

The backend exposes a local, single-user API over the existing independent
`log_cluster` ML engine. FastAPI does not implement clustering algorithms. It
uses the engine's public representation loader, `fit_clustering()`,
`validate_clustering_config()`, `evaluate_clustering()`, resource preflight,
experiment artifact persistence/verifiers, and
`ClusterExplanationAccumulator`. The existing offline Phase 5–8 inputs and
outputs are read-only.

The `RepresentationRegistry` prefers the complete, validated four-source
Incremental PCA catalog from the `pca_hdfs_v1` production namespace. A partial
catalog is not approved. Until the complete production PCA catalog is
available, it serves the separately verified four-source legacy Truncated SVD
catalog, reporting its method and stored metrics as SVD. PCA benchmark
artifacts under `benchmarks/` are not part of production discovery. Invalid
PCA artifacts fail validation rather than triggering the SVD fallback. Scores
and source-line mappings are loaded as read-only memory maps; API responses
include safe representation identifiers, shapes, explained-variance metadata,
and processing duration, not filesystem paths. A representation must pass
integrity verification before an experiment starts; the requested component
count must match its actual count.

## Experiment lifecycle

`ExperimentService` validates requests, obtains a resource preflight, writes
the initial metadata row in a short SQLite transaction, and schedules work
on a single-worker `ThreadPoolExecutor`. The CPU-bound clustering,
evaluation, explanation, and artifact-writing work runs on that worker rather
than blocking the FastAPI event loop. Async request handlers offload service
calls with `asyncio.to_thread`; synchronous FastAPI handlers use FastAPI's
worker thread pool.

State transitions are `queued` → `running` → `completed` or `failed`.
Metadata is committed at lifecycle boundaries in short sessions. One
service instance accepts at most eight queued/running experiments, while
executing one at a time. An optional idempotency key reuses an identical
request and returns a conflict if reused with a different payload.

Experiment output is staged and atomically published under
`storage/artifacts/api_experiments_hdfs_v1/{experiment UUID}/`. The service
rejects an output root that overlaps source data, processed data, or Phase
5–8 artifact roots; it forms child paths only from parsed UUIDs. An API
manifest covers the experiment and explanation manifests, and nested ML
engine verifiers check their own files and provenance. The database stores
configuration, timestamps, status, bounded metrics, safe errors, checksums,
and artifact references only. Models, labels, source mappings, and explanation
payloads remain filesystem artifacts.

The explanation source verifies and reads the canonical processed dataset and
the existing aligned TF-IDF artifacts. Explanations are generated after
clustering using the existing accumulator. Source-row mappings are provenance,
never model features. The engine receives no anomaly labels. The explanation
engine masks recognized block IDs, job IDs, and IP addresses; the API does not
expose trusted artifact filesystem paths.

## Validation and safeguards

- The API accepts only the five engine-supported algorithms and validated,
  allowlisted parameters.
- Samples are between 2 rows and the available representation row count, with
  an API maximum of 5,000.
- DBSCAN and HDBSCAN retain the engine's 5,000-row cap and pairwise-resource
  gate; Agglomerative retains its 2,000-row cap and dense-input requirement.
- Feature matrices are the selected representation's score rows (PCA when
  the complete production catalog is available, otherwise verified legacy
  SVD); source line numbers are carried separately as provenance.
- PCA scores are generated from sparse input in dense batches. The persisted
  representation retains the input row order, and all five supported
  clustering algorithms receive those same PCA-transformed features.
- The bounded PCA cluster visualization uses a separate 2D projection and
  existing labels; it cannot change the clustering input or assignments. It
  is unavailable for legacy SVD experiments.
- Deterministic sample selection, metric evaluation, and persisted source-row
  alignment reuse the existing ML engine interfaces.
- The output root and artifact ID are validated independently of request
  data. No request parameter accepts an arbitrary artifact path.
- Failures are logged internally. API responses use stable safe error codes
  and summaries; traceback, file paths, and underlying exception details are
  not returned to clients.

## Local execution and restart behavior

This implementation intentionally uses SQLite and an in-process executor.
It requires one backend process and one local user; it is not a distributed
queue, does not coordinate concurrency across multiple server processes,
and does not provide durable execution, cancellation, or automatic retries.
SQLite serializes writers, so metadata transactions are kept short.

On shutdown, queued jobs are marked failed and pending futures are cancelled
where possible. Running thread work cannot be forcibly interrupted safely.
On the next startup, any experiment still recorded as `queued` or `running`
is marked failed with `backend_restarted`; its work is not resumed. A
completed experiment remains available as long as its metadata and verified
artifact directory remain intact. Use a single Uvicorn worker for this local
execution model.

This is a deliberate bounded development strategy, not a production worker
architecture. A future deployment requiring multi-process coordination,
durable retries, or cancellation needs a separately designed job system; no
Redis, Celery, or additional database is part of this phase.
