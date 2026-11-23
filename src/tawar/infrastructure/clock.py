"""Implementación de reloj (Clock) para el sistema.

Todo se almacena en UTC ISO-8601; la hora local solo se proyecta para la vista.
"""

from datetime import UTC, datetime
from zoneinfo import ZoneInfo


class SystemClock:
    """Reloj del sistema real basado en el reloj del sistema operativo."""

    def now_utc(self) -> datetime:
        """Retorna la fecha/hora actual en UTC con tzinfo consciente."""
        return datetime.now(UTC)

    def to_local_string(
        self,
        dt: datetime,
        timezone_str: str = "America/Caracas",
        fmt: str = "%Y-%m-%d %H:%M:%S",
    ) -> str:
        """Proyecta un datetime UTC a la zona horaria especificada."""
        tz = ZoneInfo(timezone_str)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=UTC)
        return dt.astimezone(tz).strftime(fmt)


class FakeClock:
    """Reloj simulado para pruebas deterministas."""

    def __init__(self, initial_time: datetime | None = None) -> None:
        if initial_time is not None:
            if initial_time.tzinfo is None:
                self._current_time = initial_time.replace(tzinfo=UTC)
            else:
                self._current_time = initial_time.astimezone(UTC)
        else:
            self._current_time = datetime(2026, 11, 23, 12, 0, 0, tzinfo=UTC)

    def now_utc(self) -> datetime:
        return self._current_time

    def set_time(self, new_time: datetime) -> None:
        if new_time.tzinfo is None:
            self._current_time = new_time.replace(tzinfo=UTC)
        else:
            self._current_time = new_time.astimezone(UTC)

    def to_local_string(
        self,
        dt: datetime,
        timezone_str: str = "America/Caracas",
        fmt: str = "%Y-%m-%d %H:%M:%S",
    ) -> str:
        tz = ZoneInfo(timezone_str)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=UTC)
        return dt.astimezone(tz).strftime(fmt)
