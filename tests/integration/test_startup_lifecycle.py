"""Smoke tests for fresh startup, health and clean shutdown/restart."""

from fastapi.testclient import TestClient

from tawar.config import Config
from tawar.infrastructure.clock import FakeClock
from tawar.infrastructure.db.locks import (
    DatabaseBusyError,
    DatabaseFileLock,
    instance_lock_path,
)
from tawar.interfaces.web.app import create_app


def test_fresh_install_starts_serves_health_and_restarts(
    test_config: Config,
    fake_clock: FakeClock,
) -> None:
    app = create_app(config=test_config, clock=fake_clock)
    lock_path = instance_lock_path(test_config.db_path)

    with TestClient(app) as client:
        response = client.get("/health")
        assert response.status_code == 200
        assert response.json()["status"] == "ok"
        assert response.json()["schema_version"] == 6

        with pytest.raises(DatabaseBusyError):
            with DatabaseFileLock(lock_path, "iniciar una segunda instancia"):
                raise AssertionError("El lock de instancia debe permanecer activo.")

    # El cierre del lifespan debe liberar el lock para un reinicio limpio.
    with DatabaseFileLock(lock_path, "comprobar liberación del lock"):
        pass

    with TestClient(app) as restarted_client:
        restarted = restarted_client.get("/health")
        assert restarted.status_code == 200
        assert restarted.json()["status"] == "ok"
        assert restarted.json()["schema_version"] == 6


import pytest
