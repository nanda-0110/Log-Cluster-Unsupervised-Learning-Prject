# Frontend Integration

## Scope and architecture

The React 19, TypeScript, Vite, Tailwind CSS, and React Router application
provides a public product website at `/` and a distinct analytics workspace
under `/dashboard`. Workspace pages reuse `AppShell`, `Sidebar`, and `TopBar`.
Page components keep view state locally; API calls and response types live in
`src/services/api` and `src/types/api.ts`. No chart, query-cache, or
state-management dependency was added.

The public website includes Home, Features, How It Works, Technology, and
About sections with dashboard calls to action. Workspace routes are
`/dashboard`, `/dashboard/experiments`, `/dashboard/experiments/new`,
`/dashboard/experiments/:experimentId`, `/dashboard/representations`,
`/dashboard/privacy`, and `/dashboard/log-intelligence`. Unknown paths render
a not-found page.

The base API URL is configured with `VITE_API_BASE_URL` in
`frontend/.env`. It is the backend origin (for example
`http://localhost:8000`); the frontend appends versioned `/api/v1` paths.
`frontend/.env.example` contains the local default. If the frontend is served
from a different origin, add that origin to the backend's `CORS_ORIGINS`.

The fetch client returns typed response values and turns non-success HTTP
responses into `ApiError` values with the safe API message, HTTP status, error
code, and available validation field/type pairs. Network failures remain
visible to the page as request errors.

## Integrated backend resources

The API client uses the existing FastAPI contracts; it does not introduce new
routes or alter request/response fields:

- `GET /api/v1/health`
- `GET /api/v1/representations`
- `GET /api/v1/representations/{representation_id}`
- `POST /api/v1/experiments`
- `GET /api/v1/experiments` with supported algorithm, representation, status,
  limit, and offset filters
- `GET /api/v1/experiments/{experiment_id}`
- `GET /api/v1/experiments/{experiment_id}/status`
- `GET /api/v1/experiments/{experiment_id}/metrics`
- `GET /api/v1/experiments/{experiment_id}/clusters`
- `GET /api/v1/experiments/{experiment_id}/explanations`
- `POST /api/v1/privacy/scan` and `POST /api/v1/privacy/redact`
- `POST /api/v1/log-intelligence/analyze` with a bounded `limit` query
- `GET /api/v1/log-intelligence/experiments/{experiment_id}` to analyze
  persisted explanation representatives without rerunning clustering

`src/types/api.ts` mirrors the backend Pydantic response fields, experiment
statuses, algorithms, metrics, and algorithm-specific request parameter shapes.
The list screen uses the backend's maximum page size of 100 or less (20 in the
UI); filters and pagination are sent to the server.

## Screens and behavior

- **Dashboard:** displays total, completed, running, and failed experiment
  counts from list-response totals, recent experiments, discovered
  representations, and the latest completed run's evaluation metrics. The
  current API has no aggregate algorithm-distribution endpoint, so the
  dashboard does not present a partial-page distribution as a global statistic.
- **Experiment list:** supports server-side algorithm, status, and
  representation filters, paging, lifecycle status, creation time, and
  duration. Two completed runs may be compared side-by-side when they share
  representation, component count, sample size, and sampling/evaluation
  seeds; the UI requests each run's existing metrics endpoint and does not
  imply a backend comparison endpoint.
- **Experiment creation:** loads available representations and only offers the
  five supported clustering algorithms and their validated parameters. It
  validates sample bounds, cluster counts, seeds, and Ward/Euclidean
  compatibility before sending the existing create request. Backend
  validation errors are shown without replacing API contracts.
- **Experiment details:** displays configuration, lifecycle, metrics, cluster
  summaries, noise counts, and paginated cluster/explanation summaries. Queued
  or running experiments refresh status every two seconds. Responsive SVG
  charts visualize returned cluster counts and noise/assigned counts.
  Representative log records and artifact paths are not rendered.
- **Representations:** displays only returned representation IDs, component
  counts, matrix shape, row count, and checksums. The backend does not expose a
  feature-type or artifact-availability field, so neither is fabricated.
