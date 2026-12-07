# System Architecture

## 1. Architectural Overview

Log - Cluster is a modular platform for discovering patterns in the LogHub HDFS v1 dataset only. It separates the React presentation layer, FastAPI application layer, independent unsupervised ML engine, artifact storage, PostgreSQL metadata store, and optional Redis/Celery asynchronous processing. The parser and validation are HDFS v1-specific; parser interfaces may be extended in the future, but generic multi-dataset ingestion is out of current scope.

The original `Data/raw/hdfs/HDFS.log` path and contents are preserved, never loaded wholesale into PostgreSQL, and never used as clustering-label data. Initial processing targets a configurable 300,000-record deterministic reservoir sample (fixed seed), retaining source line numbers and timestamps. The sample is not the first 300,000 records. Sample-derived temporal summaries are identified as sample-based; full-dataset temporal summaries require a full scan.

```mermaid
flowchart LR
    U[Users] --> F[React + TypeScript Frontend]
    F -->|REST + JSON| B[FastAPI Backend]
    B -->|Auth and metadata| DB[(PostgreSQL)]
    B -->|HDFS source registration and artifact references| FS[Local dataset and artifact storage]
    B --> J[Job-processing interface]
    J -->|Bounded work| X[Inline executor]
    J -->|Long-running work| Q[(Optional Redis)]
    Q --> W[Optional Celery workers]
    X --> M[Independent ML Engine]
    W --> M
    M -->|Read bounded chunks| FS
    M -->|Sparse features and artifacts| FS
    X -->|Status and results| DB
    W -->|Status and results| DB
    B -->|Progress and result APIs| F
```

## 2. System Components

| Component | Responsibility |
|---|---|
| Frontend | User workflows, visual analytics, experiment navigation, and API/result presentation |
| FastAPI backend | Authentication, validation, dataset/job coordination, API contracts, authorization, and result assembly |
| ML engine | Parsing, normalization, feature generation, dimensionality reduction, clustering, explainability, and metrics |
| PostgreSQL | Durable users, datasets, jobs, experiments, clusters, patterns, model metadata, and reports |
| Dataset and artifact storage | The HDFS v1 source, sampled/normalized chunks, sparse matrices, fitted vectorizers, reducers, cluster assignments, and reports outside PostgreSQL |
| Job-processing interface | Reusable contract for job submission/execution, progress, cancellation, and terminal outcomes; implementations may run inline or through workers |
| Redis/Celery | Optional queue and worker execution backend for long-running ML jobs; not required for short bounded operations |

Redis and Celery are introduced when long-running ML processing requires asynchronous execution. PostgreSQL is always the durable source of job status, progress, attempts, and errors; queue state is not authoritative.

## 3. Frontend Architecture

The frontend is a Vite React TypeScript application. Route-level feature modules correspond to the planned pages. Shared UI elements include the enterprise shell, sidebar, cards, tables, filters, error and loading states, and visualizations.

Recommended state boundaries:

- **Server state:** TanStack Query or an equivalent React data library for cached API responses.
- **Session state:** authenticated user and route permissions.
- **UI state:** local React state for dialogs, chart selections, and filters.
- **Experiment state:** stable identifiers and selected parameters, not large result payloads.

The frontend communicates only through versioned REST endpoints and performs no clustering or feature engineering.

## 4. Backend Architecture

The backend is organized by domain modules: authentication, users, datasets, uploads, preprocessing, experiments, patterns, clusters, anomalies, temporal analytics, search, history, and reports. API routers delegate to service classes and repository adapters.

The backend:

- persists durable metadata with SQLAlchemy;
- validates Pydantic request and response schemas;
- authorizes every object operation;
- submits all work through a reusable job-processing interface; bounded jobs may execute inline, while long-running ML jobs use Celery workers when Redis/Celery are introduced;
- persists job progress and outcomes to PostgreSQL, retries only classified transient failures within a configured attempt limit, and makes worker operations idempotent;
- records immutable configuration and software/library versions for reproducibility;
- streams or chunk-downloads files rather than buffering complete datasets.

FastAPI must not contain algorithm implementations. It calls a separately packaged ML engine through typed Python interfaces or future worker contracts.

## 5. Independent ML Engine Architecture

The engine uses HDFS v1-specific validation and parsing followed by batch-oriented modules. Parser interfaces remain extensible, but current ingestion does not accept generic datasets:

