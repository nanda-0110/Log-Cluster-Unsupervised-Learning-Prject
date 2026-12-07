"""Health endpoint and configuration smoke tests."""

from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.engine import make_url

from app.core.config import PROJECT_ROOT, Settings, settings
from app.main import app


@pytest.mark.anyio
async def test_root_health_reports_application_status() -> None:
    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
    ) as client:
        response = await client.get("/health")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "service": settings.PROJECT_NAME,
        "version": settings.APP_VERSION,
    }


@pytest.mark.anyio
async def test_versioned_health_reports_application_status() -> None:
    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
    ) as client:
        response = await client.get("/api/v1/health")

    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_database_configuration_targets_the_local_sqlite_file() -> None:
    database_url = make_url(settings.DATABASE_URL)

    assert database_url.get_backend_name() == "sqlite"
    assert database_url.database == str(
        PROJECT_ROOT / "storage" / "database" / "log_cluster.db"
    )


def test_database_url_can_be_overridden_by_environment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("DATABASE_URL", "sqlite:///custom/database.db")

    configured_settings = Settings()

    assert make_url(configured_settings.DATABASE_URL).database == str(
        PROJECT_ROOT / "custom" / "database.db"
    )


def test_relative_storage_paths_resolve_from_project_root(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("ARTIFACTS_DIR", "storage/artifacts")
    monkeypatch.setenv("PROCESSED_DIR", "storage/processed")
    monkeypatch.setenv("REPORTS_DIR", "storage/reports")

    configured_settings = Settings()

    assert configured_settings.ARTIFACTS_DIR == PROJECT_ROOT / "storage" / "artifacts"
    assert configured_settings.PROCESSED_DIR == PROJECT_ROOT / "storage" / "processed"
    assert configured_settings.REPORTS_DIR == PROJECT_ROOT / "storage" / "reports"
