"""Repositorio SQLite para metadatos de la aplicación."""

import sqlite3

from tawar.application.ports import AppMetaRepositoryPort


class SqliteAppMetaRepository(AppMetaRepositoryPort):
    """Implementa acceso a la tabla app_meta."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    def get(self, key: str) -> str | None:
        cursor = self._conn.cursor()
        cursor.execute("SELECT value FROM app_meta WHERE key = ?", (key,))
        row = cursor.fetchone()
        cursor.close()
        return str(row["value"]) if row else None

    def set(self, key: str, value: str) -> None:
        cursor = self._conn.cursor()
        cursor.execute(
            """
            INSERT INTO app_meta (key, value) VALUES (?, ?)
            ON CONFLICT(key) DO UPDATE SET value = excluded.value;
            """,
            (key, value),
        )
        cursor.close()