1. HDFS v1 ingestion and format validation;
2. HDFS-specific parsing and normalization;
3. variable masking and tokenization;
4. TF-IDF and n-gram generation;
5. sparse storage;
6. Incremental PCA projection in bounded dense batches;
7. clustering;
8. cluster validation;
9. pattern extraction and explainability;
10. temporal and rare-pattern analysis.

All processing receives explicit configuration, seed, sample strategy, and dataset identifier. The initial 300,000 records are selected using deterministic reservoir sampling with a fixed seed, preserving each selected source line number and parsed timestamp. Optional anomaly labels are outside the pipeline and used only after clustering for comparison or reporting.

## 6. Database Architecture

PostgreSQL stores structured metadata only. Details are specified in `database_design.md`. Raw and transformed records live in filesystem/object-style storage using dataset and model identifiers. Database references store storage paths, checksums, sizes, MIME types, and lifetimes.

## 7. Communication and Data Flow

### Upload to analytical result

1. The HDFS v1 source at `Data/raw/hdfs/HDFS.log` is registered or a user uploads an HDFS v1 log file.
2. The frontend requests an upload session or direct multipart upload.
3. FastAPI validates HDFS v1 format, size, ownership, and storage location.
4. Dataset metadata and checksum are stored in PostgreSQL.
5. An HDFS validation job checks encoding, record format, record count, and sampleability.
6. The user configures preprocessing and experiment parameters.
7. FastAPI creates an immutable experiment record and submits work through the job-processing interface.
8. The inline processor or queued worker reads bounded chunks from the HDFS source.
9. The ML engine validates and parses HDFS records, selects a deterministic reservoir sample from valid records, normalizes and masks variables, fits the TF-IDF vectorizer on that sample, then transforms chunks in the declared experiment scope with the persisted vectorizer; it may reduce dimensions and cluster within algorithm-specific limits.
10. The engine writes sparse matrices, cluster assignments, and other large artifacts to disk-backed storage and writes metadata, summaries, metrics, and job state to PostgreSQL.
11. The backend exposes progress and result APIs.
12. Frontend pages present clusters, patterns, rare records, temporal trends, comparisons, searches, and reports.

### Communication Guarantees

- APIs use correlation/job IDs for tracing.
- Workers use an idempotency key and atomic status transitions.
- PostgreSQL records phase-level progress, attempt count, terminal status, error code, and sanitized description. Transient failures may be retried within a configured limit; permanent failures are not retried automatically.
- Retryable jobs resume from a recorded checkpoint or restart idempotently; partial artifacts are marked incomplete and are not exposed as successful results.
- Large payloads use pagination, range export, or artifact downloads.
- Experiment configuration is captured before execution.

## 8. Memory and Scale Strategy

The 300,000-record deterministic reservoir sample is the initial execution target. Fit scikit-learn `TfidfVectorizer` once on the selected sample, persist the fitted vectorizer, and transform subsequent chunks with it; it has no incremental `partial_fit`. Store sparse matrices and cluster assignments as disk-backed artifacts. If corpus-wide IDF is later required, use a separate full-dataset document-frequency strategy rather than pretending the fitted vectorizer is incremental. Incremental PCA densifies only individual configured input batches, persists the reduced rows and fitted model in a PCA-versioned artifact namespace, and preserves source-row alignment. All five supported clustering methods consume those persisted PCA rows. Legacy SVD artifacts are retained separately and are never treated as PCA. The default storage target is the local filesystem for single-node development, with PostgreSQL holding metadata and artifact references.

The 16 GB RAM baseline requires bounded chunks, sparse vectors, worker concurrency limits, and controlled visualization payloads. MiniBatch K-Means is the scalable clustering baseline. K-Means is the comparison baseline; DBSCAN runs only on bounded experiments because it can require quadratic memory; Agglomerative Clustering is limited to small representative samples; HDBSCAN must pass memory/runtime benchmarks before any larger run. No algorithm is assumed to support full-dataset clustering. Temporal statistics are explicitly marked sample-based unless computed from a full source scan.

## 9. Security and Operational Concerns

Planned controls include password hashing, JWT or secure-session authentication, role and object authorization, rate limiting, upload validation, malware/size limits, secret management, HTTPS, parameterized ORM queries, audit events, and structured logging. Later infrastructure will add container isolation and least-privilege database roles.
