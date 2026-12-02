"""Pruebas reales de snapshots, validación y restauración SQLite."""

import hashlib
import json
import os
import sqlite3
import stat
import subprocess
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace

import pytest

import tawar.infrastructure.db.backup as backup_module
from tawar.infrastructure.db.backup import (
    BackupError,
    BackupValidationError,
    SqliteBackupManager,
)
from tawar.infrastructure.db.connection import connection_scope, create_connection
from tawar.infrastructure.db.locks import (
    DatabaseBusyError,
    DatabaseFileLock,
    instance_lock_path,
)
from tawar.infrastructure.db.migrator import Migrator
from tawar.infrastructure.repositories.audit_log import SqliteAuditLog


def _initialize_database(path: Path) -> None:
    with connection_scope(path) as connection:
        Migrator(connection).run_migrations()
        connection.execute("CREATE TABLE backup_probe (value TEXT NOT NULL)")
        connection.execute("INSERT INTO backup_probe (value) VALUES ('stable')")


def _read_backup_values(path: Path) -> list[str]:
    connection = sqlite3.connect(path)
    try:
        return [
            str(row[0])
            for row in connection.execute("SELECT value FROM backup_probe ORDER BY value")
        ]
    finally:
        connection.close()


def _new_manager(tmp_path: Path, db_path: Path) -> SqliteBackupManager:
    return SqliteBackupManager(db_path, tmp_path / "private-backups")


def test_backup_has_manifest_checksum_and_verified_sqlite(tmp_path: Path) -> None:
    db_path = tmp_path / "tawar.db"
    _initialize_database(db_path)
    manager = _new_manager(tmp_path, db_path)

    manifest = manager.create_backup()
    backup_dir = tmp_path / "private-backups" / f"backup-{manifest.backup_id}"

    assert manager.validate_backup(manifest.backup_id) == manifest
    assert _read_backup_values(backup_dir / "database.sqlite3") == ["stable"]
    assert manifest.schema_version == 7
    assert manifest.database_size_bytes == (backup_dir / "database.sqlite3").stat().st_size
    assert len(manifest.database_sha256) == 64
    assert manifest.integrity_check == "ok"
    assert manifest.foreign_key_violations == 0
    assert not list(backup_dir.glob("database.sqlite3-*"))
    assert manifest.installation_id
    assert manifest.tawar_version
    assert manifest.sqlite_version
    manifest_text = (backup_dir / "manifest.json").read_text(encoding="utf-8").lower()
    assert all(secret_name not in manifest_text for secret_name in ("password", "token", "secret"))


def test_backup_captures_wal_data_while_database_is_open(tmp_path: Path) -> None:
    db_path = tmp_path / "tawar.db"
    _initialize_database(db_path)
    connection = create_connection(db_path)
    try:
        connection.execute("INSERT INTO backup_probe (value) VALUES ('wal-record')")
        assert Path(f"{db_path}-wal").exists()
        manifest = _new_manager(tmp_path, db_path).create_backup()
    finally:
        connection.close()

    backup_db = tmp_path / "private-backups" / f"backup-{manifest.backup_id}" / "database.sqlite3"
    assert _read_backup_values(backup_db) == ["stable", "wal-record"]


def test_backup_is_consistent_during_an_open_write_transaction(tmp_path: Path) -> None:
    db_path = tmp_path / "tawar.db"
    _initialize_database(db_path)
    write_open = threading.Event()
    release_write = threading.Event()

    def writer() -> None:
        connection = create_connection(db_path)
        try:
            connection.execute("BEGIN IMMEDIATE")
            connection.execute("INSERT INTO backup_probe (value) VALUES ('uncommitted')")
            write_open.set()
            if not release_write.wait(timeout=10):
                raise TimeoutError("The backup did not finish during the active write.")
            connection.execute("COMMIT")
        finally:
            if connection.in_transaction:
                connection.execute("ROLLBACK")
            connection.close()

    with ThreadPoolExecutor(max_workers=1) as executor:
        write_future = executor.submit(writer)
        assert write_open.wait(timeout=5)
        try:
            manifest = _new_manager(tmp_path, db_path).create_backup()
        finally:
            release_write.set()
        write_future.result(timeout=10)

    backup_db = tmp_path / "private-backups" / f"backup-{manifest.backup_id}" / "database.sqlite3"
    assert _read_backup_values(backup_db) == ["stable"]


