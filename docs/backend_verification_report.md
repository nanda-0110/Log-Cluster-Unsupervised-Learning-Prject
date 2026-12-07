# Backend and ML Integration Verification Report

## Phase 9.3 Hardening Pass — 2026-12-03

## Scope

This pass reviewed the existing Phase 9.1/9.2 implementation and added
focused regression tests only. Verification used synthetic fixtures and
temporary SQLite/artifact directories. No runtime application code or
dependencies were changed. No full-data clustering run or offline artifact
regeneration was performed.

## What was present before this continuation

The working tree already contained the backend service, five API route
modules, experiment models and migrations, Pydantic schemas, a synthetic
backend test suite, and the independent ML engine's public clustering,
evaluation, artifact, and explanation interfaces. The API used the existing
engine rather than duplicating algorithms. The current Git state had no
tracked changes or diff; the project files were untracked, so Git cannot
attribute their authorship to a particular prior session.

The main missing deliverables were the three Phase 9 documentation pages.
The README also incorrectly said that no ML algorithms were implemented.
No runtime source changes were necessary based on the verification below.
This hardening pass added tests for invalid algorithm/parameter values,
missing output artifacts, event-loop responsiveness during blocked synthetic
submission, SQLite rollback, and migration from the existing scaffold
revision.

## Checklist

| Requirement | Finding |
|---|---|
| Discover and verify approved representations | Complete |
| Validate SVD identity and component compatibility | Complete |
| Run experiments through existing ML interfaces | Complete |
| Evaluate experiments and expose metrics | Complete |
| Expose cluster summaries and masked explanations | Complete |
| Persist metadata, checksums, and artifact provenance separately | Complete |
| Safe logged failures and client responses | Complete |
| Keep CPU-bound work off the async event loop | Complete |
| Local single-worker execution and restart behavior | Complete; restart fails queued/running work rather than resuming it |
| DBSCAN/HDBSCAN 5,000-row and Agglomerative 2,000-row safeguards | Complete |
| SQLAlchemy models, migrations, typed schemas, and required routes | Complete |
| Pagination and listing filters | Complete |
| SQLite metadata-only storage and short transactions | Complete |
| Backend/ML tests and Ruff | Passed |
| mypy | Full command remains blocked by missing package typing information; see classification below |
| Pylance | No error-severity diagnostics; existing warnings remain |
| Requested integration/API/verification docs | Completed in the prior continuation |

## Commands executed and results

| Check | Command | Result |
|---|---|---|
| Backend tests | `Set-Location backend; .\.venv\Scripts\python.exe -m pytest -q` | 22 passed, 1 Starlette/httpx deprecation warning |
| ML engine tests | `Set-Location ml_engine; ..\backend\.venv\Scripts\python.exe -m pytest -q` | 148 passed |
| Backend lint | `Set-Location backend; .\.venv\Scripts\ruff.exe check app tests` | Passed |
| Backend mypy | `Set-Location backend; .\.venv\Scripts\mypy.exe app tests` | Failed with 17 missing-stub/import-untyped errors across 5 files; no application typing diagnostics were reported |
| Diagnostic mypy run | `Set-Location backend; .\.venv\Scripts\mypy.exe --follow-untyped-imports --ignore-missing-imports app tests` | Passed for 33 source files; ignored imports are not fully type-checked |
| Pylance | Workspace `workspace/diagnostic` for this repository | No error-severity diagnostics; only existing unused-variable/import warnings |

### mypy error classification

All 17 reported diagnostics are import-typing limitations:

- 14 imports are from the first-party `log_cluster` package, which has no
  `py.typed` marker and is installed editable. This prevents mypy from
  analyzing those package modules as typed dependencies.
- 2 diagnostics are for `scipy.sparse`, for which `scipy-stubs` is not
  installed.
- 1 diagnostic is for the installed `threadpoolctl` package, which has no
  `py.typed` marker in this environment.

The run with `--follow-untyped-imports --ignore-missing-imports` reported no
application typing errors across the 33 backend files, but it does not
substitute for a full typed-dependency check. No stub dependency was added:
`scipy-stubs` would resolve only two diagnostics, while first-party package
typing metadata and `threadpoolctl` typing would still require separate
changes. No actual application typing defect was identified in this pass.

