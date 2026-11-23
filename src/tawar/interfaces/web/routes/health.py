"""Rutas de estado y verificación de salud de TAWAR."""

import sqlite3
from typing import Any

from fastapi import APIRouter, Depends, Request

from tawar.application.ports import ClockPort
from tawar.infrastructure.db.migrator import Migrator
from tawar.interfaces.web.deps import get_clock, get_db_connection

router = APIRouter()


@router.get("/health")
def health_check(
    request: Request,
    conn: sqlite3.Connection = Depends(get_db_connection),
    clock: ClockPort = Depends(get_clock),
) -> Any:
    """Verifica el estado del servicio y la versión del esquema de base de datos."""
    db_status = "ok"
    schema_version = 0

    try:
        cursor = conn.cursor()
        cursor.execute("SELECT 1")
        cursor.fetchone()
        cursor.close()

        migrator = Migrator(conn)
        schema_version = migrator.get_current_schema_version()
    except Exception:
        db_status = "error"

    now_utc = clock.now_utc().isoformat()

    return {
        "status": "ok" if db_status == "ok" else "degraded",
        "database": db_status,
        "schema_version": schema_version,
        "timestamp_utc": now_utc,
    }
