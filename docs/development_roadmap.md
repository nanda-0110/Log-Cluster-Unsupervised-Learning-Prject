# Development Roadmap

## Phase 0: Environment and Project Preparation

- **Objectives:** establish source control, confirm toolchains, and prepare Windows 11 development conventions.
- **Tasks:** initialize Git, define repository boundaries, confirm Python/Node/PostgreSQL/Docker availability, document 300,000-record sample policy, and add no implementation functionality.
- **Deliverables:** repository structure proposal, environment checklist, contribution/configuration conventions.
- **Dependencies:** none.
- **Testing:** baseline toolchain checks and HDFS file presence/checksum verification.
- **Completion criteria:** tools are identifiable; source dataset is untouched; repository layout is agreed; secrets and environment-variable conventions are defined.

## Phase 1: System Architecture

- **Objectives:** complete architecture and cross-document consistency.
- **Tasks:** document system, ML, database, APIs, frontend, and roadmap.
- **Deliverables:** exactly six documents in `docs/`.
- **Dependencies:** Phase 0.
- **Testing:** manual consistency review and requirement coverage review.
- **Completion criteria:** documents cover all requested components; no implementation files or ML runs exist; unresolved decisions are listed.

## Phase 2: Project Scaffolding and Configuration

- **Objectives:** create runnable, modular application skeletons without advanced features.
- **Tasks:** create backend, ML engine, frontend, test, configuration, and CI directories; define package manifests; establish lint/type/test tools; add environment templates.
- **Deliverables:** working skeleton builds and basic health checks.
- **Dependencies:** approved Phase 1 architecture.
- **Testing:** framework smoke tests, lint/type-check, frontend build, Docker skeleton validation.
- **Completion criteria:** backend and frontend start locally; ML engine imports independently; no secrets are committed; CI can run basic checks.

## Phase 3: Dataset Ingestion and Validation - DATA-READINESS COMPLETE

> **Status:** The current Phase 3.1-3.5 data-readiness milestone is complete:
> HDFS v1 inspection, deterministic sampling, profiling, quality analysis, and
> readiness consolidation. This status does not mark the application-level
> repository/service, database, or upload API tasks listed below as implemented;
> those remain outstanding.

- **Objectives:** ingest HDFS v1 data safely and preserve original records.
- **Tasks:** implement HDFS v1-only chunked registration/upload, format/checksum/encoding validation, bounded preview, record counting, line indexing, and deterministic reservoir sampling with fixed seed while retaining original line numbers and timestamps.
- **Deliverables:** dataset repository/service, PostgreSQL dataset schema, upload API, and ingestion tests.
- **Dependencies:** Phase 2.
- **Testing:** valid/invalid HDFS lines, unsupported format rejection, encoding, duplicate checksum, large-file streaming, cancellation, and reservoir sampling distribution/reproducibility/line-and-timestamp preservation.
- **Completion criteria:** only HDFS v1 is accepted; source path and file are never modified; original lines are available outside PostgreSQL; sample is not the first 300,000 records; metadata is durable and traceable.

## Phase 4: Log Preprocessing

- **Objectives:** create a reproducible parser and normalization pipeline.
- **Tasks:** implement HDFS-specific parser, normalization, domain variable masks, chunked output, an extensible parser interface (without other format implementations), and configuration validation.
- **Deliverables:** parser modules, normalized artifacts, preprocessing jobs, API, and unit tests.
- **Dependencies:** Phase 3.
- **Testing:** parser samples, malformed records, mask stability, idempotency, and memory/streaming tests.
- **Completion criteria:** original text is retained; masking is deterministic; preprocessing configuration is recorded; no labels are read during preprocessing.

## Phase 5: Feature Engineering and Dimensionality Reduction

