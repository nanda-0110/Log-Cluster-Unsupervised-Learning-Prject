# REST API Design

## 1. API Principles

The API is versioned under `/api/v1`. FastAPI Pydantic models define request/response schemas. JSON is the default format, multipart is used for uploads, and artifacts use range or streaming download. All protected endpoints require an authenticated session or bearer access token.

Long-running operations return `202 Accepted` with a durable job resource. A reusable job-processing interface accepts a typed job request and exposes execution, progress reporting, cancellation, and terminal outcome; it may execute bounded work inline or delegate long-running ML work to Celery/Redis. PostgreSQL is the source of truth for job status and progress. Owners can poll status or subscribe through WebSocket/SSE in a later infrastructure phase. IDs are UUIDs. Pagination uses cursor or bounded offset parameters with server-enforced maximum page sizes; APIs never return complete cluster assignments, sparse matrices, or unbounded record sets by default.

## 2. Authentication

| Method | Endpoint | Purpose | Request | Response | Auth |
|---|---|---|---|---|---|
| POST | `/api/v1/auth/register` | Create account | email, display_name, password | created user summary, 201 | No |
| POST | `/api/v1/auth/login` | Authenticate | email, password | access token, refresh strategy, user summary | No |
| POST | `/api/v1/auth/refresh` | Rotate session | refresh token/cookie | new access token | Refresh credential |
| POST | `/api/v1/auth/logout` | End session | optional refresh identifier | success | Yes |
| GET | `/api/v1/auth/me` | Current user | none | user summary | Yes |

## 3. User Management

| Method | Endpoint | Purpose | Request | Response | Auth |
|---|---|---|---|---|---|
| GET | `/api/v1/users/me` | Read profile | none | profile | Yes |
| PATCH | `/api/v1/users/me` | Update profile | display_name, preferences | profile | Yes |
| PATCH | `/api/v1/users/me/password` | Change password | current_password, new_password | success | Yes |
| GET | `/api/v1/users` | Admin list | pagination/query | users | Admin |
| PATCH | `/api/v1/users/{user_id}` | Admin status/role update | role, is_active | user summary | Admin |

## 4. Dataset Management and Upload

| Method | Endpoint | Purpose | Request | Response | Auth |
|---|---|---|---|---|---|
| POST | `/api/v1/datasets/upload` | Upload HDFS v1 log file | multipart file, name, description | dataset summary and HDFS validation job ID | Yes |
| POST | `/api/v1/datasets/upload-session` | Start resumable HDFS v1 upload | name, byte_size, content_type | upload session and instructions | Yes |
| PUT | `/api/v1/datasets/upload-session/{id}/part` | Send bounded upload part | binary part, offset/checksum | accepted part | Yes |
| POST | `/api/v1/datasets/upload-session/{id}/complete` | Finalize upload | part checksums | dataset summary/job ID | Yes |
| GET | `/api/v1/datasets` | List datasets | status, search, pagination | dataset summaries | Yes |
| GET | `/api/v1/datasets/{dataset_id}` | Dataset detail | none | metadata, validation state, counts | Owner |
| GET | `/api/v1/datasets/{dataset_id}/preview` | Original line preview | start, limit | bounded original lines and line numbers | Owner |
| DELETE | `/api/v1/datasets/{dataset_id}` | Archive dataset | optional reason | archived status | Owner/admin |

Only HDFS v1 is supported. Uploads are rejected unless HDFS v1 format validation succeeds, or when encoding is unsupported, the file has zero records, size exceeds configured bounds, checksum conflicts, or multipart metadata is invalid. The HDFS parser may sit behind an extensible interface, but no generic multi-dataset ingestion API is defined.

## 5. Preprocessing

| Method | Endpoint | Purpose | Request | Response | Auth |
|---|---|---|---|---|---|
| POST | `/api/v1/datasets/{dataset_id}/preprocess` | Start preprocessing | parser profile, normalization, masking, sample size/strategy, seed | job summary | Owner |
| GET | `/api/v1/datasets/{dataset_id}/preprocess` | Preprocessing history | pagination | job summaries | Owner |
| GET | `/api/v1/jobs/{job_id}` | Poll durable job status | none | status, phase, bounded progress, attempt/max_attempts, result reference, sanitized error | Owner |
| GET | `/api/v1/jobs/{job_id}/logs` | Read bounded worker log | cursor, limit | progress events | Owner |
| POST | `/api/v1/jobs/{job_id}/retry` | Retry eligible failed job | optional retry reason | new attempt/status or conflict if not retryable | Owner |
| POST | `/api/v1/jobs/{job_id}/cancel` | Request cancellation | optional reason | cancellation state | Owner |

Jobs use stable states (`queued`, `running`, `succeeded`, `failed`, `cancelled`) and named phases. Workers persist progress and attempt changes to PostgreSQL. Transient failures may be retried only within the configured maximum; permanent failures and exhausted retries remain failed with an error code and sanitized message. Retries must be idempotent or resume from a recorded checkpoint; partial artifacts are not exposed as successful results.

## 6. Clustering Experiments