def test_incomplete_directories_are_not_listed_as_backups(tmp_path: Path) -> None:
    db_path = tmp_path / "tawar.db"
    _initialize_database(db_path)
    manager = _new_manager(tmp_path, db_path)
    manifest = manager.create_backup()
    (tmp_path / "private-backups" / ".incomplete-abandoned").mkdir()

    listed = manager.list_backups()

    assert [item.backup_id for item in listed] == [manifest.backup_id]
    assert listed[0].valid


def test_truncated_backup_and_missing_manifest_are_rejected(tmp_path: Path) -> None:
    db_path = tmp_path / "tawar.db"
    _initialize_database(db_path)
    manager = _new_manager(tmp_path, db_path)
    manifest = manager.create_backup()
    backup_dir = tmp_path / "private-backups" / f"backup-{manifest.backup_id}"
    manifest_path = backup_dir / "manifest.json"
    database_path = backup_dir / "database.sqlite3"

    manifest_path.unlink()
    with pytest.raises(BackupValidationError, match="estructura"):
        manager.validate_backup(manifest.backup_id)

    manifest_path.write_text(manifest.to_json(), encoding="utf-8")
    with database_path.open("r+b") as file:
        file.truncate(max(1, database_path.stat().st_size - 16))
    with pytest.raises(BackupValidationError, match="tamaño"):
        manager.validate_backup(manifest.backup_id)


@pytest.mark.skipif(
    os.name == "nt", reason="Creating symlinks requires elevated privileges on Windows."
)
def test_extra_files_and_symlinks_are_rejected(tmp_path: Path) -> None:
    db_path = tmp_path / "tawar.db"
    _initialize_database(db_path)
    manager = _new_manager(tmp_path, db_path)
    manifest = manager.create_backup()
    backup_dir = tmp_path / "private-backups" / f"backup-{manifest.backup_id}"
    (backup_dir / "unexpected.txt").write_text("extra", encoding="utf-8")

    with pytest.raises(BackupValidationError, match="extra"):
        manager.validate_backup(manifest.backup_id)

    (backup_dir / "unexpected.txt").unlink()
    database_path = backup_dir / "database.sqlite3"
    external_database = tmp_path / "external-database.sqlite3"
    database_path.rename(external_database)
    database_path.symlink_to(external_database)

    with pytest.raises(BackupValidationError, match="rutas no válidas"):
        manager.validate_backup(manifest.backup_id)


def test_checksum_mismatch_is_rejected(tmp_path: Path) -> None:
    db_path = tmp_path / "tawar.db"
    _initialize_database(db_path)
    manager = _new_manager(tmp_path, db_path)
    manifest = manager.create_backup()
    backup_db = tmp_path / "private-backups" / f"backup-{manifest.backup_id}" / "database.sqlite3"
    with backup_db.open("r+b") as file:
        file.seek(100)
        original = file.read(1)
        file.seek(100)
        file.write(bytes([original[0] ^ 1]))

    with pytest.raises(BackupValidationError, match="checksum"):
        manager.validate_backup(manifest.backup_id)


