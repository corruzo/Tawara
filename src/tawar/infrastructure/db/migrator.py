"""Migrador de base de datos con verificación de checksums SHA-256.

Garantiza:
1. Las migraciones se aplican en orden secuencial según número prefijo.
2. Cada migración se ejecuta en su propia transacción atómica.
3. Si el archivo de una migración ya aplicada sufre modificaciones en su checksum,
   el arranque se aborta de inmediato con error explícito.
4. Si una migración falla, se revierte y se detiene la ejecución.
"""

import hashlib
import logging
import sqlite3
import uuid
from datetime import UTC, datetime
from pathlib import Path

logger = logging.getLogger(__name__)


class MigrationChecksumMismatchError(Exception):
    """Lanzada cuando una migración ya aplicada difiere de su checksum registrado."""


class MigrationExecutionError(Exception):
    """Lanzada cuando falla la ejecución de una migración SQL."""


class Migrator:
    """Aplica y verifica migraciones SQL en la base de datos."""

    def __init__(self, connection: sqlite3.Connection, migrations_dir: Path | None = None) -> None:
        self._conn = connection
        self._dir = migrations_dir or Path(__file__).parent / "migrations"

    def init_migration_table(self) -> None:
        """Crea la tabla de control de migraciones si no existe."""
        self._conn.execute("BEGIN IMMEDIATE")
        try:
            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS schema_migrations (
                    version INTEGER PRIMARY KEY,
                    name TEXT NOT NULL,
                    checksum_sha256 TEXT NOT NULL,
                    applied_at_utc TEXT NOT NULL
                );
                """
            )
            self._conn.execute("COMMIT")
        except Exception:
            self._conn.execute("ROLLBACK")
            raise

    def get_applied_migrations(self) -> dict[int, tuple[str, str]]:
        """Retorna {version: (name, checksum_sha256)} de las migraciones aplicadas."""
        self.init_migration_table()
        cursor = self._conn.cursor()
        cursor.execute(
            "SELECT version, name, checksum_sha256 FROM schema_migrations ORDER BY version ASC"
        )
        rows = cursor.fetchall()
        cursor.close()
        return {
            int(row["version"]): (str(row["name"]), str(row["checksum_sha256"])) for row in rows
        }

    def _ensure_app_metadata(self) -> None:
        """Garantiza la presencia de install_id y created_at_utc en app_meta."""
        cursor = self._conn.cursor()
        cursor.execute(
            "SELECT COUNT(*) as cnt FROM sqlite_master WHERE type='table' AND name='app_meta'"
        )
        if cursor.fetchone()["cnt"] == 0:
            cursor.close()
            return

        cursor.execute("SELECT key FROM app_meta WHERE key='install_id'")
        if not cursor.fetchone():
            new_id = str(uuid.uuid4())
            now_iso = datetime.now(UTC).isoformat()
            cursor.execute("INSERT INTO app_meta (key, value) VALUES ('install_id', ?)", (new_id,))
            cursor.execute(
                "INSERT INTO app_meta (key, value) VALUES ('created_at_utc', ?)", (now_iso,)
            )
        cursor.close()

    def run_migrations(self) -> list[str]:
        """Aplica todas las migraciones pendientes verificando checksums."""
        self.init_migration_table()
        applied = self.get_applied_migrations()

        migration_files = sorted(self._dir.glob("*.sql"), key=lambda p: p.name)
        newly_applied: list[str] = []

        for file_path in migration_files:
            prefix = file_path.name.split("_")[0]
            try:
                version = int(prefix)
            except ValueError as exc:
                raise ValueError(
                    f"El nombre del archivo de migración '{file_path.name}' "
                    "no tiene prefijo numérico válido."
                ) from exc

            content_bytes = file_path.read_bytes()
            current_checksum = hashlib.sha256(content_bytes).hexdigest()

            if version in applied:
                _, recorded_checksum = applied[version]
                if current_checksum != recorded_checksum:
                    raise MigrationChecksumMismatchError(
                        f"Integridad rota: la migración ya aplicada '{file_path.name}' "
                        f"(versión {version}) ha sido modificada. "
                        f"Checksum esperado: {recorded_checksum}, actual: {current_checksum}."
                    )
                continue

            # Aplicar migración pendiente en transacción aislada
            logger.info("Aplicando migración %s (versión %d)...", file_path.name, version)
            self._conn.execute("BEGIN IMMEDIATE")
            try:
                sql_script = file_path.read_text(encoding="utf-8")
                # Parsear sentencias SQL respetando bloques BEGIN ... END de triggers
                statements = []
                current_stmt: list[str] = []
                in_trigger = False

                for line in sql_script.splitlines():
                    clean_line = line.strip()
                    if not clean_line or clean_line.startswith("--"):
                        continue
                    current_stmt.append(line)
                    if "CREATE TRIGGER" in clean_line.upper():
                        in_trigger = True
                    if in_trigger:
                        if clean_line.upper() == "END;":
                            in_trigger = False
                            statements.append("\n".join(current_stmt))
                            current_stmt = []
                    else:
                        if clean_line.endswith(";"):
                            statements.append("\n".join(current_stmt))
                            current_stmt = []

                if current_stmt:
                    statements.append("\n".join(current_stmt))

                for stmt in statements:
                    cleaned = stmt.strip()
                    if cleaned:
                        self._conn.execute(cleaned)

                applied_at = datetime.now(UTC).isoformat()
                self._conn.execute(
                    """
                    INSERT INTO schema_migrations (version, name, checksum_sha256, applied_at_utc)
                    VALUES (?, ?, ?, ?);
                    """,
                    (version, file_path.name, current_checksum, applied_at),
                )

                # Si es la versión 1, asegurarse de inicializar metadatos
                if version == 1:
                    self._ensure_app_metadata()

                self._conn.execute("COMMIT")
                newly_applied.append(file_path.name)
            except Exception as exc:
                self._conn.execute("ROLLBACK")
                raise MigrationExecutionError(
                    f"Fallo al aplicar la migración '{file_path.name}': {exc}"
                ) from exc

        return newly_applied

    def get_current_schema_version(self) -> int:
        """Retorna la versión actual más alta de migración aplicada (o 0 si no hay ninguna)."""
        cursor = self._conn.cursor()
        cursor.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='schema_migrations'"
        )
        if cursor.fetchone() is None:
            cursor.close()
            return 0

        cursor.execute("SELECT COALESCE(MAX(version), 0) AS version FROM schema_migrations")
        row = cursor.fetchone()
        cursor.close()
        return int(row["version"])
