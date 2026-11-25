"""Unidad de trabajo (Unit of Work) para SQLite.

Maneja transacciones explícitas:
- immediate=True: BEGIN IMMEDIATE (escrituras seguras contra bloqueos y concurrencia)
- immediate=False: BEGIN (lecturas consistentes)
Rechaza transacciones anidadas, realiza COMMIT al salir sin error y ROLLBACK en caso de excepción.
"""

import sqlite3
from collections.abc import Generator
from contextlib import contextmanager
from typing import Any


class SqliteUnitOfWork:
    """Implementación de UnitOfWorkPort para SQLite."""

    def __init__(self, connection: sqlite3.Connection) -> None:
        self._conn = connection

    @property
    def connection(self) -> sqlite3.Connection:
        """Retorna la conexión SQLite subyacente para repositorios."""
        return self._conn

    @contextmanager
    def transaction(self, immediate: bool = True) -> Generator[None, Any, None]:
        """Abre un bloque de transacción explícito."""
        if self._conn.in_transaction:
            raise RuntimeError("No se permiten transacciones anidadas en la misma conexión.")

        sql_begin = "BEGIN IMMEDIATE" if immediate else "BEGIN"
        self._conn.execute(sql_begin)
        try:
            yield
            self._conn.execute("COMMIT")
        except BaseException:
            self._conn.execute("ROLLBACK")
            raise