def test_foreign_key_check_rejects_an_invalid_backup(tmp_path: Path) -> None:
    db_path = tmp_path / "tawar.db"
    _initialize_database(db_path)
    with connection_scope(db_path) as connection:
        connection.execute("CREATE TABLE backup_parent (id INTEGER PRIMARY KEY)")
        connection.execute(
            "CREATE TABLE backup_child (parent_id INTEGER REFERENCES backup_parent(id))"
        )
        connection.execute("INSERT INTO backup_parent (id) VALUES (1)")
    manager = _new_manager(tmp_path, db_path)
    manifest = manager.create_backup()
    backup_dir = tmp_path / "private-backups" / f"backup-{manifest.backup_id}"
    database_path = backup_dir / "database.sqlite3"
    connection = sqlite3.connect(database_path)
    try:
        connection.execute("PRAGMA foreign_keys=OFF")
        connection.execute("INSERT INTO backup_child (parent_id) VALUES (99)")
        connection.commit()
    finally:
        connection.close()

    manifest_data = json.loads((backup_dir / "manifest.json").read_text(encoding="utf-8"))
    manifest_data["database_size_bytes"] = database_path.stat().st_size
    manifest_data["database_sha256"] = hashlib.sha256(database_path.read_bytes()).hexdigest()
    (backup_dir / "manifest.json").write_text(json.dumps(manifest_data), encoding="utf-8")

    with pytest.raises(BackupValidationError, match="foreign_key_check"):
        manager.validate_backup(manifest.backup_id)


def test_invalid_manifest_and_non_sqlite_file_are_rejected(tmp_path: Path) -> None:
    db_path = tmp_path / "tawar.db"
    _initialize_database(db_path)
    manager = _new_manager(tmp_path, db_path)
    manifest = manager.create_backup()
    backup_dir = tmp_path / "private-backups" / f"backup-{manifest.backup_id}"
    manifest_path = backup_dir / "manifest.json"
    manifest_path.write_text("{", encoding="utf-8")

    with pytest.raises(BackupValidationError, match="manifiesto"):
        manager.validate_backup(manifest.backup_id)

    manifest_path.write_text(manifest.to_json(), encoding="utf-8")
    database_path = backup_dir / "database.sqlite3"
    database_path.write_bytes(b"not sqlite")
    manifest_data = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest_data["database_size_bytes"] = database_path.stat().st_size
    manifest_data["database_sha256"] = hashlib.sha256(database_path.read_bytes()).hexdigest()
    manifest_path.write_text(json.dumps(manifest_data), encoding="utf-8")
    with pytest.raises(BackupValidationError, match="SQLite"):
        manager.validate_backup(manifest.backup_id)


def test_future_schema_backup_is_rejected(tmp_path: Path) -> None:
    db_path = tmp_path / "tawar.db"
    _initialize_database(db_path)
    manager = _new_manager(tmp_path, db_path)
    manifest = manager.create_backup()
    backup_dir = tmp_path / "private-backups" / f"backup-{manifest.backup_id}"
    manifest_data = json.loads((backup_dir / "manifest.json").read_text(encoding="utf-8"))
    manifest_data["schema_version"] = 999
    (backup_dir / "manifest.json").write_text(json.dumps(manifest_data), encoding="utf-8")

    with pytest.raises(BackupValidationError, match="más recientes"):
        manager.validate_backup(manifest.backup_id)


def test_restore_rejects_future_schema_without_replacing_current_database(
    tmp_path: Path,
) -> None:
    db_path = tmp_path / "tawar.db"
    _initialize_database(db_path)
    manager = _new_manager(tmp_path, db_path)
    manifest = manager.create_backup()
    with connection_scope(db_path) as connection:
        connection.execute("DELETE FROM backup_probe")
        connection.execute("INSERT INTO backup_probe (value) VALUES ('preserve-me')")
    backup_dir = tmp_path / "private-backups" / f"backup-{manifest.backup_id}"
    manifest_path = backup_dir / "manifest.json"
    manifest_data = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest_data["schema_version"] = 999
    manifest_path.write_text(json.dumps(manifest_data), encoding="utf-8")

    with pytest.raises(BackupValidationError, match="más recientes"):
        manager.restore_backup(manifest.backup_id)

    assert _read_backup_values(db_path) == ["preserve-me"]