- **Objectives:** generate memory-efficient text features.
- **Tasks:** implement deterministic reservoir-sample fitting with `TfidfVectorizer`, persist the fitted vocabulary and IDF weights, transform later chunks with that fixed vectorizer, store sparse matrices on disk, and add word/character n-grams, Truncated SVD, PCA helper, and search vectors. Document a future two-pass full-source document-frequency strategy if corpus-wide IDF is required; do not use or describe `partial_fit`.
- **Deliverables:** fitted vectorizer/reducer artifacts and deterministic feature configuration.
- **Dependencies:** Phase 4.
- **Testing:** sample/vectorizer reproducibility, fixed-vectorizer chunk transforms, sparse matrix shape and disk round-trip, unseen-text transform, high-dimension limits, and memory profiling.
- **Completion criteria:** engine is independently runnable; initial fit uses the recorded deterministic sample; later chunks transform without refitting; output artifacts and hashes are recorded; memory targets are measured rather than assumed.

### Phase 5.5: Feature Validation and Experiment Consolidation — COMPLETE

> **Status:** Phase 5.5 validation and consolidation is complete for the
> deterministic 300,000-record HDFS v1 sample. The TF-IDF reference and
> structured/text integration representations were checked for row/source-line
> alignment, sparse artifact integrity, feature-name determinism, leakage
> controls, and repeated-run reproducibility. See
> [feature validation report](./feature_validation_report.md) and
> [experiment comparison](./feature_experiment_comparison.md).
>
> This marks the Phase 5.5 milestone only. No dimensionality reduction or
> clustering was performed; those tasks and Phase 6 remain unstarted.

## Phase 6: Unsupervised Clustering Engine

### Phase 6.1: Dimensionality-Reduction Strategy — COMPLETE

> **Status:** Strategy and experimental planning are complete. The plan
> specifies sparse Truncated SVD comparisons for the immutable TF-IDF
> reference and selected Phase 5.4 integrations, with PCA restricted to an
> optional small numeric-block diagnostic.
>
> At the end of Phase 6.1, no reducer had been fitted. The Phase 6.2 entry
> below records the bounded 100-component implementation smoke test. The
> broader component grid, PCA, and clustering work remain unstarted. See
> [dimensionality-reduction strategy](./dimensionality_reduction_strategy.md)
> and
> [dimensionality-reduction experiment plan](./dimensionality_reduction_experiment_plan.md).

### Phase 6.2: Truncated SVD Implementation — COMPLETE

> **Status:** The reusable sparse-input Truncated SVD module and focused
> tests are complete. The initial TF-IDF-only smoke fit used 100 components
> and persisted its model, dense scores, metadata, source-line mapping, and
> checksummed manifest separately from Phase 5 artifacts. Repeated fitting
> reproduced the saved output hash; the processed dataset and Phase 5.3/5.4
> artifacts passed integrity checks.
>
> This does not select 100 as optimal. Component-count comparison is
> documented in Phase 6.3 below. PCA and clustering remain unstarted. See
> the
> [SVD implementation specification](./svd_implementation_specification.md).

### Phase 6.3: Truncated SVD Component-Count Experiments — COMPLETE

> **Status:** The TF-IDF-only 50-, 100-, 200-, 300-, and conditional
> 500-component runs are complete in separate artifact directories. All
> outputs passed integrity checks and reproduced exact output hashes and
> variance arrays. The Phase 6.2 100-component artifact and Phase 5
> artifacts remain unchanged.
>
> Peak process memory was not measured, and no clustering-quality claim is
> made. PCA and clustering remain unstarted. See the
> [SVD component experiment report](./svd_component_experiment_report.md)
> and
> [component comparison](./svd_component_comparison.md).

### Phase 6.4: Dimensionality-Reduction Representation Comparison — COMPLETE

> **Status:** The six persisted TF-IDF, categorical, numeric, combined, and
> weighted representations were compared with 100-component primary and
> 200-component secondary randomized SVD runs. All 12 outputs passed artifact
> integrity, exact repeat-fit and reload-transform reproducibility, and
> source-row alignment checks. Phase 5.3/5.4 and Phase 6.2/6.3 artifacts, the
> canonical processed dataset, and the original HDFS log remained unchanged.
> Explained variance is reported per input space and is not interpreted as
> clustering quality. Peak process memory was not measured.
>
> No PCA, clustering, or anomaly-label evaluation was performed. See the
> [detailed representation comparison report](./svd_representation_comparison_report.md)
> and
> [comparison summary](./svd_representation_comparison.md).

