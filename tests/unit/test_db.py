"""Pruebas unitarias de base de datos, conexión, PRAGMAs y Unit of Work."""

import sqlite3
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from tawar.infrastructure.db.connection import connection_scope, create_connection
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


def test_unit_of_work_does_not_take_over_existing_transaction(
    db_connection: sqlite3.Connection, uow: SqliteUnitOfWork
) -> None:
    db_connection.execute("CREATE TABLE unrelated_work (value TEXT)")
    db_connection.execute("BEGIN IMMEDIATE")
    db_connection.execute("INSERT INTO unrelated_work (value) VALUES ('pending')")

    with pytest.raises(RuntimeError, match="transacciones anidadas"):
        with uow.transaction():
            pass

    assert db_connection.in_transaction
    db_connection.execute("ROLLBACK")

    cursor = db_connection.execute("SELECT COUNT(*) FROM unrelated_work")
    assert cursor.fetchone()[0] == 0


def test_connection_scope_closes_on_success_and_exception(temp_db_path: Path) -> None:
    with connection_scope(temp_db_path) as conn:
        conn.execute("SELECT 1")

    with pytest.raises(sqlite3.ProgrammingError, match="closed database"):
        conn.execute("SELECT 1")

    failed_conn: sqlite3.Connection | None = None
    with pytest.raises(RuntimeError, match="test failure"):
        with connection_scope(temp_db_path) as scoped_conn:
            failed_conn = scoped_conn
            raise RuntimeError("test failure")

    assert failed_conn is not None
    with pytest.raises(sqlite3.ProgrammingError, match="closed database"):
        failed_conn.execute("SELECT 1")


def test_reader_sees_committed_data_only_during_write(temp_db_path: Path) -> None:
    with connection_scope(temp_db_path) as setup_conn:
        setup_conn.execute("CREATE TABLE concurrent_record (value TEXT PRIMARY KEY)")

    write_open = threading.Event()
    release_write = threading.Event()

    def writer() -> None:
        with connection_scope(temp_db_path) as writer_conn:
            uow = SqliteUnitOfWork(writer_conn)
            with uow.transaction():
                writer_conn.execute(
                    "INSERT INTO concurrent_record (value) VALUES ('committed-later')"
                )
                write_open.set()
                if not release_write.wait(timeout=5):
                    raise TimeoutError("Reader did not release the concurrent write.")

    with ThreadPoolExecutor(max_workers=1) as executor:
        write_future = executor.submit(writer)
        assert write_open.wait(timeout=5)

        try:
            with connection_scope(temp_db_path) as reader_conn:
                cursor = reader_conn.execute("SELECT COUNT(*) FROM concurrent_record")
                assert cursor.fetchone()[0] == 0
        finally:
            release_write.set()

        write_future.result(timeout=5)

    with connection_scope(temp_db_path) as verify_conn:
        cursor = verify_conn.execute("SELECT COUNT(*) FROM concurrent_record")
        assert cursor.fetchone()[0] == 1


def test_busy_timeout_error_can_be_retried(temp_db_path: Path) -> None:
    with connection_scope(temp_db_path) as setup_conn:
        setup_conn.execute("CREATE TABLE locked_record (value TEXT PRIMARY KEY)")

    with connection_scope(temp_db_path) as locker, connection_scope(temp_db_path) as contender:
        locker.execute("BEGIN IMMEDIATE")
        locker.execute("INSERT INTO locked_record (value) VALUES ('first')")
        contender.execute("PRAGMA busy_timeout=50")
        uow = SqliteUnitOfWork(contender)

        with pytest.raises(sqlite3.OperationalError, match="locked"):
            with uow.transaction():
                contender.execute("INSERT INTO locked_record (value) VALUES ('never')")

        assert not contender.in_transaction
        locker.execute("COMMIT")

        with uow.transaction():
            contender.execute("INSERT INTO locked_record (value) VALUES ('retry')")

        cursor = contender.execute("SELECT value FROM locked_record ORDER BY value")
        assert [row[0] for row in cursor.fetchall()] == ["first", "retry"]
