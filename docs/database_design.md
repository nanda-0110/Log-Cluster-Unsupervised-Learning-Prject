# PostgreSQL Database Design

## 1. Scope

PostgreSQL stores identity, ownership, HDFS v1 dataset metadata, processing state, experiment configuration, cluster summaries, patterns, model metadata, and reports. The only current dataset is LogHub HDFS v1 at the unchanged path `Data/raw/hdfs/HDFS.log`; this schema does not imply generic multi-dataset ingestion. Raw log files and large artifacts—including sparse matrices and cluster assignments—remain in filesystem/object storage, with PostgreSQL storing metadata and references. Bounded line samples may be stored in artifact storage or returned through paginated APIs, not as the raw dataset.

## 2. Core Tables

### users

| Column | Type/constraint | Purpose |
|---|---|---|
| id | UUID, primary key | User identity |
| email | VARCHAR(255), unique, not null | Login identifier |
| password_hash | TEXT, not null | Secure credential hash |
| display_name | VARCHAR(255), not null | UI label |
| role | VARCHAR(32), not null | Administrative/standard role |
| is_active | BOOLEAN, not null, default true | Account state |
| created_at | TIMESTAMPTZ, not null | Audit timestamp |
| updated_at | TIMESTAMPTZ, not null | Change timestamp |

### datasets

Stores the HDFS v1 source or a validated HDFS v1 upload. It references a storage object and never the raw file content.

Important columns: `id`, `owner_id`, `name`, `description`, `format` (constrained to HDFS v1), `storage_uri`, `checksum_sha256`, `byte_size`, `record_count`, `encoding`, `validation_status`, `status`, `created_at`, `updated_at`. `storage_uri`, checksum, and size are immutable after successful ingest. Unique checksum per owner prevents duplicate uploads where applicable. HDFS format validation must succeed before preprocessing or experiment creation.

### processing_jobs

Tracks HDFS validation, preprocessing, and experiment execution. Key columns include `id`, `dataset_id`, `experiment_id` nullable, `job_type`, `status`, `phase`, `progress_percent`, `parameters_json`, `attempt`, `max_attempts`, `retryable`, `idempotency_key`, `error_code`, `error_message`, `worker_name`, `started_at`, `completed_at`, `created_at`, `updated_at`.

Status values are constrained and transitions are atomic. PostgreSQL is the durable source of job status and progress; Redis/Celery queue state is not authoritative. Progress updates are written by the processor/worker at phase boundaries and meaningful increments. Retryable transient failures may be retried up to `max_attempts`; permanent failures are terminal. Each attempt is idempotent or resumes from an explicit checkpoint, and incomplete artifacts are not marked successful. Jobs are never deleted casually for audit history.

### experiments

Stores immutable requested configuration and execution context. Key columns include `id`, `dataset_id`, `created_by`, `name`, `status`, `sample_strategy` (deterministic reservoir), `sample_size`, `seed`, `sample_line_map_uri`, `statistics_scope` (sample/full source), `preprocessing_config_json`, `feature_config_json`, `reduction_config_json`, `clustering_config_json`, `library_versions_json`, `source_checksum`, `started_at`, `completed_at`, `created_at`. Selected original line numbers and timestamps are retained in a disk-backed mapping artifact; the fixed seed, strategy, sample size, and source checksum make the sample reproducible.

### clusters

Stores per-experiment cluster summaries. Key columns include `id`, `experiment_id`, `cluster_number`, `label`, `algorithm_cluster_id`, `record_count`, `noise_flag`, `silhouette_contribution`, `centroid_uri` nullable, `representative_uri`, `distance_artifact_uri` nullable, `created_at`. Unique `(experiment_id, algorithm_cluster_id)`. Distance artifacts are optional and are omitted when not meaningful or computed, especially for density-based algorithms.

### discovered_patterns

Stores normalized templates and ranking information. Key columns include `id`, `experiment_id`, `cluster_id` nullable, `template_text`, `example_uri`, `support_count`, `support_ratio`, `confidence`, `first_seen_at`, `last_seen_at`, `created_at`. Index experiment, cluster, and temporal fields.

### model_metadata

Stores artifact identities and fitted representation metadata. Key columns include `id`, `experiment_id`, `artifact_type`, `storage_uri`, `checksum_sha256`, `format`, `feature_count`, `row_count`, `vocabulary_uri`, `parameters_json`, `created_at`. Artifact types include fitted vectorizer, transformed sparse matrix chunks, reduced feature chunks, sample line/timestamp mapping, cluster assignments, and optional distances. Large matrices and assignments are disk-backed files, never PostgreSQL row payloads. Unique `(experiment_id, artifact_type, version)`.

### reports

