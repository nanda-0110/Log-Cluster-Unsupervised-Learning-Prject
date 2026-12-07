# Log - Cluster

Unsupervised Log Pattern Discovery and Intelligence Platform. Current input scope is the LogHub HDFS v1 dataset only; the original file remains at `Data/raw/hdfs/HDFS.log` and is ignored by Git.

## Components

- `backend/`: modular FastAPI application and Alembic foundation.
- `ml_engine/`: independent, installable Python package with bounded clustering, evaluation, and explanation interfaces.
- `frontend/`: React, TypeScript, Vite, Tailwind CSS, React Router, and Vitest public website and analytics workspace.
- `storage/`: generated artifacts, processed data, and reports only.
- `docs/`: approved system architecture and phase roadmap.

## Windows 11 local setup

The supported development workflow uses Windows PowerShell, Python 3.12,
Node.js 24, npm, and local SQLite. No database server or deployment services
are required. Check the installed tools from the repository root:

```powershell
py -3.12 --version
node --version
npm --version
```

### 1. Configure the backend environment

Create and install the backend virtual environment. The backend requirements
include FastAPI, Uvicorn, SQLAlchemy, Alembic, and the development test/lint
tools; the existing ML engine is installed from this checkout:

```powershell
py -3.12 -m venv backend\.venv
& .\backend\.venv\Scripts\python.exe -m pip install --upgrade pip
& .\backend\.venv\Scripts\python.exe -m pip install -r backend\requirements-dev.txt
& .\backend\.venv\Scripts\python.exe -m pip install -e .\ml_engine
```

Copy the root environment example only if you do not already have a local
`.env`; this avoids overwriting existing settings:

```powershell
if (-not (Test-Path .env)) {
    Copy-Item .env.example .env
}
```

The example selects a separate `storage\database\log_cluster_dev.db` so local
migrations do not touch the existing `log_cluster.db`. Keep that development
database selection unless you intentionally choose a different, disposable
database. Back up any database before changing its schema. `DATABASE_URL`
relative paths resolve from the repository root, and the SQLite parent
directory is created automatically. Relative `ARTIFACTS_DIR`, `PROCESSED_DIR`,
and `REPORTS_DIR` values are likewise resolved from the repository root even
when the backend is launched from `backend\`.

`CORS_ORIGINS` defaults to `["http://localhost:5173"]`, matching Vite's local
origin. `ARTIFACTS_DIR` is the output root for API experiment artifacts.
Changing it does not relocate source representations. SQLite stores
experiment metadata only. Large arrays, models, labels, and explanations
remain files.

Generate the configured PCA representation variants from the existing sparse
TF-IDF and integrated feature artifacts before creating experiments:

```powershell
& .\backend\.venv\Scripts\python.exe -c "from log_cluster.reduction.pca import fit_representation_comparison; print(fit_representation_comparison(n_components=100, batch_size=1024))"
```

Generation writes four 100-component PCA artifacts and refuses to overwrite an
existing target. The backend uses PCA only when the complete four-source
production catalog is valid. Otherwise it serves the separately validated
legacy Truncated SVD catalog, labeled as SVD; an invalid PCA catalog is an
error, not a reason to bypass validation. Benchmark artifacts are isolated and
are not treated as production representations.

### 2. Migrate and start the backend

Run migrations from the `backend` directory, then start FastAPI in this
PowerShell terminal:

```powershell
Set-Location backend
& .\.venv\Scripts\python.exe -m alembic upgrade head
& .\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Keep the terminal open. Local backend URLs:

- Health: <http://localhost:8000/api/v1/health>
- Interactive API docs: <http://localhost:8000/docs>
- OpenAPI schema: <http://localhost:8000/openapi.json>

The backend discovers the four validated persisted 100-component PCA
representations when the complete catalog is present; otherwise it retains
the validated legacy SVD catalog. Experiments run on one in-process worker.
DBSCAN/HDBSCAN are limited to 5,000 rows and Agglomerative to 2,000 rows.
Queued/running jobs are not resumed after a backend restart. See
[backend/ML integration](docs/backend_ml_integration.md),
[experiment API specification](docs/experiment_api_specification.md), and
[backend verification report](docs/backend_verification_report.md).

### 3. Install and start the frontend

Open a second PowerShell terminal at the repository root:

```powershell
Set-Location frontend
if (-not (Test-Path .env)) {
    Copy-Item .env.example .env
}
npm ci
npm run dev
```

Vite runs at <http://localhost:5173> and calls
`VITE_API_BASE_URL=http://localhost:8000`, appending `/api/v1` to API requests.
The public website is at `/`; the analytics workspace is at `/dashboard`,
with experiment routes under `/dashboard/experiments` and representations at
`/dashboard/representations`, Privacy Guardian at `/dashboard/privacy`, and
Log Intelligence at `/dashboard/log-intelligence`. Log Intelligence accepts
supported text logs up to 10 MiB, analyzes at most 10,000 non-empty records per
upload, or inspects persisted representative records from a completed
experiment. Uploaded content is processed in memory; generated reports contain
the sanitized analysis response. Refreshing nested routes is supported by the
Vite development server. To use a different frontend origin, update
`CORS_ORIGINS` in the root `.env` and restart FastAPI.

To stop either server, focus its PowerShell terminal and press **Ctrl+C**.

### 4. Tests and checks

Run backend checks from `backend\`:

```powershell
& .\.venv\Scripts\python.exe -m pytest
& .\.venv\Scripts\python.exe -m ruff check app tests
& .\.venv\Scripts\python.exe -m mypy app
```

Run frontend checks from `frontend\`:

```powershell
npm run typecheck
npm run lint
npm run test
npm run build
```

The standalone ML-engine environment is optional for running the backend, but
can be used for its full test suite:

```powershell
py -3.12 -m venv ml_engine\.venv
Set-Location ml_engine
& .\.venv\Scripts\python.exe -m pip install -e ".[dev]"
& .\.venv\Scripts\python.exe -m pytest
& .\.venv\Scripts\python.exe -m ruff check src tests
& .\.venv\Scripts\python.exe -m mypy src
```

### Troubleshooting

- **Python version not found:** install Python 3.12 and confirm `py -3.12
  --version`. Use the explicit virtual-environment interpreter shown above.
- **PowerShell activation policy:** activation is not required by these
  commands; invoke `.venv\Scripts\python.exe` directly.
- **Port 8000 or 5173 is occupied:** stop the old server or choose another
  port. If changing the frontend port, also update backend `CORS_ORIGINS`.
- **Browser reports a CORS/network error:** start FastAPI, confirm
  `VITE_API_BASE_URL` points to the backend origin (not `/api/v1`), and ensure
  the exact frontend origin is in `CORS_ORIGINS`; restart both servers after
  changing environment files.
- **No representations are found:** verify the complete PCA catalog under
  `storage\artifacts\pca_hdfs_v1\representation_comparison` or the legacy SVD
  production catalog is intact, and check the backend terminal for checksum
  or manifest errors. Benchmark artifacts are not production artifacts. The
  PCA generator refuses to overwrite existing targets.
- **Migration or database error:** confirm the backend terminal is in
  `backend\`, inspect `DATABASE_URL` without sharing credentials, and use the
  development database from `.env.example`. Do not point a fresh migration at
  the existing `storage\database\log_cluster.db` without first backing it up.
- **Frontend dependencies are inconsistent:** from `frontend\`, run
  `npm ci` to restore exactly the versions in `package-lock.json`.

Never commit `.env`, credentials, raw logs, processed datasets, model files,
or generated reports/artifacts. The original `Data\raw\hdfs\HDFS.log` is
read-only project input.
