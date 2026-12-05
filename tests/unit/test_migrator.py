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


def test_inventory_upgrade_preserves_legacy_movements_and_stock(tmp_path: Path) -> None:
    import shutil

    from tawar.domain.auth import Role
    from tawar.infrastructure.repositories.user import SqliteUserRepository
    from tawar.infrastructure.security.hasher import hash_secret

    connection = create_connection(tmp_path / "legacy_inventory.db")
    source_migrations = (
        Path(__file__).resolve().parents[2] / "src/tawar/infrastructure/db/migrations"
    )
    legacy_migrations = tmp_path / "legacy_migrations"
    legacy_migrations.mkdir()
    for migration in sorted(source_migrations.glob("000[1-8]_*.sql")):
        shutil.copy2(migration, legacy_migrations / migration.name)

    Migrator(connection, migrations_dir=legacy_migrations).run_migrations()
    owner = SqliteUserRepository(connection).create(
        "legacy_owner", Role.OWNER, hash_secret("strongOwnerPassword!"), display_name="Legacy Owner"
    )
    now = "2026-01-15T10:00:00+00:00"
    category = connection.execute(
        "INSERT INTO inventory_category(name, created_at_utc) VALUES (?, ?)",
        ("Legacy", now),
    )
    product = connection.execute(
        """INSERT INTO inventory_product
           (sku, barcode, name, category_id, unit, stock_milli, minimum_stock_milli,
            created_at_utc, updated_at_utc)
           VALUES (?, ?, ?, ?, 'unidad', 5000, 1000, ?, ?)""",
        ("OLD-001", "750000000010", "Producto legado", int(category.lastrowid), now, now),
    )
    product_id = int(product.lastrowid)
    movement = connection.execute(
        """INSERT INTO inventory_movement
           (product_id, movement_type, quantity_milli, delta_milli,
            stock_before_milli, stock_after_milli, reason, idempotency_key,
            actor_user_id, created_at_utc)
           VALUES (?, 'opening', 5000, 5000, 0, 5000, 'Existencia inicial',
                   'legacy-opening-001', ?, ?)""",
        (product_id, owner.id, now),
    )
    legacy_movement_id = int(movement.lastrowid)

    applied = Migrator(connection).run_migrations()
    assert applied == ["0009_inventory_enterprise.sql"]

    migrated = connection.execute(
        """SELECT * FROM inventory_ledger WHERE legacy_movement_id = ?""",
        (legacy_movement_id,),
    ).fetchone()
    assert migrated is not None
    assert migrated["legacy_migrated"] == 1
    assert migrated["movement_type"] == "opening_balance"
    assert migrated["actor_user_id"] == owner.id
    assert migrated["created_at_utc"] == now
    assert migrated["stock_before_milli"] == 0
    assert migrated["stock_after_milli"] == 5000

    stock = connection.execute(
        "SELECT quantity_milli FROM inventory_stock WHERE product_id = ? AND warehouse_id = 1",
        (product_id,),
    ).fetchone()
    assert stock["quantity_milli"] == 5000
    assert (
        connection.execute(
            "SELECT COUNT(*) FROM inventory_migration_reconciliation WHERE product_id = ?",
            (product_id,),
        ).fetchone()[0]
        == 0
    )
    assert (
        connection.execute(
            "SELECT COUNT(*) FROM inventory_movement WHERE product_id = ?", (product_id,)
        ).fetchone()[0]
        == 1
    )
    connection.close()