### Phase 6.5: Final Dimensionality-Reduction Validation — COMPLETE

> **Status:** Phase 6.2-6.4 SVD results and Phase 5.3/5.4 input artifacts
> were revalidated. Component/storage trade-offs and limits are consolidated
> in the final report. The initial downstream candidate set retains the
> TF-IDF baseline, categorical and numeric ablations, and default combined
> representation; weighted sensitivity variants and larger component counts
> are deferred. No clustering-quality inference or anomaly-label selection
> was used. See the [final dimensionality-reduction report](./dimensionality_reduction_final_report.md)
> and [clustering representation selection](./clustering_representation_selection.md).

- **Objectives:** implement, compare, and validate unsupervised clustering.
- **Tasks:** add K-Means as baseline and MiniBatch K-Means as scalable baseline; restrict DBSCAN to bounded experiments due to potentially quadratic memory; restrict Agglomerative to small representative samples; benchmark HDBSCAN memory/runtime before increasing scale; persist assignments as disk-backed artifacts and calculate metrics.
- **Deliverables:** algorithm adapters, experiment runner, cluster summaries, and artifacts.
- **Dependencies:** Phase 5.
- **Testing:** synthetic deterministic fixtures, bounded HDFS samples, seed stability, noise handling, metric bounds, per-algorithm memory/runtime benchmarks, and scalable-baseline smoke tests.
- **Completion criteria:** no anomaly labels enter training; algorithm-specific size limits are documented/enforced; assignments are disk-backed and reproducible from stored configuration; no assumption that all algorithms support full-dataset processing.

## Phase 7: Pattern Discovery and Explainability

### Phase 7.1: Clustering Engine Foundation — COMPLETE

> **Status:** The independent clustering API supports K-Means, MiniBatch
> K-Means, DBSCAN, Agglomerative Clustering, and the installed
> scikit-learn HDBSCAN implementation. It validates dense/CSR inputs,
> preserves source-row mappings as provenance, exposes prediction only for
> the K-Means variants, applies strict sample safeguards to density-based
> and Agglomerative algorithms, and persists checksummed artifacts without
> writing into Phase 5/6 roots. Synthetic unit tests and project-wide
> validation passed. No full-scale clustering or quality comparison was
> performed. See the [clustering engine specification](./clustering_engine_specification.md)
> and [implementation report](./clustering_algorithm_implementation_report.md).

> Phase 7.1 does not start Phase 7.2 or authorize full-scale clustering,
> parameter tuning, or API/frontend integration.

### Phase 7.2: Controlled Clustering Experiments — COMPLETE

> **Status:** A deterministic, shared 2,000-row comparison was completed
> across the four approved 100-component representations and all five
> clustering algorithms. The final run contains 139 shared-subset
> experiments, one separate full-reference K-Means run, and three
> resource-gated full-scale skips. The evaluation framework applies an
> explicit noise policy and persists bounded metric samples, provenance,
> and checksummed results. No algorithm or representation winner was
> selected. See the [experiment report](./clustering_experiment_report.md)
> and [algorithm comparison](./clustering_algorithm_comparison.md).

- **Objectives:** turn clusters into interpretable recurring patterns.
- **Tasks:** rank terms/n-grams, select representatives, extract templates, calculate support/confidence, compute noise/rare ranking, and temporal aggregations marked sample-based or full-source according to input scope.
- **Deliverables:** pattern records, cluster explanations, rare-record artifacts, and temporal tables/artifacts.
- **Dependencies:** Phase 6.
- **Testing:** known synthetic patterns, support calculations, representative quality, temporal bins, and pagination.
- **Completion criteria:** every cluster has bounded explanation data; patterns retain line-number provenance; noise is not mislabeled as confirmed anomaly; sample-based temporal values are clearly distinguished from full-source statistics.

