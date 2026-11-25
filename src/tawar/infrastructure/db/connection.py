"""Fábrica de conexiones SQLite con configuración de robustez e integridad.

PRAGMAs aplicados:
- journal_mode=WAL
- synchronous=FULL
- foreign_keys=ON
- busy_timeout=5000
"""

import sqlite3
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path


def create_connection(db_path: Path | str) -> sqlite3.Connection:
    """Crea y configura una conexión SQLite con isolation_level=None y PRAGMAs robustos."""
    path_str = str(db_path)
    if path_str != ":memory:":
        target_path = Path(path_str)
        target_path.parent.mkdir(parents=True, exist_ok=True)

    conn = sqlite3.connect(
        path_str,
        isolation_level=None,  # Control manual explícito de transacciones
        timeout=5.0,
        # FastAPI may move a synchronous route between worker threads. A connection is
        # scoped to one request and is never shared with another request.
        check_same_thread=False,
    )
    conn.row_factory = sqlite3.Row

    # Configuración de robustez
    cursor = conn.cursor()
    cursor.execute("PRAGMA journal_mode=WAL;")
    cursor.execute("PRAGMA synchronous=FULL;")
    cursor.execute("PRAGMA foreign_keys=ON;")
    cursor.execute("PRAGMA busy_timeout=5000;")
    cursor.close()

    return conn


@contextmanager
def connection_scope(db_path: Path | str) -> Generator[sqlite3.Connection, None, None]:
    """Abre una conexión configurada y garantiza su cierre al salir del ámbito."""
    conn = create_connection(db_path)
    try:
        yield conn
    finally:
        conn.close()
