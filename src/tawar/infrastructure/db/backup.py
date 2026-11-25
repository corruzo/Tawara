"""Creación, verificación y restauración segura de backups SQLite."""

import hashlib
import importlib.metadata
import json
import os
import shutil
import sqlite3
import stat
import uuid
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from tawar.infrastructure.db.connection import connection_scope, create_connection
from tawar.infrastructure.db.locks import (
    DatabaseFileLock,
    instance_lock_path,
    maintenance_lock_path,
)
from tawar.infrastructure.db.migrator import (
    MigrationChecksumMismatchError,
    MigrationExecutionError,
    Migrator,
)
from tawar.infrastructure.repositories.audit_log import SqliteAuditLog

BACKUP_FORMAT = "tawar-sqlite-backup"
BACKUP_FORMAT_VERSION = 1
MANIFEST_FILENAME = "manifest.json"
DATABASE_FILENAME = "database.sqlite3"
_MANIFEST_KEYS = {
    "format",
    "format_version",
    "backup_id",
    "created_at_utc",
    "tawar_version",
    "installation_id",
    "schema_version",
    "database_file",
    "database_size_bytes",
    "database_sha256",
    "sqlite_version",
    "integrity_check",
    "foreign_key_violations",
}


class BackupError(RuntimeError):
    """Error operacional al administrar un backup."""


class BackupValidationError(BackupError):
    """El backup no supera las comprobaciones de formato o integridad."""


class BackupNotFoundError(BackupError):
    """El identificador no corresponde a un backup finalizado."""


@dataclass(frozen=True)
class BackupManifest:
    """Metadatos portables de una copia verificada."""

    format: str
    format_version: int
    backup_id: str
    created_at_utc: str
    tawar_version: str
    installation_id: str
    schema_version: int
    database_file: str
    database_size_bytes: int
    database_sha256: str
    sqlite_version: str
    integrity_check: str
    foreign_key_violations: int

    def to_json(self) -> str:
        """Serializa el manifiesto con orden estable y sin información secreta."""
        return json.dumps(asdict(self), ensure_ascii=True, indent=2, sort_keys=True) + "\n"


@dataclass(frozen=True)
class BackupSummary:
    """Resultado para mostrar un backup válido o un directorio final inválido."""

    backup_id: str
    valid: bool
    manifest: BackupManifest | None
    error: str | None = None


@dataclass(frozen=True)
class RestoreResult:
    """Resultado de una restauración y su respaldo preventivo."""

    restored_backup_id: str
    preventive_backup_id: str | None
    schema_version: int


