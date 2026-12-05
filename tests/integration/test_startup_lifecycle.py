"""Smoke tests for fresh startup, health and clean shutdown/restart."""

import shutil
from dataclasses import replace
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from tawar.config import Config
from tawar.infrastructure.clock import FakeClock
from tawar.infrastructure.db.backup import BackupError, SqliteBackupManager
from tawar.infrastructure.db.connection import create_connection
from tawar.infrastructure.db.locks import (
    DatabaseBusyError,
    DatabaseFileLock,
    instance_lock_path,
)
from tawar.interfaces.web.app import backup_existing_database_before_migrations, create_app


def test_fresh_install_starts_serves_health_and_restarts(
    test_config: Config,
    fake_clock: FakeClock,
) -> None:
    app = create_app(config=test_config, clock=fake_clock)
    lock_path = instance_lock_path(test_config.db_path)

    with TestClient(app) as client:
        response = client.get("/health")
        assert response.status_code == 200
        assert response.json()["status"] == "ok"
        assert response.json()["schema_version"] == 9

        with pytest.raises(DatabaseBusyError):
            with DatabaseFileLock(lock_path, "iniciar una segunda instancia"):
                raise AssertionError("El lock de instancia debe permanecer activo.")

    # El cierre del lifespan debe liberar el lock para un reinicio limpio.
    with DatabaseFileLock(lock_path, "comprobar liberación del lock"):
        pass

    with TestClient(app) as restarted_client:
        restarted = restarted_client.get("/health")
        assert restarted.status_code == 200
        assert restarted.json()["status"] == "ok"
        assert restarted.json()["schema_version"] == 9


def test_existing_schema_is_backed_up_and_verified_before_upgrade(
    test_config: Config, tmp_path: Path
) -> None:
    legacy_db = tmp_path / "legacy-before-inventory.db"
    legacy_dir = tmp_path / "legacy-migrations"
    legacy_dir.mkdir()
    source = Path(__file__).resolve().parents[2] / "src/tawar/infrastructure/db/migrations"
    for migration in sorted(source.glob("000[1-8]_*.sql")):
        shutil.copy2(migration, legacy_dir / migration.name)

    connection = create_connection(legacy_db)
    from tawar.infrastructure.db.migrator import Migrator

    Migrator(connection, migrations_dir=legacy_dir).run_migrations()
    assert Migrator(connection).get_current_schema_version() == 8
    connection.close()

    config = replace(test_config, db_path=legacy_db)
    backup_existing_database_before_migrations(config)

    backups = SqliteBackupManager(legacy_db, config.backup_storage_dir).list_backups()
    valid = [item for item in backups if item.valid and item.manifest is not None]
    assert len(valid) == 1
    assert valid[0].manifest is not None
    assert valid[0].manifest.schema_version == 8

    verify = create_connection(legacy_db)
    assert Migrator(verify).get_current_schema_version() == 8
    verify.close()


def test_backup_failure_blocks_pre_migration_progress(
    test_config: Config, tmp_path: Path
) -> None:
    legacy_db = tmp_path / "legacy-backup-failure.db"
    legacy_dir = tmp_path / "legacy-migrations-failure"
    legacy_dir.mkdir()
    source = Path(__file__).resolve().parents[2] / "src/tawar/infrastructure/db/migrations"
    for migration in sorted(source.glob("000[1-8]_*.sql")):
        shutil.copy2(migration, legacy_dir / migration.name)
    connection = create_connection(legacy_db)
    from tawar.infrastructure.db.migrator import Migrator

    Migrator(connection, migrations_dir=legacy_dir).run_migrations()
    connection.close()

    invalid_backup_dir = tmp_path / "not-a-directory"
    invalid_backup_dir.write_text("block backup path", encoding="utf-8")
    config = replace(
        test_config, db_path=legacy_db, backup_dir=invalid_backup_dir
    )
    with pytest.raises(BackupError):
        backup_existing_database_before_migrations(config)

    verify = create_connection(legacy_db)
    assert Migrator(verify).get_current_schema_version() == 8
    verify.close()
