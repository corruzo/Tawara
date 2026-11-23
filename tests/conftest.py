"""Configuración común de pytest y fixtures para pruebas."""

import sqlite3
from collections.abc import Generator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from tawar.config import Config
from tawar.infrastructure.clock import FakeClock
from tawar.infrastructure.db.connection import create_connection
from tawar.infrastructure.db.migrator import Migrator
from tawar.infrastructure.db.uow import SqliteUnitOfWork
from tawar.interfaces.web.app import create_app


@pytest.fixture
def temp_db_path(tmp_path: Path) -> Path:
    """Retorna una ruta para una base de datos SQLite aislada por prueba."""
    return tmp_path / "test_tawar.db"


@pytest.fixture
def db_connection(temp_db_path: Path) -> Generator[sqlite3.Connection, None, None]:
    """Crea una conexión SQLite limpia para la prueba con PRAGMAs robustos."""
    conn = create_connection(temp_db_path)
    migrator = Migrator(conn)
    migrator.run_migrations()
    yield conn
    conn.close()


@pytest.fixture
def uow(db_connection: sqlite3.Connection) -> SqliteUnitOfWork:
    """Retorna una unidad de trabajo sobre la conexión de prueba."""
    return SqliteUnitOfWork(db_connection)


@pytest.fixture
def fake_clock() -> FakeClock:
    """Retorna un reloj simulado y determinista."""
    return FakeClock()


@pytest.fixture
def test_config(temp_db_path: Path, tmp_path: Path) -> Config:
    """Retorna una configuración de prueba válida."""
    return Config(
        db_path=temp_db_path,
        host="127.0.0.1",
        port=8000,
        timezone="America/Caracas",
        idle_timeout_staff_seconds=180,
        idle_timeout_owner_seconds=600,
        log_dir=tmp_path / "logs",
    )


@pytest.fixture
def client(
    test_config: Config,
    db_connection: sqlite3.Connection,
    fake_clock: FakeClock,
) -> Generator[TestClient, None, None]:
    """Cliente de pruebas HTTP para la aplicación FastAPI."""
    app = create_app(
        config=test_config,
        db_connection=db_connection,
        clock=fake_clock,
    )
    with TestClient(app) as test_client:
        yield test_client