| Method | Endpoint | Purpose | Request | Response | Auth |
|---|---|---|---|---|---|
| POST | `/api/v1/experiments` | Create/run experiment | HDFS dataset_id, name, sample size (maximum 300,000 initially), deterministic reservoir strategy, fixed seed, preprocessing, vectorizer, PCA representation/component count, algorithm config | experiment summary/job ID, 202 | Owner |
| GET | `/api/v1/experiments` | Experiment history | dataset_id, status, pagination | experiment summaries | Yes |
| GET | `/api/v1/experiments/{experiment_id}` | Experiment detail | none | immutable config, status, metrics, artifact links | Owner |
| GET | `/api/v1/experiments/{experiment_id}/visualization` | Bounded PCA cluster plot coordinates | point limit, optional cluster filter | PCA coordinates, original cluster IDs, explained variance | Owner |
| POST | `/api/v1/experiments/compare` | Compare experiments | experiment IDs, metric names | comparison summary | Owner |
| DELETE | `/api/v1/experiments/{experiment_id}` | Archive experiment | optional reason | archived status | Owner |

## 7. Pattern and Cluster Exploration

| Method | Endpoint | Purpose | Request | Response | Auth |
|---|---|---|---|---|---|
| GET | `/api/v1/experiments/{experiment_id}/clusters` | List cluster summaries | page, sort, noise filter | cluster records | Owner |
| GET | `/api/v1/experiments/{experiment_id}/clusters/{cluster_id}` | Cluster detail | none | size, terms, explanation, temporal summary, representative links | Owner |
| GET | `/api/v1/experiments/{experiment_id}/clusters/{cluster_id}/records` | Representative or assigned records | representative_only, page, bounded size | bounded original/normalized records and original line numbers/timestamps | Owner |
| GET | `/api/v1/experiments/{experiment_id}/patterns` | Pattern list | cluster_id, support threshold, pagination | patterns and support/confidence | Owner |
| GET | `/api/v1/experiments/{experiment_id}/patterns/{pattern_id}` | Pattern detail | none | template, examples, frequency | Owner |
| POST | `/api/v1/experiments/{experiment_id}/patterns/export` | Export patterns | format CSV/JSON/HTML, filters | export job/artifact link | Owner |

## 8. Anomaly and Rare-Pattern Investigation

| Method | Endpoint | Purpose | Request | Response | Auth |
|---|---|---|---|---|---|
| GET | `/api/v1/experiments/{experiment_id}/anomalies` | Ranked noise/rare candidates | score method, threshold, page | ranked records/clusters | Owner |
| GET | `/api/v1/experiments/{experiment_id}/anomalies/{record_id}` | Record investigation | none | original text, normalized text, cluster, optional algorithm-supported distance | Owner |
| POST | `/api/v1/experiments/{experiment_id}/anomaly-labels/import` | Import optional external labels | labeled artifact, mapping | import summary | Owner |
| GET | `/api/v1/experiments/{experiment_id}/anomaly-evaluation` | Post-clustering comparison | metric selection | contingency table/ARI/NMI | Owner |

External labels are intentionally isolated and excluded from experiment feature configuration.

Temporal responses identify whether statistics describe the deterministic sample or a full-source scan. Sample-based counts must not be presented as full-dataset counts.

## 9. Temporal Analytics

| Method | Endpoint | Purpose | Request | Response | Auth |
|---|---|---|---|---|---|
| GET | `/api/v1/experiments/{experiment_id}/temporal` | Time-series cluster volumes | resolution, from, to, cluster IDs | binned counts | Owner |
| GET | `/api/v1/experiments/{experiment_id}/temporal/bursts` | Detect unusual bursts | resolution, threshold | burst summaries | Owner |
| GET | `/api/v1/experiments/{experiment_id}/temporal/transitions` | Pattern transitions | resolution, cluster pair filters | transition counts | Owner |

## 10. Semantic Search

| Method | Endpoint | Purpose | Request | Response | Auth |
|---|---|---|---|---|---|
| POST | `/api/v1/experiments/{experiment_id}/search` | Search normalized or representative messages | text/query embedding mode, filters, limit | ranked records/patterns | Owner |
| GET | `/api/v1/experiments/{experiment_id}/search/history` | User search history | pagination | bounded queries/results metadata | Owner |

The baseline semantic search uses TF-IDF cosine similarity over fitted features and is not a generative AI search.

## 11. AI Insights and Reports

| Method | Endpoint | Purpose | Request | Response | Auth |
|---|---|---|---|---|---|
| POST | `/api/v1/experiments/{experiment_id}/insights` | Request analytical insight | insight scope, selected clusters | asynchronous insight job | Owner |
| GET | `/api/v1/insights/{insight_id}` | Insight status/result | none | factual summary and source references | Owner |
| POST | `/api/v1/experiments/{experiment_id}/reports` | Generate report | title, sections, format, filters | report summary/job ID | Owner |
| GET | `/api/v1/reports` | List reports | status, pagination | report summaries | Yes |
| GET | `/api/v1/reports/{report_id}` | Report detail | none | metadata/artifact URI | Owner |
| GET | `/api/v1/reports/{report_id}/download` | Download export | none | PDF/CSV/JSON artifact | Owner |

AI insight integration is deliberately deferred. The endpoint contract anticipates grounded summaries, not direct unrestricted model access.

## 12. Error and Status Contract

Errors use a stable object: `code`, `message`, `field_errors`, `correlation_id`, and optional safe `details`. HTTP statuses include `400`, `401`, `403`, `404`, `409`, `422`, `429`, `500`, `502`, and `503`. Job responses include `queued`, `running`, `succeeded`, `failed`, or `cancelled`.
