"""Pruebas unitarias de base de datos, conexión, PRAGMAs y Unit of Work."""

import sqlite3
from pathlib import Path

import pytest

from tawar.infrastructure.db.connection import create_connection
from tawar.infrastructure.db.uow import SqliteUnitOfWork


def test_pragmas_applied(temp_db_path: Path) -> None:
    conn = create_connection(temp_db_path)
    cursor = conn.cursor()

    cursor.execute("PRAGMA journal_mode;")
    assert cursor.fetchone()[0].lower() == "wal"

    cursor.execute("PRAGMA synchronous;")
    # 2 corresponde a FULL
    assert cursor.fetchone()[0] == 2

    cursor.execute("PRAGMA foreign_keys;")
    assert cursor.fetchone()[0] == 1

    cursor.execute("PRAGMA busy_timeout;")
    assert cursor.fetchone()[0] == 5000

    cursor.close()
    conn.close()


def test_unit_of_work_commit(db_connection: sqlite3.Connection, uow: SqliteUnitOfWork) -> None:
    with uow.transaction(immediate=True):
        db_connection.execute("CREATE TABLE test_tbl (id INTEGER PRIMARY KEY, val TEXT);")
        db_connection.execute("INSERT INTO test_tbl (val) VALUES ('item1');")

    cursor = db_connection.cursor()
    cursor.execute("SELECT val FROM test_tbl WHERE id = 1;")
    row = cursor.fetchone()
    assert row["val"] == "item1"
    cursor.close()


def test_unit_of_work_rollback_on_error(
    db_connection: sqlite3.Connection, uow: SqliteUnitOfWork
) -> None:
    with uow.transaction(immediate=True):
        db_connection.execute("CREATE TABLE test_rollback (id INTEGER PRIMARY KEY, val TEXT);")

    with pytest.raises(RuntimeError):
        with uow.transaction(immediate=True):
            db_connection.execute("INSERT INTO test_rollback (val) VALUES ('item_fail');")
            raise RuntimeError("Error forzado")

    cursor = db_connection.cursor()
    cursor.execute("SELECT COUNT(*) as cnt FROM test_rollback;")
    assert cursor.fetchone()["cnt"] == 0
    cursor.close()