### Migration and startup results

The backend tests applied a fresh SQLite database through `0002_experiments`
and verified the version and `experiments`/`experiment_metrics` tables. A
second migration test upgraded a temporary database initialized at
`0001_scaffold` to `head`. I also copied the existing ignored
`storage/database/log_cluster.db` to a temporary location and successfully
upgraded that copy from `0001_scaffold` to `0002_experiments`; the source
database was not modified. The first ad-hoc copy check left its SQLite
inspection connection open, so Windows rejected temporary-directory cleanup;
the connection was closed, the leftover temporary file was removed, and the
copy/migration check was rerun successfully with cleanup verified.

The existing database currently contains only the `alembic_version` table at
revision `0001_scaffold`. Its experiment tables are therefore not yet
available to this checkout until the documented migration command is run
against that database. The application lifespan test exercises service
startup and shutdown with a temporary database, and checks `/health` and
`/api/v1/health`. No separate Uvicorn process probe was needed.

The synthetic API/service tests exercised experiment completion, listing
filters and pagination, metrics, clusters, explanations, idempotency,
failure handling, restart recovery, missing/corrupted artifact responses,
safe explanation output, path-traversal rejection, invalid algorithm and
parameter values, API sample-size limits, and event-loop responsiveness while
submission is blocked in a worker thread. SQLite tests exercise transaction
commit/rollback and connection reuse. Engine tests cover DBSCAN/HDBSCAN
5,000-row and Agglomerative 2,000-row safeguards, sparse-input handling,
artifact persistence/integrity, and source-row alignment.

## Protected artifact integrity

Before documentation edits, the HDFS source SHA-256 was recorded as:

`0783096174D7832C618337F9609E06E04ABD86DDD7089B3C12B407E63BFEBC52`

Protected directory inventory recorded before changes:

| Directory | Files | Bytes |
|---|---:|---:|
| `storage/artifacts/tfidf_hdfs_v1` | 7 | 5,306,673 |
| `storage/artifacts/feature_integration_hdfs_v1` | 31 | 20,738,515 |
| `storage/artifacts/svd_hdfs_v1` | 109 | 3,803,403,611 |
| `storage/artifacts/clustering_hdfs_v1` | 3,190 | 65,312,476 |
| `storage/artifacts/cluster_explainability_hdfs_v1` | 842 | 12,846,140 |
| `storage/processed/hdfs_v1` | 18 | 482,254,430 |

After this hardening pass, the file-by-file comparison found all 4,199
baseline files unchanged in size and SHA-256: the 4,197 protected artifact
and processed-data files, the HDFS source, and the existing SQLite file. The
API experiment artifact root was not created. The repeat HDFS checksum
matched the value above, and the SQLite checksum remained
`9E0918F69462E45DF2DF5BAB45367FD71ADD5FA5216ECC91832FAB96434EB0F9`.
This confirms preservation during this task; it is not a claim that every
offline artifact manifest was independently revalidated.

## Limitations and incomplete verification at the end of Phase 9.3

- This is a single-process, in-process local executor. It has no durable job
  queue, cross-process coordination, cancellation, or automatic retry.
- Work left queued or running at restart is marked failed and is not resumed.
- SQLite is the local metadata store and supports limited write concurrency.
- The default SQLite file is at revision `0001_scaffold`; run
  `python -m alembic upgrade head` from `backend/` before using experiment
  persistence against it. It was intentionally left unchanged during
  verification.
- Full mypy remains blocked by missing typing markers/stubs. The diagnostic
  run that ignores missing imports is not a full verification.
- No production-scale experiment, full offline artifact revalidation,
  frontend workflow, or Phase 10 work was undertaken.

## Phase 10.3 Frontend and Live Integration Verification — 2026-12-03

The Phase 10.3 frontend work added a public landing experience and a separate
analytics workspace without changing backend or ML runtime code. Verification
used mocked frontend data and a synthetic 8 × 100 representation with a
temporary SQLite database and temporary experiment artifacts.