## Phase 8: Backend API Development

### Phase 8.1: Cluster Quality Evaluation (Offline) — COMPLETE

> **Status:** The reusable metric and stability framework and controlled
> clustering comparison are complete and validated. This is an offline
> evaluation deliverable only; it does not complete or begin backend API
> integration. See the [evaluation specification](./clustering_evaluation_specification.md),
> [experiment report](./clustering_experiment_report.md), and
> [algorithm comparison](./clustering_algorithm_comparison.md).

### Phase 8.2: Cluster Explainability — COMPLETE

> **Status:** Reusable offline cluster explanations were generated for all
> 140 completed Phase 7.2 experiments; the three resource-skipped runs
> remain skips. Profiles, text summaries, masked representatives, and
> separate noise summaries passed artifact-integrity, source-alignment, and
> identifier-masking checks. No anomaly labels were used. All 3,341
> protected baseline files, including Phase 5/6 and Phase 7.2 artifacts,
> the canonical processed dataset, and the original HDFS log, remained
> unchanged. See the
> [explainability specification](./cluster_explainability_specification.md)
> and [explainability report](./cluster_explainability_report.md).

### Phase 8.3: Consolidated Offline Clustering Analysis — COMPLETE

> **Status:** Verified Phase 7.2 metrics and Phase 8.2 explanations are
> consolidated with shared-subset and full-reference results kept separate.
> The analysis distinguishes statistical findings from interpretation,
> records resource limits and stability evidence, and selects no universal
> winner. No anomaly-detection accuracy claim or backend integration is
> included. See the
> [final clustering analysis](./final_clustering_analysis.md) and
> [algorithm recommendation](./final_algorithm_recommendation.md).

- **Objectives:** expose secure, typed API workflows.
- **Tasks:** implement authentication, authorization, dataset/job, experiment, pattern, anomaly, temporal, search, history, and report endpoints.
- **Deliverables:** FastAPI modules, migrations, repository/service tests, OpenAPI documentation.
- **Dependencies:** Phases 3-7.
- **Testing:** endpoint integration tests, permissions, validation, cancellation, race conditions, pagination, and 4xx/5xx contracts.
- **Completion criteria:** frontend API contract is implemented; all protected resources authorize owner/admin access; async jobs have durable status.

> The backend/ML integration and bounded experiment API scope was deferred
> from this broader API plan and is delivered as Phase 9.1–9.2 below. This
> does not claim that authentication, multi-user authorization, datasets,
> jobs, or the other planned Phase 8 endpoints are implemented.

## Phase 9: Backend Integration and Hardening

### Phase 9.1: Backend and ML Engine Integration — COMPLETE

> **Status:** The FastAPI service reuses the independent engine's approved
> representation loader, clustering, evaluation, resource preflight,
> artifact-verification, and explanation interfaces. A single in-process
> worker keeps ML execution off the async event loop. Representation/SVD
> provenance is validated, artifacts remain outside SQLite and protected
> Phase 5–8 roots, and restart behavior is explicitly documented. See
> [backend/ML integration](./backend_ml_integration.md) and
> [verification report](./backend_verification_report.md).

### Phase 9.2: Experiment Metadata and API — COMPLETE

> **Status:** SQLAlchemy metadata models, Alembic migrations, typed request
> and response schemas, health/representation/experiment routes, bounded
> pagination and filters, safe error handling, and synthetic lifecycle tests
> are present. Backend and ML test suites and Ruff passed. The full mypy
> command remains unverified because required import stubs are unavailable;
> see the [verification report](./backend_verification_report.md) for exact
> commands and results. The local execution model is not a durable worker
> queue.

### Phase 9.3: Backend Hardening and Final Verification — COMPLETE

> **Status:** Focused lifecycle, failure, transaction, async execution, and
> migration checks were added and run with temporary databases/artifacts.
> Protected project artifacts remained unchanged. Ruff and Pylance checks
> passed; standard mypy remains limited by external/first-party typing
> metadata, as detailed in the [verification report](./backend_verification_report.md).

