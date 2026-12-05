"""Pruebas unitarias de política de contraseñas y hashing scrypt."""

import pytest

from tawar.domain.auth import Role
from tawar.domain.errors import ValidationError
from tawar.domain.password_policy import is_trivial_pin, validate_secret_for_role
from tawar.infrastructure.security.hasher import hash_secret, verify_secret


def test_trivial_pins_detected() -> None:
    assert is_trivial_pin("1111")
    assert is_trivial_pin("000000")
    assert is_trivial_pin("1234")
    assert is_trivial_pin("234567")
    assert is_trivial_pin("4321")
    assert is_trivial_pin("654321")
    assert not is_trivial_pin("1842")
    assert not is_trivial_pin("925148")


def test_validate_secret_rules() -> None:
    # Cashier
    validate_secret_for_role("1842", Role.CASHIER)
    with pytest.raises(ValidationError):
        validate_secret_for_role("1234", Role.CASHIER)
    with pytest.raises(ValidationError):
        validate_secret_for_role("123", Role.CASHIER)

    # Supervisor
    validate_secret_for_role("925148", Role.SUPERVISOR)
    with pytest.raises(ValidationError):
        validate_secret_for_role("1842", Role.SUPERVISOR)  # Debe tener 6

    # Owner
    validate_secret_for_role("claveSegura2026!", Role.OWNER)
    with pytest.raises(ValidationError):
        validate_secret_for_role("corta", Role.OWNER)


def test_scrypt_hashing_and_verification() -> None:
    secret = "miClaveSuperSecreta"
    stored_hash = hash_secret(secret)
    assert stored_hash.startswith("scrypt$16384$8$1$")
    assert verify_secret(secret, stored_hash)
    assert not verify_secret("otraClave", stored_hash)
    assert not verify_secret(secret, "hash_invalido")


def test_inventory_permissions_are_granular_and_owner_only_approves() -> None:
    from tawar.domain.auth import Permission, get_role_permissions

    cashier = get_role_permissions(Role.CASHIER)
    supervisor = get_role_permissions(Role.SUPERVISOR)
    owner = get_role_permissions(Role.OWNER)

    assert cashier == {Permission.VIEW_INVENTORY}
    assert Permission.REGISTER_INVENTORY_ENTRY in supervisor
    assert Permission.TRANSFER_INVENTORY in supervisor
    assert Permission.APPROVE_INVENTORY_ADJUSTMENTS not in supervisor
    assert Permission.APPROVE_INVENTORY_ADJUSTMENTS in owner
    assert Permission.VIEW_INVENTORY_COSTS in owner
    assert Permission.VIEW_INVENTORY_REPORTS in owner
