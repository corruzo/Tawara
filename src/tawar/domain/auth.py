"""Entidades, enums y permisos para usuarios, roles y autenticación."""

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum


class Role(StrEnum):
    """Roles válidos en el sistema TAWAR."""

    CASHIER = "cashier"
    SUPERVISOR = "supervisor"
    OWNER = "owner"


class Permission(StrEnum):
    """Permisos granulares del sistema.

    Las rutas y servicios exigen permisos, nunca comparan nombres de rol.
    """

    MANAGE_USERS = "manage_users"
    VIEW_AUDIT = "view_audit"
    UNLOCK_USER = "unlock_user"


# Mapeo único de Rol -> Permisos
ROLE_PERMISSIONS: dict[Role, frozenset[Permission]] = {
    Role.CASHIER: frozenset(),
    Role.SUPERVISOR: frozenset(),
    Role.OWNER: frozenset(
        {
            Permission.MANAGE_USERS,
            Permission.VIEW_AUDIT,
            Permission.UNLOCK_USER,
        }
    ),
}


def get_role_permissions(role: Role) -> set[Permission]:
    """Retorna el conjunto inmutable de permisos asociados al rol."""
    return set(ROLE_PERMISSIONS.get(role, frozenset()))


@dataclass(frozen=True)
class User:
    """Entidad de usuario del sistema."""

    id: int
    username: str
    role: Role
    secret_hash: str
    active: bool
    failed_count: int
    locked_until_utc: datetime | None
    created_at_utc: datetime

    @property
    def permissions(self) -> set[Permission]:
        return get_role_permissions(self.role)

    def has_permission(self, permission: Permission) -> bool:
        return permission in self.permissions


@dataclass(frozen=True)
class Session:
    """Entidad de sesión persistida."""

    token_hash: str
    user_id: int
    device_id: str
    created_at_utc: datetime
    last_seen_at_utc: datetime
    locked_at_utc: datetime | None
    revoked_at_utc: datetime | None


@dataclass(frozen=True)
class LoginFailureCounts:
    """Fallos recientes agrupados por identidad, dispositivo y dirección de origen."""

    account: int
    device: int
    ip: int
