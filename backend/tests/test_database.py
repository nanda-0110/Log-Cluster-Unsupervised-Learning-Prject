"""SQLite connection, persistence, and Alembic smoke tests."""

import os
import subprocess
import sys
from pathlib import Path

import pytest
from sqlalchemy import text
from sqlalchemy.engine import URL, make_url
from sqlalchemy.exc import IntegrityError

from app.core.config import PROJECT_ROOT, settings
from app.database.session import create_database_engine


def test_default_database_url_resolves_to_repository_storage() -> None:
    database_path = PROJECT_ROOT / "storage" / "database" / "log_cluster.db"

    assert make_url(settings.DATABASE_URL).database == str(database_path)


def test_sqlite_engine_creates_parent_directory_and_supports_crud(
    tmp_path: Path,
) -> None:
    database_path = tmp_path / "nested" / "database" / "test.db"
    database_url = URL.create("sqlite", database=str(database_path))
    test_engine = create_database_engine(database_url.render_as_string(hide_password=False))

    try:
        with test_engine.begin() as connection:
            assert connection.exec_driver_sql("PRAGMA foreign_keys").scalar_one() == 1
            connection.execute(
                text("CREATE TABLE scaffold_check (id INTEGER PRIMARY KEY, value TEXT NOT NULL)")
            )
            connection.execute(
                text("INSERT INTO scaffold_check (value) VALUES (:value)"),
                {"value": "round-trip"},
            )
            result = connection.execute(
                text("SELECT value FROM scaffold_check WHERE id = 1")
            ).scalar_one()

        assert result == "round-trip"
        assert database_path.is_file()
    finally:
        test_engine.dispose()


def test_sqlite_transaction_rolls_back_and_connection_remains_usable(
    tmp_path: Path,
) -> None:
    database_path = tmp_path / "transactions" / "test.db"
    database_url = URL.create("sqlite", database=str(database_path))
    test_engine = create_database_engine(database_url.render_as_string(hide_password=False))

    try:
        with test_engine.begin() as connection:
            connection.execute(
                text(
                    "CREATE TABLE transaction_check "
                    "(id INTEGER PRIMARY KEY, value TEXT NOT NULL)"
                )
            )

        with pytest.raises(IntegrityError), test_engine.begin() as connection:
            connection.execute(
                text("INSERT INTO transaction_check (id, value) VALUES (1, 'first')")
            )
            connection.execute(
                text("INSERT INTO transaction_check (id, value) VALUES (1, 'duplicate')")
            )

        with test_engine.connect() as connection:
            row_count = connection.execute(
                text("SELECT COUNT(*) FROM transaction_check")
            ).scalar_one()
        assert row_count == 0
    finally:
        test_engine.dispose()


def test_alembic_upgrade_creates_its_version_table(tmp_path: Path) -> None:
    database_path = tmp_path / "alembic" / "migration.db"
    database_url = URL.create("sqlite", database=str(database_path))
    environment = os.environ.copy()
    environment["DATABASE_URL"] = database_url.render_as_string(hide_password=False)
    backend_path = PROJECT_ROOT / "backend"

    subprocess.run(
        [
            sys.executable,
            "-m",
            "alembic",
            "-c",
            "alembic.ini",
            "upgrade",
            "head",
        ],
        cwd=backend_path,
        env=environment,
        check=True,
        capture_output=True,
        text=True,
        timeout=30,
    )

    assert database_path.is_file()
    migration_engine = create_database_engine(
        database_url.render_as_string(hide_password=False)
    )
    try:
        with migration_engine.connect() as connection:
            version = connection.execute(
                text("SELECT version_num FROM alembic_version")
            ).scalar_one()
        assert version == "0002_experiments"
        with migration_engine.connect() as connection:
            table_names = set(
                connection.exec_driver_sql(
                    "SELECT name FROM sqlite_master WHERE type = 'table'"
                ).scalars()
            )
        assert {"experiments", "experiment_metrics"}.issubset(table_names)
    finally:
        migration_engine.dispose()


def test_alembic_upgrade_from_scaffold_revision_to_head(tmp_path: Path) -> None:
    database_path = tmp_path / "existing-schema" / "migration.db"
    database_url = URL.create("sqlite", database=str(database_path))
    environment = os.environ.copy()
    environment["DATABASE_URL"] = database_url.render_as_string(hide_password=False)
    backend_path = PROJECT_ROOT / "backend"
    alembic_command = [
        sys.executable,
        "-m",
        "alembic",
        "-c",
        "alembic.ini",
    ]

    subprocess.run(
        [*alembic_command, "upgrade", "0001_scaffold"],
        cwd=backend_path,
        env=environment,
        check=True,
        capture_output=True,
        text=True,
        timeout=30,
    )
    subprocess.run(
        [*alembic_command, "upgrade", "head"],
        cwd=backend_path,
        env=environment,
        check=True,
        capture_output=True,
        text=True,
        timeout=30,
    )

    migration_engine = create_database_engine(
        database_url.render_as_string(hide_password=False)
    )
    try:
        with migration_engine.connect() as connection:
            version = connection.execute(
                text("SELECT version_num FROM alembic_version")
            ).scalar_one()
            table_names = set(
                connection.exec_driver_sql(
                    "SELECT name FROM sqlite_master WHERE type = 'table'"
                ).scalars()
            )
        assert version == "0002_experiments"
        assert {"experiments", "experiment_metrics"}.issubset(table_names)
    finally:
        migration_engine.dispose()
