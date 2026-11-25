"""Pruebas de ciclo de vida SQLite y solicitudes HTTP concurrentes."""

import sqlite3
import threading
from collections.abc import Generator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path
from typing import Annotated

from fastapi import Depends, Response
from fastapi.testclient import TestClient

from tawar.config import Config
from tawar.infrastructure.clock import FakeClock
from tawar.infrastructure.db.connection import connection_scope
from tawar.infrastructure.db.migrator import Migrator
from tawar.infrastructure.db.uow import SqliteUnitOfWork
from tawar.interfaces.web import app as web_app
from tawar.interfaces.web.app import create_app
from tawar.interfaces.web.deps import get_db_connection


def initialize_test_database(config: Config, *, with_write_table: bool = False) -> None:
    with connection_scope(config.db_path) as conn:
        Migrator(conn).run_migrations()
        conn.execute(
            """
            INSERT INTO user (username, role, secret_hash, created_at_utc)
            VALUES ('test-owner', 'owner', 'unused-test-hash', '2026-01-01T00:00:00+00:00')
            """
        )
        if with_write_table:
            conn.execute("CREATE TABLE request_write (id INTEGER PRIMARY KEY)")


def test_parallel_http_requests_get_and_close_distinct_connections(
    test_config: Config, fake_clock: FakeClock
) -> None:
    request_count = 4
    rendezvous = threading.Barrier(request_count)
    observed_connections: list[sqlite3.Connection] = []
    observed_lock = threading.Lock()
    initialize_test_database(test_config)
    app = create_app(config=test_config, clock=fake_clock)

    def connection_probe(
        conn: Annotated[sqlite3.Connection, Depends(get_db_connection)],
    ) -> dict[str, int]:
        with observed_lock:
            observed_connections.append(conn)
        rendezvous.wait(timeout=5)
        return {"result": int(conn.execute("SELECT 1").fetchone()[0])}

    app.add_api_route("/_test/db-connection", connection_probe, methods=["GET"])

    with TestClient(app) as client:
        client.cookies.set("tawar_device", "concurrency-test")
        with ThreadPoolExecutor(max_workers=request_count) as executor:
            futures = [
                executor.submit(client.get, "/_test/db-connection") for _ in range(request_count)
            ]
            responses = [future.result(timeout=10) for future in futures]

    assert all(response.status_code == 200 for response in responses)
    assert all(response.json() == {"result": 1} for response in responses)
    assert len(observed_connections) == request_count
    assert len({id(conn) for conn in observed_connections}) == request_count
    for conn in observed_connections:
        try:
            conn.execute("SELECT 1")
        except sqlite3.ProgrammingError as exc:
            assert "closed database" in str(exc)
        else:
            raise AssertionError("A request connection remained open after its response.")


def test_locked_write_returns_retryable_response_and_succeeds_after_release(
    test_config: Config,
    fake_clock: FakeClock,
    monkeypatch,
    csrf_token_for,
) -> None:
    initialize_test_database(test_config, with_write_table=True)
    original_connection_scope = web_app.connection_scope

    @contextmanager
    def short_busy_timeout(db_path: Path | str) -> Generator[sqlite3.Connection, None, None]:
        with original_connection_scope(db_path) as conn:
            conn.execute("PRAGMA busy_timeout=50")
            yield conn

    monkeypatch.setattr(web_app, "connection_scope", short_busy_timeout)
    app = create_app(config=test_config, clock=fake_clock)

    def write_record(
        conn: Annotated[sqlite3.Connection, Depends(get_db_connection)],
    ) -> Response:
        with SqliteUnitOfWork(conn).transaction():
            conn.execute("INSERT INTO request_write DEFAULT VALUES")
        return Response(status_code=204)

    app.add_api_route("/_test/write", write_record, methods=["POST"])

    with TestClient(app) as client:
        client.cookies.set("tawar_device", "lock-test")
        csrf_token = csrf_token_for(client)
        csrf_headers = {
            "Origin": str(client.base_url).rstrip("/"),
            "X-CSRF-Token": csrf_token,
        }
        with connection_scope(test_config.db_path) as locker:
            locker.execute("BEGIN IMMEDIATE")
            locked_response = client.post("/_test/write", headers=csrf_headers)
            assert locked_response.status_code == 503
            assert locked_response.headers["Retry-After"] == "1"
            assert "503" in locked_response.text
            locker.execute("ROLLBACK")

        retry_response = client.post("/_test/write", headers=csrf_headers)

    assert retry_response.status_code == 204
    with connection_scope(test_config.db_path) as verify_conn:
        cursor = verify_conn.execute("SELECT COUNT(*) FROM request_write")
        assert cursor.fetchone()[0] == 1