| Check | Command or method | Result |
|---|---|---|
| Frontend typecheck | `npm run typecheck` from `frontend/` | Passed |
| Frontend lint | `npm run lint` from `frontend/` | Passed |
| Frontend tests | `npm run test` from `frontend/` | 22 passed |
| Production build | `npm run build` from `frontend/` | Passed |
| Backend regression tests | `python -m pytest` from `backend/` | 22 passed; one Starlette/httpx deprecation warning |
| ML-engine tests | `python -m pytest` from `ml_engine/` | 148 passed |
| Backend Ruff | `python -m ruff check app tests` | Passed |
| ML-engine Ruff | `python -m ruff check src tests` | Passed |
| Backend mypy | `python -m mypy app` | 13 import/stub diagnostics; full mypy did not pass |
| Backend diagnostic mypy | `python -m mypy --follow-untyped-imports --ignore-missing-imports app` | Passed for 27 files; not equivalent to full dependency typing |
| ML-engine mypy | `python -m mypy src` | Passed for 32 files |
| Pylance | Workspace `workspace/diagnostic` | No error-severity diagnostics; 10 existing unused-variable/import warnings |

### mypy classification for this pass

The 13 standard backend mypy diagnostics were all import typing limitations:
11 imports from the installed first-party `log_cluster` package, which has no
`py.typed` marker; one missing `scipy.sparse` stub; and one untyped
`threadpoolctl` import. The diagnostic command with
`--follow-untyped-imports --ignore-missing-imports` found no application type
errors in the 27 backend files, but ignored/missing imports are not fully
checked. No type stub or dependency was added.

### Live API and browser integration

A controlled Uvicorn probe with a synthetic service and temporary data
successfully exercised:

- Health, representation discovery, and representation detail.
- CORS preflight from `http://localhost:5173`.
- A bounded K-Means create request, status polling through completion, detail,
  metrics, clusters, explanations, and filtered experiment listing.
- Masking of synthetic block identifiers and IP values in the explanation
  response.

The browser used the same `VITE_API_BASE_URL` against a temporary synthetic
API. It visited `/`, `/dashboard`, `/dashboard/representations`, the
experiment list, and a refreshed nested experiment-detail URL. It created an
8-row experiment through the UI and displayed the returned metrics, cluster
chart, noise chart, and explanation summaries. The mobile navigation was
visible at a 390 × 844 viewport, and the page had no horizontal overflow.
Frontend unit tests separately cover API error/loading/empty states and
unknown routes. No real dataset or production artifact was used.

The backend suite's `test_application_lifespan_and_health_use_temporary_database`
passed and covers service startup, health, and shutdown. A browser-specific
synthetic Uvicorn helper stopped listening after its shutdown request but
remained alive during Windows asyncio connection cleanup (`WinError 10054`);
the exact helper PID was terminated and its temporary directory removed. The
separate API integration probe exited successfully, and the backend lifespan
test passed. This helper cleanup issue did not require a repository runtime
change.

### Protected-data checks

- `Data/raw/hdfs/HDFS.log` SHA-256 remained
  `0783096174D7832C618337F9609E06E04ABD86DDD7089B3C12B407E63BFEBC52`,
  matching the source checksum in the canonical dataset metadata.
- The canonical processed JSONL SHA-256 was
  `A70F15F42BC91CC82C2D530421795EC60D6058659C3DD9F82FEAD823863AC624`,
  matching its recorded `sample_sha256`.
- Current protected artifact inventory counts/bytes matched the previous
  Phase 9.3 inventory: TF-IDF (7 files), feature integration (31), SVD (109),
  clustering (3,190), and explainability (842). Their latest recorded file
  modification time predates this pass. The 18 processed-data files likewise
  predate this pass. No API experiment artifact directory was created under
  `storage/`.
- The existing SQLite file retained SHA-256
  `9E0918F69462E45DF2DF5BAB45367FD71ADD5FA5216ECC91832FAB96434EB0F9`.
  Live experiment metadata and ML artifacts were written only under the
  temporary test directory, then removed.

No backend API contract, ML algorithm, Phase 5–8 artifact, canonical processed
dataset, or original HDFS file was changed. Phase 10.4 and deployment work
remain unstarted.

## Phase 10.4 Windows Local Execution and Verification — 2026-12-03

### Issue found and fixed

