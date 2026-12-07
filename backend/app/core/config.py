"""Centralized environment-backed application settings."""

from functools import lru_cache
from pathlib import Path

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import make_url

PROJECT_ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    """Backend settings loaded from the repository .env or process environment."""

    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env",
        env_file_encoding="utf-8",
        case_sensitive=True,
        extra="ignore",
    )

    PROJECT_NAME: str = "Log - Cluster API"
    APP_ENV: str = "development"
    APP_VERSION: str = "0.1.0"
    API_V1_PREFIX: str = "/api/v1"
    CORS_ORIGINS: list[str] = ["http://localhost:5173"]
    LOG_LEVEL: str = "INFO"
    DATABASE_URL: str = "sqlite:///storage/database/log_cluster.db"
    ARTIFACTS_DIR: Path = PROJECT_ROOT / "storage" / "artifacts"
    PROCESSED_DIR: Path = PROJECT_ROOT / "storage" / "processed"
    REPORTS_DIR: Path = PROJECT_ROOT / "storage" / "reports"

    @field_validator("ARTIFACTS_DIR", "PROCESSED_DIR", "REPORTS_DIR")
    @classmethod
    def resolve_storage_path(cls, value: Path) -> Path:
        """Resolve relative storage paths from the repository root."""
        path = value.expanduser()
        if not path.is_absolute():
            path = PROJECT_ROOT / path
        return path.resolve()

    @field_validator("DATABASE_URL")
    @classmethod
    def resolve_sqlite_database_path(cls, value: str) -> str:
        """Resolve relative SQLite paths from the repository root, not the CWD."""
        database_url = make_url(value)
        database = database_url.database
        if (
            database_url.get_backend_name() != "sqlite"
            or database is None
            or database == ":memory:"
            or database.startswith("file:")
        ):
            return value

        database_path = Path(database)
        if not database_path.is_absolute():
            database_path = PROJECT_ROOT / database_path

        return database_url.set(database=str(database_path)).render_as_string(
            hide_password=False
        )


@lru_cache
def get_settings() -> Settings:
    """Return cached settings for dependency injection and application startup."""
    return Settings()


settings = get_settings()
