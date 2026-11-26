"""Puertos (interfaces/Protocol) de la capa de aplicación.

Definen los contratos que la infraestructura debe implementar.
"""

from collections.abc import Sequence
from contextlib import AbstractContextManager
from datetime import datetime
from typing import Protocol

from tawar.domain.auth import LoginFailureCounts, Role, Session, User


class ClockPort(Protocol):
    """Puerto para obtención y manipulación de fecha/hora."""

    def now_utc(self) -> datetime:
        """Retorna la fecha y hora actual en UTC."""
        ...

    def to_local_string(
        self,
        dt: datetime,
        timezone_str: str = "America/Caracas",
        fmt: str = "%Y-%m-%d %H:%M:%S",
    ) -> str:
        """Convierte una fecha UTC a cadena con formato local."""
        ...


class UnitOfWorkPort(Protocol):
    """Puerto para el manejo de transacciones."""

    def transaction(self, immediate: bool = True) -> AbstractContextManager[None]:
        """Context manager transaccional (BEGIN IMMEDIATE o BEGIN)."""
        ...


class AuditLogPort(Protocol):
    """Puerto para registrar eventos de auditoría."""

    def record(
        self,
        event_type: str,
        user_id: int | None,
        details: dict[str, object] | None = None,
        device_id: str | None = None,
        ip: str | None = None,
        target_user_id: int | None = None,
    ) -> object:
        """Registra un evento de auditoría."""
        ...


class UserRepositoryPort(Protocol):
    """Puerto para almacenamiento y consulta de usuarios."""

    def count_active_owners(self) -> int:
        """Cuenta el número de usuarios activos con rol de dueño."""
        ...

    def get_by_id(self, user_id: int) -> User | None:
        """Busca un usuario por su identificador primario."""
        ...

    def get_by_username(self, username: str) -> User | None:
        """Busca un usuario por nombre (case-insensitive)."""
        ...

    def list_all(self) -> Sequence[User]:
        """Lista todos los usuarios registrados."""
        ...

    def list_active_staff(self) -> Sequence[User]:
        """Lista usuarios activos con rol cajero o supervisor."""
        ...

    def create(self, username: str, role: Role, secret_hash: str, display_name: str = '') -> User:
        """Crea un nuevo usuario."""
        ...

    def update_display_name(self, user_id: int, display_name: str) -> None:
        """Actualiza el nombre visible del usuario."""
        ...

    def update_role(self, user_id: int, new_role: Role) -> None:
        """Actualiza el rol del usuario."""
        ...

    def update_secret(self, user_id: int, new_secret_hash: str) -> None:
        """Actualiza el hash del secreto del usuario."""
        ...

    def set_active(self, user_id: int, active: bool) -> None:
        """Activa o desactiva un usuario."""
        ...

    def increment_failed_count(self, user_id: int, lock_until: datetime | None) -> None:
        """Incrementa los intentos fallidos y actualiza el bloqueo si corresponde."""
        ...

    def reset_failed_count(self, user_id: int) -> None:
        """Restablece a cero los intentos fallidos y quita el bloqueo."""
        ...


class SessionRepositoryPort(Protocol):
    """Puerto para almacenamiento y gestión de sesiones."""

    def create(
        self,
        token_hash: str,
        user_id: int,
        device_id: str,
        created_at_utc: datetime,
        last_seen_at_utc: datetime,
    ) -> Session:
        """Registra una nueva sesión."""
        ...

    def get_by_token_hash(self, token_hash: str) -> Session | None:
        """Obtiene la sesión asociada al hash del token."""
        ...

    def update_last_seen(self, token_hash: str, last_seen_at_utc: datetime) -> None:
        """Actualiza la última actividad de la sesión."""
        ...

    def lock_session(self, token_hash: str, locked_at_utc: datetime) -> None:
        """Marca la sesión como bloqueada por inactividad."""
        ...

    def unlock_session(self, token_hash: str, last_seen_at_utc: datetime) -> None:
        """Desbloquea la sesión y actualiza su último uso."""
        ...

    def revoke_session(self, token_hash: str, revoked_at_utc: datetime) -> None:
        """Revoca una sesión específica."""
        ...

    def revoke_all_for_user(self, user_id: int, revoked_at_utc: datetime) -> None:
        """Revoca todas las sesiones activas de un usuario."""
        ...


class LoginAttemptRepositoryPort(Protocol):
    """Puerto para registro y control de tasa de intentos de inicio de sesión."""

    def record_attempt(
        self,
        device_id: str,
        ip: str,
        identifier_key: str,
        user_id: int | None,
        success: bool,
        at_utc: datetime,
    ) -> None:
        """Registra un intento de login."""
        ...

    def count_recent_failures(
        self,
        device_id: str,
        ip: str,
        identifier_key: str,
        account_since_utc: datetime,
        source_since_utc: datetime,
    ) -> LoginFailureCounts:
        """Cuenta fallos recientes por cuenta, dispositivo e IP."""
        ...


class AppMetaRepositoryPort(Protocol):
    """Puerto para lectura y escritura de metadatos de la aplicación."""

    def get(self, key: str) -> str | None:
        """Obtiene un valor por clave."""
        ...

    def set(self, key: str, value: str) -> None:
        """Establece un valor por clave."""
        ...
