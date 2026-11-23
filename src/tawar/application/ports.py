"""Puertos (interfaces/Protocol) de la capa de aplicación.

Definen los contratos que la infraestructura debe implementar.
"""

from contextlib import AbstractContextManager
from datetime import datetime
from typing import Protocol


class ClockPort(Protocol):
    """Puerto para obtención y manipulación de fecha/hora."""

    def now_utc(self) -> datetime:
        """Retorna la fecha y hora actual en UTC."""
        ...

    def to_local_string(self, dt: datetime, timezone_str: str) -> str:
        """Convierte una fecha UTC a cadena con formato local."""
        ...


class UnitOfWorkPort(Protocol):
    """Puerto para el manejo de transacciones."""

    def transaction(self, immediate: bool = True) -> AbstractContextManager[None]:
        """Context manager transaccional (BEGIN IMMEDIATE o BEGIN)."""
        ...