- **Privacy Guardian:** scans supported in-memory log uploads and allows
  category-selected redaction. Source files are not changed or retained.
- **Log Intelligence:** applies transparent rules to at most 10,000 non-empty
  records from uploads up to 10 MiB, or reads saved representative records from
  completed experiments. Findings distinguish observed facts from possible
  causes, mask supported sensitive patterns, and can be exported as a JSON
  report. Representative occurrence counts are not presented as full-cluster
  counts; no clustering is launched by this workflow.
- **Log Intelligence methodology:** uses the existing representation catalog,
  completed-experiment list, metrics endpoint, and cluster-summary endpoint to
  show the active dimensionality-reduction method, input/reduced feature counts,
  and persisted evaluation results. Comparison is limited to runs with matching
  input checksum, representation, component count, fitted subset, and evaluation
  seed; full-reference and shared-subset sample scopes are labeled. It does not
  rerun clustering. Historical run counts are labeled separately from live
  results, and rule-based Log Intelligence validation is not presented as ML
  model accuracy.

Loading, retryable errors, and empty results have explicit UI states. Tables
scroll horizontally on narrow screens; compact navigation is available on
mobile. No global algorithm distribution, dataset workflow, cancellation
control, or authentication behavior is fabricated where the backend does not
provide it. Charts use existing response values; no separate aggregation
endpoint is available.

The create screen reflects backend resource limits: DBSCAN/HDBSCAN accept at
most 5,000 samples and Agglomerative at most 2,000. The API remains a local
single-user in-process worker; frontend polling does not make jobs durable.
Queued/running work may be marked failed after a backend restart. See the
[backend/ML integration](./backend_ml_integration.md) and
[experiment API specification](./experiment_api_specification.md).

## Local development

Run the backend and frontend in separate terminals. From the repository root,
prepare the backend once as described in the README, apply migrations, then
start it:

```powershell
Set-Location backend
python -m alembic upgrade head
python -m uvicorn app.main:app --reload
```

In another terminal:

```powershell
Set-Location frontend
Copy-Item .env.example .env
npm install
npm run dev
```

The Vite development server is normally available at `http://localhost:5173`.
The backend's default CORS configuration allows that local origin.

## Frontend verification

Run from `frontend/`:

```powershell
npm run typecheck
npm run lint
npm run test
npm run build
```

Vitest uses mocked API responses and synthetic records; frontend tests never
start clustering jobs. Phase 10.3 checks executed:

| Check | Command or method | Result |
|---|---|---|
| TypeScript | `npm run typecheck` | Passed |
| ESLint | `npm run lint` | Passed |
| Frontend tests | `npm run test` | 22 tests passed |
| Production build | `npm run build` | Passed |
| Backend regression tests | `python -m pytest` from `backend/` | 22 passed |
| ML-engine tests | `python -m pytest` from `ml_engine/` | 148 passed |
| Ruff | `python -m ruff check app tests` and `python -m ruff check src tests` | Passed for backend and ML engine |
| Backend mypy | `python -m mypy app` | 13 import/stub diagnostics; no full pass claimed |
| Backend diagnostic mypy | `python -m mypy --follow-untyped-imports --ignore-missing-imports app` | Passed for 27 files; missing imports are not fully checked |
| ML-engine mypy | `python -m mypy src` | Passed for 32 files |

A temporary synthetic Uvicorn API was exercised through health, representation
discovery/detail, CORS preflight, experiment creation/status/detail/metrics/
clusters/explanations, and filtered listing. The browser then used
`VITE_API_BASE_URL=http://127.0.0.1:8123` to open the landing page and
dashboard, render a synthetic representation, create an 8-row experiment,
display its real metrics/charts/explanations, and refresh a nested detail
route. The responsive navigation was checked at a 390 × 844 viewport with no
horizontal page overflow. The API and frontend used separate local servers
and temporary experiment storage; no production clustering run was started.
The backend lifespan and shutdown path are also covered by the passing backend
suite. See the [backend verification report](./backend_verification_report.md)
for the exact typing and protected-artifact results.
