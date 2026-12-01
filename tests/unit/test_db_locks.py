"""Pruebas portables de exclusión de instancia y mantenimiento SQLite."""

from pathlib import Path

import pytest

from tawar.infrastructure.db.locks import (
    DatabaseBusyError,
    DatabaseFileLock,
    instance_lock_path,
    maintenance_lock_path,
)


def test_instance_lock_rejects_a_second_server_in_same_process(tmp_path: Path) -> None:
    lock_path = instance_lock_path(tmp_path / "tawar.db")

    with DatabaseFileLock(lock_path, "iniciar Tawara"):
        with pytest.raises(DatabaseBusyError, match="otra operación"):
            with DatabaseFileLock(lock_path, "iniciar una segunda instancia"):
                pytest.fail("No debe permitirse una segunda instancia.")


def test_instance_lock_can_be_reentered_only_when_explicit(tmp_path: Path) -> None:
    lock_path = instance_lock_path(tmp_path / "tawar.db")

    with DatabaseFileLock(
        lock_path,
        "iniciar Tawara",
        allow_same_process_reentry=True,
    ):
        with DatabaseFileLock(
            lock_path,
            "inicialización interna",
            allow_same_process_reentry=True,
        ):
            pass

        with pytest.raises(DatabaseBusyError):
            with DatabaseFileLock(lock_path, "operación no reentrante"):
                pytest.fail("La reentrada debe ser explícita.")


def test_maintenance_lock_is_released_after_context_exit(tmp_path: Path) -> None:
    lock_path = maintenance_lock_path(tmp_path / "tawar.db")

    with DatabaseFileLock(lock_path, "crear backup"):
        with pytest.raises(DatabaseBusyError):
            with DatabaseFileLock(lock_path, "restaurar backup"):
                pytest.fail("Dos operaciones de mantenimiento no pueden solaparse.")

    with DatabaseFileLock(lock_path, "restaurar backup"):
        pass