Stores report definitions and generated export references. Key columns include `id`, `experiment_id`, `created_by`, `title`, `report_type`, `status`, `configuration_json`, `artifact_uri`, `format`, `created_at`.

Optional later tables include `refresh_tokens`, `audit_events`, `dataset_line_index`, `temporal_buckets`, `semantic_search_index`, and external-evaluation labels. Cluster assignments and large matrices remain artifacts unless a measured query need justifies a separate indexed/partitioned assignment table. External labels must have a separate evaluation-only schema and no foreign key path used during training.

## 3. Relationships

- One user owns many datasets.
- One user creates many experiments and reports.
- One dataset can have many jobs and experiments.
- One experiment belongs to one dataset and user.
- One processing job may belong to one experiment.
- One experiment owns many clusters.
- One cluster may own many discovered patterns.
- One experiment owns many model artifacts.
- One experiment can generate many reports.
- Cluster assignments and large feature matrices are disk-backed artifacts referenced by `model_metadata`; they are not embedded in PostgreSQL cluster rows. A later assignment table is considered only for measured query needs.

```mermaid
erDiagram
    USERS ||--o{ DATASETS : owns
    USERS ||--o{ EXPERIMENTS : creates
    USERS ||--o{ REPORTS : creates
    DATASETS ||--o{ PROCESSING_JOBS : receives
    DATASETS ||--o{ EXPERIMENTS : analyzed_by
    EXPERIMENTS o|--o{ PROCESSING_JOBS : executed_by
    EXPERIMENTS ||--o{ CLUSTERS : contains
    EXPERIMENTS ||--o{ MODEL_METADATA : produces
    EXPERIMENTS ||--o{ DISCOVERED_PATTERNS : discovers
    EXPERIMENTS ||--o{ REPORTS : summarizes
    CLUSTERS o|--o{ DISCOVERED_PATTERNS : includes

    USERS {
        uuid id PK
        varchar email UK
        varchar role
        timestamptz created_at
    }
    DATASETS {
        uuid id PK
        uuid owner_id FK
        text storage_uri
        char checksum_sha256
        bigint byte_size
        bigint record_count
        varchar status
    }
    PROCESSING_JOBS {
        uuid id PK
        uuid dataset_id FK
        uuid experiment_id FK
        varchar job_type
        varchar status
        varchar phase
        int progress_percent
        int attempt
        int max_attempts
        boolean retryable
    }
    EXPERIMENTS {
        uuid id PK
        uuid dataset_id FK
        uuid created_by FK
        varchar status
        int sample_size
        varchar sample_strategy
        int seed
        text sample_line_map_uri
        varchar statistics_scope
        char source_checksum
        jsonb clustering_config_json
    }
    CLUSTERS {
        uuid id PK
        uuid experiment_id FK
        varchar algorithm_cluster_id
        bigint record_count
        boolean noise_flag
        text distance_artifact_uri
    }
    DISCOVERED_PATTERNS {
        uuid id PK
        uuid experiment_id FK
        uuid cluster_id FK
        text template_text
        bigint support_count
        timestamptz first_seen_at
    }
    MODEL_METADATA {
        uuid id PK
        uuid experiment_id FK
        varchar artifact_type
        text storage_uri
        char checksum_sha256
    }
    REPORTS {
        uuid id PK
        uuid experiment_id FK
        uuid created_by FK
        varchar status
        text artifact_uri
    }
```

## 4. Important Constraints

- Every owned resource references `owner_id`/creator ownership either directly or through its dataset/experiment.
- Foreign keys use `ON DELETE RESTRICT` for audit records and artifacts.
- Dataset checksum is SHA-256 and artifact checksum is recorded.
- JSON configuration fields use JSONB and validate size/type at the API layer.
- Enum-like fields use constrained check constraints or small lookup tables.
- Monetary fields are unnecessary.
- Soft-delete state is preferred for datasets and reports when auditability matters.
- Timestamps are UTC `TIMESTAMPTZ`.

## 5. Indexing Strategy

- Unique indexes on `users.email` and dataset `(owner_id, checksum_sha256)` where duplicate prevention is enabled.
- Index `datasets(owner_id, created_at)`.
- Index `processing_jobs(dataset_id, status)` and `(experiment_id, created_at)`.
- Composite index `experiments(dataset_id, created_at)` and `(created_by, created_at)`.
- Unique index `clusters(experiment_id, algorithm_cluster_id)`.
- Index `discovered_patterns(experiment_id, cluster_id, support_count DESC)`.
- Index temporal pattern fields by experiment and first/last seen.
- JSONB indexes are only added after measured query needs; expected access is primarily through primary/foreign key and status filters.
- Large sparse matrices, cluster assignments, sample mappings, and optional distance data remain outside PostgreSQL as disk-backed artifacts; PostgreSQL stores summaries, checksums, and references.