class SqliteBackupManager:
    """Administra copias offline y restauraciones para una instalación Tawara."""

    def __init__(self, db_path: Path, backup_dir: Path) -> None:
        self._db_path = db_path
        self._backup_dir = backup_dir

    def create_backup(self) -> BackupManifest:
        """Crea un snapshot consistente mediante la API de backup de SQLite."""
        with DatabaseFileLock(
            maintenance_lock_path(self._db_path),
            "crear un backup",
        ):
            try:
                return self._create_backup_unlocked()
            except BackupError:
                raise
            except (OSError, sqlite3.Error) as exc:
                raise BackupError(
                    "No se pudo completar el backup; revise espacio y permisos."
                ) from exc

    def list_backups(self) -> list[BackupSummary]:
        """Lista solo los directorios finalizados y reporta copias inválidas."""
        with DatabaseFileLock(
            maintenance_lock_path(self._db_path),
            "listar backups",
        ):
            return self._list_backups_unlocked()

    def validate_backup(self, backup_id: str) -> BackupManifest:
        """Valida estructura, checksum, esquema, integridad SQLite y claves foráneas."""
        with DatabaseFileLock(
            maintenance_lock_path(self._db_path),
            "validar un backup",
        ):
            return self._validate_backup_unlocked(backup_id)

    def delete_backup(self, backup_id: str) -> None:
        """Elimina una copia válida, pero nunca la última copia válida disponible."""
        with DatabaseFileLock(
            maintenance_lock_path(self._db_path),
            "eliminar un backup",
        ):
            manifest = self._validate_backup_unlocked(backup_id)
            valid_backups = [item for item in self._list_backups_unlocked() if item.valid]
            if len(valid_backups) <= 1:
                raise BackupError("No se puede eliminar el último backup válido.")
            directory = self._backup_directory(manifest.backup_id)
            try:
                shutil.rmtree(directory)
            except OSError as exc:
                raise BackupError("No se pudo eliminar el backup.") from exc

    def restore_backup(self, backup_id: str) -> RestoreResult:
        """Restaura un backup tras validar, respaldar y preparar una base en staging."""
        with DatabaseFileLock(
            instance_lock_path(self._db_path),
            "restaurar la base de datos",
            reject_same_process_reentry=True,
        ):
            with DatabaseFileLock(
                maintenance_lock_path(self._db_path),
                "restaurar la base de datos",
            ):
                try:
                    return self._restore_backup_unlocked(backup_id)
                except BackupError:
                    raise
                except (OSError, sqlite3.Error) as exc:
                    raise BackupError(
                        "No se pudo completar la restauración; la base original se preservó "
                        "si el reemplazo atómico no se había realizado."
                    ) from exc

    def _restore_backup_unlocked(self, backup_id: str) -> RestoreResult:
        manifest = self._validate_backup_unlocked(backup_id)
        had_database = self._db_path.exists() or self._db_path.is_symlink()
        if had_database and (self._db_path.is_symlink() or not self._db_path.is_file()):
            raise BackupError("La ruta de la base de datos no es un archivo regular.")

        preventive_manifest: BackupManifest | None = None
        if had_database:
            preventive_manifest = self._create_backup_unlocked()

        self._db_path.parent.mkdir(parents=True, exist_ok=True)
        stage_path = self._stage_restored_database(manifest)
        replaced = False
        rollback_path: Path | None = None
        try:
            if had_database:
                self._prepare_active_database_for_replace()
            os.replace(stage_path, self._db_path)
            replaced = True
            with connection_scope(self._db_path) as restored_conn:
                SqliteAuditLog(restored_conn).record(
                    "database_restored",
                    user_id=None,
                    details={
                        "backup_id": manifest.backup_id,
                        "preventive_backup_id": (
                            preventive_manifest.backup_id if preventive_manifest else None
                        ),
                    },
                    device_id="local-cli",
                    ip="127.0.0.1",
                )
            restored_details = self._inspect_database(self._db_path)
        except (OSError, sqlite3.Error, BackupError) as exc:
            if replaced and preventive_manifest is not None:
                try:
                    rollback_path = self._stage_restored_database(preventive_manifest)
                    os.replace(rollback_path, self._db_path)
                    self._inspect_database(self._db_path)
                except (OSError, sqlite3.Error, BackupError) as rollback_exc:
                    if rollback_path is not None and rollback_path.exists():
                        try:
                            rollback_path.unlink()
                        except OSError:
                            pass
                    raise BackupError(
                        "Falló la verificación posterior y no se pudo completar la "
                        f"recuperación automática. Conserve el backup preventivo "
                        f"{preventive_manifest.backup_id}."
                    ) from rollback_exc
                finally:
                    if rollback_path is not None and rollback_path.exists():
                        try:
                            rollback_path.unlink()
                        except OSError:
                            pass
                raise BackupError(
                    "La verificación posterior falló; se recuperó la base anterior "
                    f"desde el backup preventivo {preventive_manifest.backup_id}."
                ) from exc
            if replaced and not had_database:
                raise BackupError(
                    "La verificación posterior falló después de restaurar; no existía "
                    "una base previa para recuperación automática."
                ) from exc
            raise BackupError(
                "No se pudo restaurar el backup; la base de datos existente se preservó."
            ) from exc
        finally:
            if stage_path.exists():
                stage_path.unlink()

        return RestoreResult(
            restored_backup_id=manifest.backup_id,
            preventive_backup_id=(
                preventive_manifest.backup_id if preventive_manifest is not None else None
            ),
            schema_version=restored_details["schema_version"],
        )

    def _stage_restored_database(self, manifest: BackupManifest) -> Path:
        source_database = self._backup_directory(manifest.backup_id) / DATABASE_FILENAME
        stage_path = self._db_path.with_name(
            f".{self._db_path.name}.restore-{uuid.uuid4().hex}.tmp"
        )
        stage_created = False
        try:
            with source_database.open("rb") as source:
                with stage_path.open("xb") as target:
                    stage_created = True
                    shutil.copyfileobj(source, target, length=1024 * 1024)
                    target.flush()
                    os.fsync(target.fileno())
            self._set_file_permissions(stage_path)
            if (
                stage_path.stat().st_size != manifest.database_size_bytes
                or self._sha256_file(stage_path) != manifest.database_sha256
            ):
                raise BackupValidationError("La copia temporal no coincide con el backup validado.")
            with connection_scope(stage_path) as connection:
                Migrator(connection).run_migrations()
                checkpoint = connection.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()
                if checkpoint is None or int(checkpoint[0]) != 0:
                    raise BackupError("No se pudo cerrar el WAL de la base preparada.")
                journal_mode = connection.execute("PRAGMA journal_mode=DELETE").fetchone()
                if journal_mode is None or str(journal_mode[0]).lower() != "delete":
                    raise BackupError("No se pudo preparar el reemplazo de la base.")
        except (
            OSError,
            sqlite3.Error,
            MigrationChecksumMismatchError,
            MigrationExecutionError,
        ) as exc:
            if stage_created and stage_path.exists():
                stage_path.unlink()
            raise BackupError("No se pudo preparar la base restaurada.") from exc
        except BackupError:
            if stage_created and stage_path.exists():
                stage_path.unlink()
            raise

        try:
            for suffix in ("-wal", "-shm"):
                sidecar = Path(f"{stage_path}{suffix}")
                if sidecar.exists():
                    sidecar.unlink()
            self._inspect_database(stage_path)
        except (OSError, sqlite3.Error, BackupError):
            if stage_created and stage_path.exists():
                stage_path.unlink()
            raise
        return stage_path

    def _prepare_active_database_for_replace(self) -> None:
        if self._db_path.is_symlink() or not self._db_path.is_file():
            raise BackupError("La base activa no es un archivo regular.")
        connection = create_connection(self._db_path)
        try:
            checkpoint = connection.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()
            if checkpoint is None or int(checkpoint[0]) != 0:
                raise BackupError("Hay conexiones SQLite activas; no se puede restaurar.")
            journal_mode = connection.execute("PRAGMA journal_mode=DELETE").fetchone()
            if journal_mode is None or str(journal_mode[0]).lower() != "delete":
                raise BackupError("No se pudo cerrar el WAL de la base activa.")
        finally:
            connection.close()

        for suffix in ("-wal", "-shm"):
            if Path(f"{self._db_path}{suffix}").exists():
                raise BackupError("Quedaron archivos WAL/SHM abiertos; se canceló la restauración.")

    def _create_backup_unlocked(self) -> BackupManifest:
        self._ensure_active_database()
        root = self._ensure_backup_directory()
        backup_id = str(uuid.uuid4())
        staging = root / f".incomplete-{backup_id}"
        final_directory = root / f"backup-{backup_id}"
        published = False
        staging_created = False
        try:
            staging.mkdir(mode=0o700)
            staging_created = True
            self._set_directory_permissions(staging)
            database_path = staging / DATABASE_FILENAME
            source = sqlite3.connect(str(self._db_path), timeout=5.0, isolation_level=None)
            destination: sqlite3.Connection | None = None
            try:
                source.execute("PRAGMA busy_timeout=5000")
                source.execute("PRAGMA query_only=ON")
                page_count = int(source.execute("PRAGMA page_count").fetchone()[0])
                page_size = int(source.execute("PRAGMA page_size").fetchone()[0])
                required_space = page_count * page_size + 1024 * 1024
                if shutil.disk_usage(root).free < required_space:
                    raise BackupError("Espacio insuficiente para crear el backup.")
                destination = sqlite3.connect(str(database_path), isolation_level=None)
                destination.execute("PRAGMA synchronous=FULL")
                source.backup(destination, pages=128, sleep=0.05)
                checkpoint = destination.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()
                if checkpoint is None or int(checkpoint[0]) != 0:
                    raise BackupError("No se pudo cerrar el WAL del snapshot de backup.")
                journal_mode = destination.execute("PRAGMA journal_mode=DELETE").fetchone()
                if journal_mode is None or str(journal_mode[0]).lower() != "delete":
                    raise BackupError("No se pudo preparar el snapshot de backup sin sidecars.")
            finally:
                if destination is not None:
                    destination.close()
                source.close()

            for suffix in ("-wal", "-shm"):
                sidecar = Path(f"{database_path}{suffix}")
                if sidecar.exists():
                    try:
                        sidecar.unlink()
                    except OSError as exc:
                        raise BackupError(
                            "No se pudo retirar un sidecar del snapshot de backup."
                        ) from exc

            self._set_file_permissions(database_path)
            self._sync_file(database_path)
            details = self._inspect_database(database_path)
            size_bytes = database_path.stat().st_size
            manifest = BackupManifest(
                format=BACKUP_FORMAT,
                format_version=BACKUP_FORMAT_VERSION,
                backup_id=backup_id,
                created_at_utc=datetime.now(UTC).isoformat(),
                tawar_version=self._get_tawar_version(),
                installation_id=details["installation_id"],
                schema_version=details["schema_version"],
                database_file=DATABASE_FILENAME,
                database_size_bytes=size_bytes,
                database_sha256=self._sha256_file(database_path),
                sqlite_version=details["sqlite_version"],
                integrity_check="ok",
                foreign_key_violations=0,
            )
            manifest_path = staging / MANIFEST_FILENAME
            with manifest_path.open("x", encoding="utf-8", newline="\n") as file:
                file.write(manifest.to_json())
                file.flush()
                os.fsync(file.fileno())
            self._set_file_permissions(manifest_path)
            self._sync_directory(staging)
            if final_directory.exists() or final_directory.is_symlink():
                raise BackupError("El identificador único del backup ya existe.")
            staging.rename(final_directory)
            published = True
            self._sync_directory(root)
            try:
                validated = self._validate_backup_unlocked(backup_id)
            except BackupError:
                if final_directory.exists():
                    try:
                        shutil.rmtree(final_directory)
                    except OSError as exc:
                        raise BackupError(
                            "La validación post-publicación falló y no se pudo retirar "
                            "el directorio de backup inválido."
                        ) from exc
                published = False
                raise
            return validated
        except BackupError:
            raise
        except (OSError, sqlite3.Error) as exc:
            raise BackupError("No se pudo completar el backup; revise espacio y permisos.") from exc
        finally:
            if not published and staging_created and staging.exists():
                try:
                    shutil.rmtree(staging)
                except OSError as exc:
                    raise BackupError(
                        "Falló la operación y no se pudo retirar el directorio temporal "
                        f"{staging.name}."
                    ) from exc

    def _list_backups_unlocked(self) -> list[BackupSummary]:
        root = self._ensure_backup_directory(create=False)
        if not root.exists():
            return []
        summaries: list[BackupSummary] = []
        try:
            directories = sorted(root.iterdir(), key=lambda item: item.name)
        except OSError as exc:
            raise BackupError("No se pudo leer el directorio de backups.") from exc
        for directory in directories:
            if not directory.name.startswith("backup-"):
                continue
            backup_id = directory.name.removeprefix("backup-")
            try:
                manifest = self._validate_backup_unlocked(backup_id)
            except BackupError as exc:
                summaries.append(
                    BackupSummary(
                        backup_id=backup_id,
                        valid=False,
                        manifest=None,
                        error=str(exc),
                    )
                )
            else:
                summaries.append(
                    BackupSummary(
                        backup_id=manifest.backup_id,
                        valid=True,
                        manifest=manifest,
                    )
                )
        return summaries

    def _validate_backup_unlocked(self, backup_id: str) -> BackupManifest:
        directory = self._backup_directory(backup_id)
        if directory.is_symlink() or not directory.is_dir():
            raise BackupNotFoundError("No se encontró un backup finalizado con ese identificador.")
        try:
            entries = {entry.name: entry for entry in directory.iterdir()}
        except OSError as exc:
            raise BackupValidationError(
                "No se pudo inspeccionar la estructura del backup."
            ) from exc
        if set(entries) != {MANIFEST_FILENAME, DATABASE_FILENAME}:
            raise BackupValidationError(
                "El backup contiene archivos extra o falta la estructura esperada."
            )
        for entry in entries.values():
            if entry.is_symlink() or not entry.is_file():
                raise BackupValidationError("El backup contiene rutas no válidas.")
        manifest_path = directory / MANIFEST_FILENAME
        database_path = directory / DATABASE_FILENAME
        if (
            manifest_path.is_symlink()
            or database_path.is_symlink()
            or not manifest_path.is_file()
            or not database_path.is_file()
        ):
            raise BackupValidationError("El backup está incompleto o contiene rutas no válidas.")
        manifest = self._read_manifest(manifest_path)
        self._validate_manifest(manifest, backup_id)
        try:
            size = database_path.stat().st_size
        except OSError as exc:
            raise BackupValidationError("No se pudo leer el archivo de base de datos.") from exc
        if size != manifest.database_size_bytes:
            raise BackupValidationError("El tamaño del archivo no coincide con el manifiesto.")
        if self._sha256_file(database_path) != manifest.database_sha256:
            raise BackupValidationError("El checksum SHA-256 del archivo no coincide.")
        details = self._inspect_database(database_path)
        if details["schema_version"] != manifest.schema_version:
            raise BackupValidationError("La versión del esquema no coincide con el manifiesto.")
        if details["installation_id"] != manifest.installation_id:
            raise BackupValidationError("La instalación no coincide con el manifiesto.")
        if manifest.integrity_check != "ok" or manifest.foreign_key_violations != 0:
            raise BackupValidationError("El manifiesto no acredita una verificación íntegra.")
        return manifest

    def _backup_directory(self, backup_id: str) -> Path:
        self._validate_backup_id(backup_id)
        return self._ensure_backup_directory(create=False) / f"backup-{backup_id}"

    def _ensure_backup_directory(self, *, create: bool = True) -> Path:
        if self._backup_dir.is_symlink():
            raise BackupError("El directorio de backups no puede ser un enlace simbólico.")
        resolved = self._backup_dir.resolve()
        static_dir = Path(__file__).resolve().parents[2] / "interfaces" / "web" / "static"
        if resolved == static_dir or static_dir in resolved.parents:
            raise BackupError("El directorio de backups no puede estar bajo archivos web públicos.")
        if create:
            existed = resolved.exists()
            resolved.mkdir(parents=True, exist_ok=True, mode=0o700)
            if os.name != "nt":
                if existed and stat.S_IMODE(resolved.stat().st_mode) & 0o077:
                    raise BackupError(
                        "El directorio existente debe tener permisos privados (modo 0700)."
                    )
                if not existed:
                    self._set_directory_permissions(resolved)
        return resolved

    def _ensure_active_database(self) -> None:
        if self._db_path.is_symlink() or not self._db_path.is_file():
            raise BackupError("No se encontró una base de datos regular para respaldar.")

    @staticmethod
    def _set_directory_permissions(path: Path) -> None:
        if os.name != "nt":
            os.chmod(path, 0o700)

    @staticmethod
    def _set_file_permissions(path: Path) -> None:
        if os.name != "nt":
            os.chmod(path, 0o600)

    @staticmethod
    def _sync_file(path: Path) -> None:
        with path.open("r+b") as file:
            file.flush()
            os.fsync(file.fileno())

    @staticmethod
    def _sync_directory(path: Path) -> None:
        if os.name != "nt":
            descriptor = os.open(path, os.O_RDONLY)
            try:
                os.fsync(descriptor)
            finally:
                os.close(descriptor)

    @staticmethod
    def _get_tawar_version() -> str:
        try:
            return importlib.metadata.version("tawar")
        except importlib.metadata.PackageNotFoundError:
            return "unknown"

    @staticmethod
    def _sha256_file(path: Path) -> str:
        digest = hashlib.sha256()
        with path.open("rb") as file:
            for block in iter(lambda: file.read(1024 * 1024), b""):
                digest.update(block)
        return digest.hexdigest()

    @staticmethod
    def _validate_backup_id(backup_id: str) -> None:
        if not isinstance(backup_id, str):
            raise BackupNotFoundError("El identificador de backup no es válido.")
        try:
            parsed = uuid.UUID(backup_id)
        except (ValueError, AttributeError) as exc:
            raise BackupNotFoundError("El identificador de backup no es válido.") from exc
        if str(parsed) != backup_id:
            raise BackupNotFoundError("El identificador de backup no es válido.")

    def _read_manifest(self, path: Path) -> BackupManifest:
        try:
            if path.stat().st_size > 64 * 1024:
                raise BackupValidationError("El manifiesto excede el tamaño permitido.")
            data: Any = json.loads(
                path.read_text(encoding="utf-8"),
                object_pairs_hook=self._reject_duplicate_keys,
            )
        except BackupValidationError:
            raise
        except (OSError, UnicodeError, json.JSONDecodeError, ValueError) as exc:
            raise BackupValidationError("El manifiesto falta o no es JSON válido.") from exc
        if not isinstance(data, dict) or set(data) != _MANIFEST_KEYS:
            raise BackupValidationError("El manifiesto tiene campos ausentes o desconocidos.")
        try:
            manifest = BackupManifest(**data)
        except TypeError as exc:
            raise BackupValidationError("El manifiesto tiene una estructura inválida.") from exc
        self._validate_manifest(manifest, manifest.backup_id)
        return manifest

    @staticmethod
    def _reject_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        result: dict[str, Any] = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("duplicate key")
            result[key] = value
        return result

    def _validate_manifest(self, manifest: BackupManifest, expected_id: str) -> None:
        self._validate_backup_id(expected_id)
        self._validate_backup_id(manifest.backup_id)
        if manifest.backup_id != expected_id:
            raise BackupValidationError("El identificador no coincide con el manifiesto.")
        if not isinstance(manifest.created_at_utc, str):
            raise BackupValidationError("Fecha de creación inválida.")
        if manifest.format != BACKUP_FORMAT or type(manifest.format_version) is not int:
            raise BackupValidationError("Formato de backup no compatible.")
        if manifest.format_version != BACKUP_FORMAT_VERSION:
            raise BackupValidationError("Versión de manifiesto no compatible.")
        try:
            timestamp = datetime.fromisoformat(manifest.created_at_utc)
            installation_id = uuid.UUID(manifest.installation_id)
        except (ValueError, TypeError, AttributeError) as exc:
            raise BackupValidationError("Fecha o identidad de instalación inválida.") from exc
        if (
            timestamp.tzinfo is None
            or timestamp.utcoffset() is None
            or timestamp.utcoffset() != UTC.utcoffset(timestamp)
        ):
            raise BackupValidationError("La fecha del manifiesto debe estar expresada en UTC.")
        if str(installation_id) != manifest.installation_id:
            raise BackupValidationError("Identidad de instalación inválida.")
        if (
            not isinstance(manifest.tawar_version, str)
            or not manifest.tawar_version
            or len(manifest.tawar_version) > 100
        ):
            raise BackupValidationError("Versión de Tawara inválida.")
        if (
            type(manifest.schema_version) is not int
            or manifest.schema_version < 1
            or type(manifest.database_size_bytes) is not int
            or manifest.database_size_bytes <= 0
            or type(manifest.foreign_key_violations) is not int
        ):
            raise BackupValidationError("Metadatos numéricos inválidos.")
        if (
            not isinstance(manifest.database_file, str)
            or manifest.database_file != DATABASE_FILENAME
        ):
            raise BackupValidationError("Nombre de archivo de base de datos no permitido.")
        if (
            not isinstance(manifest.database_sha256, str)
            or len(manifest.database_sha256) != 64
            or any(character not in "0123456789abcdef" for character in manifest.database_sha256)
        ):
            raise BackupValidationError("Checksum SHA-256 inválido.")
        if (
            not isinstance(manifest.sqlite_version, str)
            or not manifest.sqlite_version.strip()
            or len(manifest.sqlite_version) > 50
        ):
            raise BackupValidationError("Versión de SQLite inválida.")
        if (
            not isinstance(manifest.integrity_check, str)
            or manifest.integrity_check != "ok"
            or manifest.foreign_key_violations != 0
        ):
            raise BackupValidationError("El manifiesto no acredita una verificación íntegra.")
        latest_version = self._latest_schema_version()
        if manifest.schema_version > latest_version:
            raise BackupValidationError(
                "El backup requiere una versión de Tawara con migraciones más recientes."
            )

    @staticmethod
    def _migration_specs() -> dict[int, tuple[str, str]]:
        migrations_dir = Path(__file__).parent / "migrations"
        files = sorted(migrations_dir.glob("*.sql"), key=lambda item: item.name)
        specs: dict[int, tuple[str, str]] = {}
        for path in files:
            try:
                version = int(path.name.split("_", maxsplit=1)[0])
            except ValueError as exc:
                raise BackupValidationError("Nombre de migración local inválido.") from exc
            if version in specs:
                raise BackupValidationError("Hay versiones de migración duplicadas.")
            specs[version] = (path.name, hashlib.sha256(path.read_bytes()).hexdigest())
        if not specs or sorted(specs) != list(range(1, max(specs) + 1)):
            raise BackupValidationError("Las migraciones locales no forman una secuencia válida.")
        return specs

    def _latest_schema_version(self) -> int:
        return max(self._migration_specs())

    def _inspect_database(self, path: Path) -> dict[str, Any]:
        if path.is_symlink() or not path.is_file():
            raise BackupValidationError("El archivo SQLite no es regular.")
        connection: sqlite3.Connection | None = None
        try:
            uri = f"{path.resolve().as_uri()}?mode=ro"
            connection = sqlite3.connect(uri, uri=True, timeout=5.0)
            connection.row_factory = sqlite3.Row
            sqlite_version_row = connection.execute("SELECT sqlite_version()").fetchone()
            if sqlite_version_row is None:
                raise BackupValidationError("No se pudo determinar la versión de SQLite.")
            sqlite_version = str(sqlite_version_row[0]).strip()
            if not sqlite_version:
                raise BackupValidationError("Versión de SQLite inválida.")
            integrity_rows = connection.execute("PRAGMA integrity_check").fetchall()
            if [str(row[0]).lower() for row in integrity_rows] != ["ok"]:
                raise BackupValidationError("PRAGMA integrity_check detectó daños.")
            foreign_key_rows = connection.execute("PRAGMA foreign_key_check").fetchall()
            if foreign_key_rows:
                raise BackupValidationError(
                    "PRAGMA foreign_key_check detectó referencias inválidas."
                )

            tables = {
                str(row["name"])
                for row in connection.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'"
                ).fetchall()
            }
            if not {"schema_migrations", "app_meta"}.issubset(tables):
                raise BackupValidationError("El archivo no contiene el esquema Tawara esperado.")
            applied_rows = connection.execute(
                """
                SELECT version, name, checksum_sha256
                FROM schema_migrations
                ORDER BY version
                """
            ).fetchall()
            if not applied_rows:
                raise BackupValidationError("La base no contiene migraciones aplicadas.")
            applied = {
                int(row["version"]): (str(row["name"]), str(row["checksum_sha256"]))
                for row in applied_rows
            }
            schema_version = max(applied)
            if sorted(applied) != list(range(1, schema_version + 1)):
                raise BackupValidationError("La secuencia de migraciones aplicadas tiene huecos.")
            specs = self._migration_specs()
            if schema_version > max(specs):
                raise BackupValidationError("La base requiere una versión de Tawara más reciente.")
            for version, migration in applied.items():
                if specs.get(version) != migration:
                    raise BackupValidationError(
                        f"El checksum de la migración {version} no es compatible."
                    )
            metadata = connection.execute(
                "SELECT value FROM app_meta WHERE key='install_id'"
            ).fetchone()
            if metadata is None:
                raise BackupValidationError("Falta el identificador de instalación.")
            installation_id = str(metadata["value"])
            try:
                parsed_id = uuid.UUID(installation_id)
            except ValueError as exc:
                raise BackupValidationError("El identificador de instalación es inválido.") from exc
            if str(parsed_id) != installation_id:
                raise BackupValidationError("El identificador de instalación es inválido.")
            return {
                "schema_version": schema_version,
                "installation_id": installation_id,
                "sqlite_version": sqlite_version,
            }
        except BackupValidationError:
            raise
        except (sqlite3.Error, OSError, ValueError) as exc:
            raise BackupValidationError("No se pudo validar la base SQLite.") from exc
        finally:
            if connection is not None:
                connection.close()