The root `.env.example` uses relative `ARTIFACTS_DIR`, `PROCESSED_DIR`, and
`REPORTS_DIR` values. Before this pass those values resolved against the
process working directory, while the documented backend command starts in
`backend\`. This could place API output under `backend\storage` instead of
the repository storage root. `Settings` now resolves relative storage paths
against `PROJECT_ROOT`, and a regression test verifies the behavior from a
different working directory. No API contract or artifact data was changed.

### Local startup and end-to-end workflow

Verification ran on Windows with Python 3.12.10 and Node.js 24.21.0/npm
11.19.0. FastAPI and Vite were started as separate local processes:

- Backend: `http://localhost:8000`; `/health`, `/api/v1/health`, `/docs`,
  `/openapi.json`, and `/api/v1/representations` returned HTTP 200.
- Frontend: `http://localhost:5173`; the landing page and `/dashboard`
  loaded, and the frontend used `VITE_API_BASE_URL=http://localhost:8000`.
- CORS preflight for the Vite origin succeeded with
  `Access-Control-Allow-Origin: http://localhost:5173`.
- All four approved 100-component representations were discovered and their
  actual metadata rendered.
- Nested experiment details loaded after refresh; the experiment remained in
  the list and dashboard after the browser reload.
- At a 390 × 844 viewport the mobile navigation opened and the page had no
  horizontal overflow.

The complete browser workflow used the actual existing `tfidf_reference`
representation (300,000 × 100) and a bounded sample of eight rows. A K-Means
run with two clusters completed in about 3.4 seconds. Status polling,
evaluation metrics, cluster summaries, noise analysis, and masked
explanations were visible in the application. No full-scale clustering or
data/artifact regeneration was run.

The run used a newly created temporary SQLite database and temporary API
artifact directory. Alembic upgraded the empty database through
`0002_experiments`; the resulting database contained only `alembic_version`,
`experiments`, and `experiment_metrics`, was 53,248 bytes, and held one
completed experiment. Its columns were metadata/JSON/scalar types; arrays,
models, labels, and explanations were written as separate files in the
temporary artifact directory. The pre-existing
`storage/database/log_cluster.db` was not migrated or written. Its SHA-256
remained
`9E0918F69462E45DF2DF5BAB45367FD71ADD5FA5216ECC91832FAB96434EB0F9`.

### Final quality checks

| Check | Command | Result |
|---|---|---|
| Backend tests | `python -m pytest` from `backend\` | 23 passed; one existing Starlette/httpx deprecation warning |
| ML-engine tests | `python -m pytest` from `ml_engine\` | 148 passed |
| Frontend tests | `npm run test` from `frontend\` | 22 passed |
| TypeScript | `npm run typecheck` | Passed |
| ESLint | `npm run lint` | Passed |
| Frontend production build | `npm run build` | Passed |
| Backend Ruff | `python -m ruff check app tests` | Passed |
| ML-engine Ruff | `python -m ruff check src tests` | Passed |
| Backend mypy | `python -m mypy app` | 13 import/stub diagnostics remain; full mypy did not pass |
| Backend diagnostic mypy | `python -m mypy --follow-untyped-imports --ignore-missing-imports app` | Passed for 27 files, but ignored imports are not fully verified |
| ML-engine mypy | `python -m mypy src` | Passed for 32 files |

The 13 backend mypy diagnostics remain limited to 11 imports from the
first-party `log_cluster` package without `py.typed`, one missing
`scipy.sparse` stub, and one untyped `threadpoolctl` import. No dependency or
type-check suppression was added. Pylance reported no errors; existing
unused-variable/import warnings remain.

### Protected-data integrity

A before/after SHA-256 and size comparison covered 4,198 files: the original
HDFS input, all Phase 5–8 artifact directories, and the canonical processed
dataset tree. It found zero changed, added, or removed files. The source HDFS
hash remained
`0783096174D7832C618337F9609E06E04ABD86DDD7089B3C12B407E63BFEBC52`; the
canonical 300,000-row processed sample remained
`A70F15F42BC91CC82C2D530421795EC60D6058659C3DD9F82FEAD823863AC624`.
The production API artifact directory was not created. Temporary test
database and API artifacts were cleaned up after verification.

The README now documents Windows PowerShell setup, Python and npm installs,
environment configuration, isolated development SQLite migrations, backend
and frontend commands/URLs, server shutdown, and common troubleshooting.
There is no deployment work in this phase.