def test_backup_identifier_cannot_be_used_for_path_traversal(tmp_path: Path) -> None:
    db_path = tmp_path / "tawar.db"
    _initialize_database(db_path)
    manager = _new_manager(tmp_path, db_path)

    with pytest.raises(BackupError, match="identificador"):
        manager.validate_backup("..")


def test_backup_storage_cannot_be_the_public_static_directory(tmp_path: Path) -> None:
    db_path = tmp_path / "tawar.db"
    _initialize_database(db_path)
    public_static = Path(__file__).parents[2] / "src" / "tawar" / "interfaces" / "web" / "static"
    manager = SqliteBackupManager(db_path, public_static)

    with pytest.raises(BackupError, match="públicos"):
        manager.create_backup()


@pytest.mark.skipif(os.name == "nt", reason="POSIX mode bits are not meaningful on Windows.")
def test_existing_backup_directory_is_not_made_private_by_chmod(tmp_path: Path) -> None:
    db_path = tmp_path / "tawar.db"
    _initialize_database(db_path)
    backup_root = tmp_path / "shared-backups"
    backup_root.mkdir()
    backup_root.chmod(0o755)
    manager = SqliteBackupManager(db_path, backup_root)

    with pytest.raises(BackupError, match="permisos privados"):
        manager.create_backup()

    assert stat.S_IMODE(backup_root.stat().st_mode) == 0o755


def test_restore_restores_data_and_records_audit_event(tmp_path: Path) -> None:
    db_path = tmp_path / "tawar.db"
    _initialize_database(db_path)
    manager = _new_manager(tmp_path, db_path)
    manifest = manager.create_backup()
    with connection_scope(db_path) as connection:
        connection.execute("DELETE FROM backup_probe")
        connection.execute("INSERT INTO backup_probe (value) VALUES ('changed')")

    result = manager.restore_backup(manifest.backup_id)

    assert result.restored_backup_id == manifest.backup_id
    assert result.preventive_backup_id is not None
    assert _read_backup_values(db_path) == ["stable"]
    with connection_scope(db_path) as connection:
        event = connection.execute(
            "SELECT event_type FROM audit_log ORDER BY seq DESC LIMIT 1"
        ).fetchone()
        audit_result = SqliteAuditLog(connection).verify_integrity()
    assert event is not None
    assert event["event_type"] == "database_restored"
    assert audit_result.valid
    assert manager.validate_backup(result.preventive_backup_id)


def test_restore_into_new_local_database_does_not_require_a_preventive_copy(
    tmp_path: Path,
) -> None:
    source_db = tmp_path / "source.db"
    _initialize_database(source_db)
    backup_root = tmp_path / "portable-backups"
    manifest = SqliteBackupManager(source_db, backup_root).create_backup()
    target_db = tmp_path / "new-install" / "tawar.db"
    target_manager = SqliteBackupManager(target_db, backup_root)

    result = target_manager.restore_backup(manifest.backup_id)

    assert result.preventive_backup_id is None
    assert _read_backup_values(target_db) == ["stable"]


def test_restore_rejects_corrupt_backup_without_changing_current_database(
    tmp_path: Path,
) -> None:
    db_path = tmp_path / "tawar.db"
    _initialize_database(db_path)
    manager = _new_manager(tmp_path, db_path)
    manifest = manager.create_backup()
    with connection_scope(db_path) as connection:
        connection.execute("DELETE FROM backup_probe")
        connection.execute("INSERT INTO backup_probe (value) VALUES ('preserve-me')")
    backup_db = tmp_path / "private-backups" / f"backup-{manifest.backup_id}" / "database.sqlite3"
    backup_db.write_bytes(backup_db.read_bytes() + b"corruption")

    with pytest.raises(BackupValidationError):
        manager.restore_backup(manifest.backup_id)

    assert _read_backup_values(db_path) == ["preserve-me"]


