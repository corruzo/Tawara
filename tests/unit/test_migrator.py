"""Pruebas unitarias de migraciones de base de datos."""

import sqlite3
from pathlib import Path

import pytest

from tawar.infrastructure.db.connection import create_connection
from tawar.infrastructure.db.migrator import (
    MigrationChecksumMismatchError,
    MigrationExecutionError,
    Migrator,
)


def test_migrations_applied_and_idempotent(db_connection: sqlite3.Connection) -> None:
    migrator = Migrator(db_connection)
    # Ya se aplicó en el fixture conftest.py
    applied = migrator.run_migrations()
    assert applied == []  # Idempotente: no debe reaplicar nada

    cursor = db_connection.cursor()
    cursor.execute("SELECT key, value FROM app_meta WHERE key='install_id'")
    row = cursor.fetchone()
    assert row is not None
    assert len(row["value"]) > 0
    cursor.close()


def test_current_schema_version_is_read_only(tmp_path: Path) -> None:
    conn = create_connection(tmp_path / "read_only_version.db")
    migrator = Migrator(conn)

    assert migrator.get_current_schema_version() == 0
    assert not conn.in_transaction

    migrator.run_migrations()
    assert migrator.get_current_schema_version() == 9
    assert not conn.in_transaction
    conn.close()


def test_migration_checksum_altered_detected(tmp_path: Path, temp_db_path: Path) -> None:
    # Usar una base limpia separada para esta prueba
    conn = create_connection(tmp_path / "altered_test.db")
    mig_dir = tmp_path / "test_migs"
    mig_dir.mkdir()

    m1 = mig_dir / "0001_first.sql"
    m1.write_text("CREATE TABLE test_mig (id INT);", encoding="utf-8")

    migrator = Migrator(conn, migrations_dir=mig_dir)
    applied = migrator.run_migrations()
    assert applied == ["0001_first.sql"]

    # Alterar el contenido del archivo ya aplicado
    m1.write_text("CREATE TABLE test_mig_altered (id INT);", encoding="utf-8")

    with pytest.raises(MigrationChecksumMismatchError, match="Integridad rota"):
        migrator.run_migrations()
    conn.close()


def test_migration_failure_rolls_back(tmp_path: Path) -> None:
    conn = create_connection(tmp_path / "rollback_test.db")
    mig_dir = tmp_path / "failing_migs"
    mig_dir.mkdir()

    m1 = mig_dir / "0001_broken.sql"
    m1.write_text(
        """
        CREATE TABLE should_not_exist (id INT);
        SYNTAX ERROR INVALID SQL;
        """,
        encoding="utf-8",
    )

    migrator = Migrator(conn, migrations_dir=mig_dir)
    with pytest.raises(MigrationExecutionError):
        migrator.run_migrations()

    cursor = conn.cursor()
    cursor.execute(
        "SELECT COUNT(*) as cnt FROM sqlite_master WHERE type='table' AND name='should_not_exist';"
    )
    assert cursor.fetchone()["cnt"] == 0
    cursor.close()
    conn.close()