## Phase 10: Frontend Product Experience and Advanced Intelligence

### Phase 10.1: Frontend API Integration — COMPLETE

> **Status:** The existing React/Vite/TypeScript application now uses a
> centralized environment-configured fetch layer and typed interfaces for the
> current FastAPI health, representation, and experiment contracts. See
> [frontend integration](./frontend_integration.md).

### Phase 10.2: Core Screens — COMPLETE

> **Status:** API-backed dashboard, experiment list/create/detail workflows,
> server-side filters and pagination, lifecycle status polling, loading/error/
> empty states, and mocked frontend tests are implemented. An algorithm
> distribution is intentionally omitted because the API has no aggregate
> endpoint. TypeScript, ESLint, Vitest, and production build results are
> recorded in the frontend integration report and current verification output.

### Phase 10.3: Public Website and Analytics Workspace — COMPLETE

- **Objectives:** connect the API-backed workspace to a professional public product website and present truthful analytics from existing backend responses.
- **Tasks:** implement responsive landing navigation and product sections; route dashboard and experiment workflows under `/dashboard`; add the representations catalog, compatible-run metric comparison, and API-backed cluster/noise visualizations; document setup and routes.
- **Deliverables:** public landing page, analytics workspace, representations page, responsive charts, tests, and frontend integration/design documentation.
- **Dependencies:** Phases 7-10.2.
- **Testing:** frontend typecheck, lint, unit tests, production build, backend regression checks, and isolated live API integration without touching protected artifacts.
- **Completion criteria:** advertised routes and existing experiment workflows operate against the existing API; no fabricated data or backend/ML contract changes; protected artifacts remain unchanged. Frontend verification passed (22 Vitest tests, typecheck, lint, production build); synthetic live API/browser integration and protected dataset checks passed.

### Phase 10.4: Advanced Intelligence Features — NOT STARTED

- **Objectives:** add semantic search and grounded AI-assisted insights.
- **Tasks:** integrate TF-IDF similarity first, consider embeddings only if needed, implement evidence-grounded insight prompts and report enhancement, and evaluate a model-provider abstraction only if required.
- **Deliverables:** bounded semantic search and evidence-grounded insight/report workflows.
- **Dependencies:** Phases 7-10.3.
- **Testing:** search relevance fixtures, prompt evidence checks, provider failure handling, and artifact export validation.
- **Completion criteria:** insights cite platform-generated evidence and are not used as labels or training data; search remains bounded and performant.

## Phase 11: Integration, Testing and Optimization

- **Objectives:** validate the complete platform and tune 16 GB/RTX 3050 constraints.
- **Tasks:** run end-to-end tests, load tests for uploads and APIs, memory profiling, concurrent job limits, database indexing review, query optimization, and security testing.
- **Deliverables:** performance report, test suite, optimized batch sizes, and release checklist.
- **Dependencies:** Phases 8-10.
- **Testing:** full suite, 300k-record experiment, streaming memory test, failure recovery, backup/restore, API load test, and frontend e2e.
- **Completion criteria:** measured memory remains practical, jobs recover/retry, no label leakage is detectable, and critical workflows pass end-to-end.

## Phase 12: Docker Deployment and Documentation

- **Objectives:** package and document a reproducible single-node deployment.
- **Tasks:** add Dockerfiles and Compose, PostgreSQL configuration and optional Redis/Celery services when long-running ML jobs require them, volume management, health checks, backup guidance, operations docs, final architecture updates, and release instructions.
- **Deliverables:** deployable containers, `.env.example`, runbook, backup/restore guide, and user documentation.
- **Dependencies:** Phase 11 stability.
- **Testing:** clean-machine build, migrations, container startup, persistence, worker restart, backup/restore, and documented 300k smoke run.
- **Completion criteria:** deployment is reproducible from documented steps; data and artifact volumes persist; services have health checks and logs; source data is protected.