def test_restore_rolls_back_if_post_replace_validation_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db_path = tmp_path / "tawar.db"
    _initialize_database(db_path)
    manager = _new_manager(tmp_path, db_path)
    manifest = manager.create_backup()
    with connection_scope(db_path) as connection:
        connection.execute("DELETE FROM backup_probe")
        connection.execute("INSERT INTO backup_probe (value) VALUES ('original')")

    inspect_database = manager._inspect_database
    inspect_calls = 0

    def fail_post_replace(path: Path) -> dict[str, object]:
        nonlocal inspect_calls
        inspect_calls += 1
        if inspect_calls == 5:
            raise BackupValidationError("simulated post-replace verification failure")
        return inspect_database(path)

    monkeypatch.setattr(manager, "_inspect_database", fail_post_replace)
    with pytest.raises(BackupError, match="se recuperó la base anterior"):
        manager.restore_backup(manifest.backup_id)

    assert _read_backup_values(db_path) == ["original"]


def test_failed_rollback_replace_cleans_temporary_copy(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db_path = tmp_path / "tawar.db"
    _initialize_database(db_path)
    manager = _new_manager(tmp_path, db_path)
    manifest = manager.create_backup()
    with connection_scope(db_path) as connection:
        connection.execute("DELETE FROM backup_probe")
        connection.execute("INSERT INTO backup_probe (value) VALUES ('original')")

    inspect_database = manager._inspect_database
    inspect_calls = 0

    def fail_post_replace(path: Path) -> dict[str, object]:
        nonlocal inspect_calls
        inspect_calls += 1
        if inspect_calls == 5:
            raise BackupValidationError("simulated post-replace verification failure")
        return inspect_database(path)

    monkeypatch.setattr(manager, "_inspect_database", fail_post_replace)
    real_replace = backup_module.os.replace
    replace_calls = 0

    def fail_rollback_replace(source: Path, target: Path) -> None:
        nonlocal replace_calls
        replace_calls += 1
        if replace_calls == 1:
            real_replace(source, target)
            return
        raise OSError("simulated rollback replace failure")

    monkeypatch.setattr(backup_module.os, "replace", fail_rollback_replace)

    with pytest.raises(BackupError, match="recuperación automática"):
        manager.restore_backup(manifest.backup_id)

    assert not list(tmp_path.glob(".tawar.db.restore-*.tmp"))
    assert db_path.is_file()


def test_restore_is_refused_when_server_lock_or_transaction_is_active(tmp_path: Path) -> None:
    db_path = tmp_path / "tawar.db"
    _initialize_database(db_path)
    manager = _new_manager(tmp_path, db_path)
    manifest = manager.create_backup()
    writer = create_connection(db_path)
    writer.execute("BEGIN IMMEDIATE")
    writer.execute("INSERT INTO backup_probe (value) VALUES ('pending')")
    try:
        with DatabaseFileLock(
            instance_lock_path(db_path),
            "iniciar Tawara",
            allow_same_process_reentry=True,
        ):
            with pytest.raises(DatabaseBusyError, match="Tawara está activo"):
                manager.restore_backup(manifest.backup_id)
    finally:
        writer.execute("ROLLBACK")
        writer.close()
    assert _read_backup_values(db_path) == ["stable"]


def test_restore_cancels_when_an_external_writer_has_a_pending_transaction(
    tmp_path: Path,
) -> None:
    db_path = tmp_path / "tawar.db"
    _initialize_database(db_path)
    manager = _new_manager(tmp_path, db_path)
    manifest = manager.create_backup()
    writer = create_connection(db_path)
    writer.execute("BEGIN IMMEDIATE")
    writer.execute("INSERT INTO backup_probe (value) VALUES ('pending')")
    try:
        with pytest.raises(BackupError, match="preservó"):
            manager.restore_backup(manifest.backup_id)
        assert writer.in_transaction
    finally:
        writer.execute("ROLLBACK")
        writer.close()

    assert _read_backup_values(db_path) == ["stable"]


def test_restore_cancels_if_preventive_backup_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db_path = tmp_path / "tawar.db"
    _initialize_database(db_path)
    manager = _new_manager(tmp_path, db_path)
    manifest = manager.create_backup()
    with connection_scope(db_path) as connection:
        connection.execute("DELETE FROM backup_probe")
        connection.execute("INSERT INTO backup_probe (value) VALUES ('preserve-me')")

    def fail_preventive_backup() -> None:
        raise BackupError("simulated preventive backup failure")

    monkeypatch.setattr(manager, "_create_backup_unlocked", fail_preventive_backup)
    with pytest.raises(BackupError, match="preventive backup failure"):
        manager.restore_backup(manifest.backup_id)

    assert _read_backup_values(db_path) == ["preserve-me"]


def test_atomic_replace_failure_preserves_original_database(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db_path = tmp_path / "tawar.db"
    _initialize_database(db_path)
    manager = _new_manager(tmp_path, db_path)
    manifest = manager.create_backup()
    with connection_scope(db_path) as connection:
        connection.execute("DELETE FROM backup_probe")
        connection.execute("INSERT INTO backup_probe (value) VALUES ('original')")

    def fail_replace(source: Path, target: Path) -> None:
        raise OSError("simulated replace failure")

    monkeypatch.setattr(backup_module.os, "replace", fail_replace)
    with pytest.raises(BackupError, match="preservó"):
        manager.restore_backup(manifest.backup_id)

    assert _read_backup_values(db_path) == ["original"]


def test_last_valid_backup_cannot_be_deleted(tmp_path: Path) -> None:
    db_path = tmp_path / "tawar.db"
    _initialize_database(db_path)
    manager = _new_manager(tmp_path, db_path)
    first = manager.create_backup()
    second = manager.create_backup()

    manager.delete_backup(first.backup_id)
    with pytest.raises(BackupError, match="último backup válido"):
        manager.delete_backup(second.backup_id)


def test_insufficient_space_does_not_publish_partial_backup(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db_path = tmp_path / "tawar.db"
    _initialize_database(db_path)
    manager = _new_manager(tmp_path, db_path)
    monkeypatch.setattr(
        backup_module.shutil,
        "disk_usage",
        lambda _path: SimpleNamespace(free=0),
    )

    with pytest.raises(BackupError, match="Espacio insuficiente"):
        manager.create_backup()

    backup_root = tmp_path / "private-backups"
    assert not list(backup_root.glob("backup-*"))
    assert not list(backup_root.glob(".incomplete-*"))


def test_backup_directory_write_error_is_reported(tmp_path: Path) -> None:
    db_path = tmp_path / "tawar.db"
    _initialize_database(db_path)
    backup_path = tmp_path / "not-a-directory"
    backup_path.write_text("occupied", encoding="utf-8")
    manager = SqliteBackupManager(db_path, backup_path)

    with pytest.raises(BackupError):
        manager.create_backup()


def test_instance_lock_excludes_another_process(tmp_path: Path) -> None:
    db_path = tmp_path / "tawar.db"
    lock_path = instance_lock_path(db_path)
    source_dir = Path(__file__).parents[2] / "src"
    script = (
        "import sys\n"
        "from pathlib import Path\n"
        "from tawar.infrastructure.db.locks import DatabaseBusyError, DatabaseFileLock\n"
        "try:\n"
        "    with DatabaseFileLock(Path(sys.argv[1]), 'test lock'):\n"
        "        pass\n"
        "except DatabaseBusyError:\n"
        "    sys.exit(7)\n"
    )
    env = os.environ.copy()
    env["PYTHONPATH"] = str(source_dir) + os.pathsep + env.get("PYTHONPATH", "")

    with DatabaseFileLock(lock_path, "iniciar Tawara", allow_same_process_reentry=True):
        result = subprocess.run(
            [sys.executable, "-c", script, str(lock_path)],
            capture_output=True,
            check=False,
            env=env,
            timeout=10,
        )

    assert result.returncode == 7, result.stderr.decode(errors="replace")
