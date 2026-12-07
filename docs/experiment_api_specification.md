# Experiment API Specification

## General contract

All experiment endpoints are under `/api/v1`. Responses are JSON. IDs are
UUIDs. The current backend is a local single-user API and does not yet provide
authentication or object ownership checks. Filesystem paths and raw artifact
payloads are never returned.

Request-validation errors use HTTP `422` and a safe body containing `code`,
`message`, and field/type errors. Application errors use `code` and
`message`. Database unavailability returns `503`. A missing experiment or
representation returns `404`; an unavailable result for a non-completed
experiment returns `409`. Unexpected ML details and server paths are logged
internally and not included in client responses.

## Health and representations

### `GET /api/v1/health`

Returns process liveness without requiring a database connection:

```json
{"status":"ok","service":"Log - Cluster API","version":"0.1.0"}
```

### `GET /api/v1/representations`
### `GET /api/v1/representations/{representation_id}`

The catalog contains only validated persisted Incremental PCA representations
from the PCA-specific artifact namespace; historical SVD artifacts are not
loaded into this catalog. `representation_id` must match the safe identifier
pattern `^[a-z0-9_]{1,64}$`. Each response contains `representation_id`,
`method`, `component_count`, source and reduced feature counts, row count,
explained-variance ratios, cumulative explained variance, processing duration,
`matrix_checksum`, and `artifact_manifest_checksum`. Invalid or unavailable
artifacts produce a safe `503` response.

## Experiment creation and listing

### `POST /api/v1/experiments`

Creates an experiment and returns `202 Accepted`. The optional
`Idempotency-Key` header accepts 1–128 alphanumeric, period, underscore,
colon, or hyphen characters.

Request fields:

| Field | Constraints |
|---|---|
| `algorithm` | `kmeans`, `minibatch_kmeans`, `dbscan`, `agglomerative`, or `hdbscan` |
| `representation_id` | Approved safe representation identifier |
| `component_count` | 1–500 at schema level; must equal the selected representation's component count |
| `sample_size` | 2–5,000 and no greater than available rows; Agglomerative is further capped at 2,000 |
| `sampling_seed`, `evaluation_seed` | Integers in `[0, 2**32 - 1]` |
| `parameters` | Algorithm-specific allowlisted configuration; extra keys are rejected |

Algorithm parameter constraints are defined by the typed request schemas and
the engine validator. K-Means and MiniBatch K-Means validate cluster counts
against the requested sample. DBSCAN/HDBSCAN enforce the engine's 5,000-row
limit and supported metric/input combinations. Agglomerative enforces its
2,000-row limit, dense representation requirement, and Ward/Euclidean
compatibility.

The response contains the experiment UUID, algorithm, representation,
validated configuration, seeds and component/sample counts, status and
timestamps, safe input/output artifact references and checksum, and safe
error fields. PCA metadata is retrieved from the validated representation
catalog; legacy SVD experiments remain identifiable as historical and are not
reported as PCA. The status may already be `running` or terminal by the time
the response is serialized because execution is scheduled immediately.

### `GET /api/v1/experiments`

Supports optional `algorithm`, `representation`, and `status` filters.
`status` is `queued`, `running`, `completed`, or `failed`. Pagination uses
`limit` (default 50, range 1–100) and `offset` (default 0, nonnegative).
Returns `items`, `total`, `limit`, and `offset`, ordered newest first with a
stable ID tie-breaker.

## Experiment results

### `GET /api/v1/experiments/{experiment_id}`

Returns experiment metadata and safe artifact references. Large arrays,
models, labels, and explanation files are not included.

### `GET /api/v1/experiments/{experiment_id}/status`

Returns ID, status, created/started/completed timestamps, duration, and safe
error code/summary.

### `GET /api/v1/experiments/{experiment_id}/metrics`

Returns bounded internal evaluation metrics and sample/cluster/noise
statistics. Silhouette, Davies–Bouldin, or Calinski–Harabasz values may be
`null` when the selected rows do not support a valid score. Noise label `-1`
is reported separately and excluded from internal cluster scores.

### `GET /api/v1/experiments/{experiment_id}/clusters`

Supports `limit` (default 50, range 1–100) and `offset` (default 0). Returns
paginated cluster-size summaries and total cluster/noise statistics. Noise
is represented separately with `cluster_id: -1` and `noise: true`; it is not
counted as a discovered cluster.

### `GET /api/v1/experiments/{experiment_id}/explanations`

Supports the same bounded `limit` and `offset`. Returns paginated cluster
profiles, text explanations, and masked representative records, plus a
separate noise summary and safe provenance metadata. Raw block IDs, job IDs,
IP identities, and artifact filesystem paths are not part of this response.

### `GET /api/v1/experiments/{experiment_id}/visualization`

Returns bounded PCA-based 2D coordinates for the fitted experiment sample,
the original record and cluster IDs, and the two displayed explained-variance
ratios. An optional `cluster_id` filters points without changing labels or
clustering. Noise label `-1` is returned unchanged for separate grey display.
The visualization projection is independent of the PCA representation used
for clustering.

Metrics, clusters, and explanations are available only after successful
completion and successful artifact-integrity verification.

## List of implemented routes

| Method | Path |
|---|---|
| GET | `/api/v1/health` |
| GET | `/api/v1/representations` |
| GET | `/api/v1/representations/{representation_id}` |
| POST | `/api/v1/experiments` |
| GET | `/api/v1/experiments` |
| GET | `/api/v1/experiments/{experiment_id}` |
| GET | `/api/v1/experiments/{experiment_id}/status` |
| GET | `/api/v1/experiments/{experiment_id}/metrics` |
| GET | `/api/v1/experiments/{experiment_id}/clusters` |
| GET | `/api/v1/experiments/{experiment_id}/explanations` |
| GET | `/api/v1/experiments/{experiment_id}/visualization` |
