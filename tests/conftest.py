"""Configuración común de pytest y fixtures para pruebas."""

import re
import sqlite3
from collections.abc import Callable, Generator
from pathlib import Path
from typing import Any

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
        trusted_hosts=("testserver",),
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
        clock=fake_clock,
    )
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def csrf_token_for() -> Callable[[TestClient], str]:
    """Fetch a browser CSRF token from the rendered login/setup page."""

    def get_token(test_client: TestClient) -> str:
        response = test_client.get("/login")
        match = re.search(r'<meta name="csrf-token" content="([a-f0-9]{64})"', response.text)
        if match is None:
            raise AssertionError("The page did not render a CSRF token.")
        return match.group(1)

    return get_token


@pytest.fixture
def csrf_post(
    client: TestClient, csrf_token_for: Callable[[TestClient], str]
) -> Callable[..., Any]:
    """Submit a regular HTML form with the rendered CSRF token and same-origin header."""

    def post(path: str, data: dict[str, object] | None = None, **kwargs: Any) -> Any:
        form_data = dict(data or {})
        form_data["csrf_token"] = csrf_token_for(client)
        headers = dict(kwargs.pop("headers", {}))
        headers.setdefault("Origin", str(client.base_url).rstrip("/"))
        return client.post(path, data=form_data, headers=headers, **kwargs)

    return post
