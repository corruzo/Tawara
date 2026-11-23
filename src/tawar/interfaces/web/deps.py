"""Inyección de dependencias para los endpoints web de FastAPI."""

import sqlite3
from typing import cast

from fastapi import Request

from tawar.application.ports import ClockPort
from tawar.config import Config


def get_config(request: Request) -> Config:
    """Obtiene la configuración inmutable de la aplicación."""
    return cast(Config, request.app.state.config)


def get_clock(request: Request) -> ClockPort:
    """Obtiene la instancia de Clock."""
    return cast(ClockPort, request.app.state.clock)


def get_db_connection(request: Request) -> sqlite3.Connection:
    """Obtiene la conexión a la base de datos SQLite."""
    return cast(sqlite3.Connection, request.app.state.db_connection)
