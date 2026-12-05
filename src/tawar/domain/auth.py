"""Entidades, enums y permisos para usuarios, roles y autenticación."""

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum


class Role(StrEnum):
    CASHIER = "cashier"
    SUPERVISOR = "supervisor"
    OWNER = "owner"


class Permission(StrEnum):
    MANAGE_USERS = "manage_users"
    VIEW_AUDIT = "view_audit"
    UNLOCK_USER = "unlock_user"
    VIEW_INVENTORY = "view_inventory"
    MANAGE_INVENTORY = "manage_inventory"
    CREATE_INVENTORY_PRODUCTS = "create_inventory_products"
    EDIT_INVENTORY_PRODUCTS = "edit_inventory_products"
    REGISTER_INVENTORY_ENTRY = "register_inventory_entry"
    REGISTER_INVENTORY_EXIT = "register_inventory_exit"
    ADJUST_INVENTORY = "adjust_inventory"
    APPROVE_INVENTORY_ADJUSTMENTS = "approve_inventory_adjustments"
    TRANSFER_INVENTORY = "transfer_inventory"
    VIEW_INVENTORY_COSTS = "view_inventory_costs"
    VIEW_INVENTORY_REPORTS = "view_inventory_reports"


ROLE_PERMISSIONS: dict[Role, frozenset[Permission]] = {
    Role.CASHIER: frozenset({Permission.VIEW_INVENTORY}),
    Role.SUPERVISOR: frozenset(
        {
            Permission.VIEW_INVENTORY,
            Permission.MANAGE_INVENTORY,
            Permission.CREATE_INVENTORY_PRODUCTS,
            Permission.EDIT_INVENTORY_PRODUCTS,
            Permission.REGISTER_INVENTORY_ENTRY,
            Permission.REGISTER_INVENTORY_EXIT,
            Permission.ADJUST_INVENTORY,
            Permission.TRANSFER_INVENTORY,
            Permission.VIEW_INVENTORY_COSTS,
            Permission.VIEW_INVENTORY_REPORTS,
        }
    ),
    Role.OWNER: frozenset(
        {
            Permission.MANAGE_USERS,
            Permission.VIEW_AUDIT,
            Permission.UNLOCK_USER,
            Permission.VIEW_INVENTORY,
            Permission.MANAGE_INVENTORY,
            Permission.CREATE_INVENTORY_PRODUCTS,
            Permission.EDIT_INVENTORY_PRODUCTS,
            Permission.REGISTER_INVENTORY_ENTRY,
            Permission.REGISTER_INVENTORY_EXIT,
            Permission.ADJUST_INVENTORY,
            Permission.APPROVE_INVENTORY_ADJUSTMENTS,
            Permission.TRANSFER_INVENTORY,
            Permission.VIEW_INVENTORY_COSTS,
            Permission.VIEW_INVENTORY_REPORTS,
        }
    ),
}


def get_role_permissions(role: Role) -> set[Permission]:
    return set(ROLE_PERMISSIONS.get(role, frozenset()))


@dataclass(frozen=True)
class User:
    id: int
    username: str
    role: Role
    secret_hash: str
    active: bool
    failed_count: int
    locked_until_utc: datetime | None
    created_at_utc: datetime
    display_name: str = ""

    @property
    def permissions(self) -> set[Permission]:
        return get_role_permissions(self.role)

    def has_permission(self, permission: Permission) -> bool:
        return permission in self.permissions


@dataclass(frozen=True)
class Session:
    token_hash: str
    user_id: int
    device_id: str
    created_at_utc: datetime
    last_seen_at_utc: datetime
    locked_at_utc: datetime | None
    revoked_at_utc: datetime | None


@dataclass(frozen=True)
class LoginFailureCounts:
    account: int
    device: int
    ip: int
