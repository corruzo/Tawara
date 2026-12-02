"""Pruebas de integración de la interfaz web y endpoints."""

import sqlite3

from fastapi.testclient import TestClient


def test_health_check_endpoint(client: TestClient) -> None:
    response = client.get("/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "ok"
    assert data["database"] == "ok"
    assert data["schema_version"] >= 1
    assert "timestamp_utc" in data
    assert "X-Request-ID" in response.headers


def test_health_endpoint_returns_503_if_db_dependency_fails(client: TestClient) -> None:
    from tawar.interfaces.web.deps import get_db_connection

    class BrokenConnection:
        def cursor(self) -> object:
            raise sqlite3.OperationalError("database unavailable")

    client.app.dependency_overrides[get_db_connection] = lambda: BrokenConnection()  # type: ignore[assignment]
    try:
        response = client.get("/health")
    finally:
        client.app.dependency_overrides.pop(get_db_connection, None)
    assert response.status_code == 503
    assert response.json()["status"] == "degraded"
    assert response.json()["database"] == "error"


def test_custom_404_page(client: TestClient, db_connection: sqlite3.Connection) -> None:
    from tawar.domain.auth import Role
    from tawar.infrastructure.repositories.user import SqliteUserRepository
    from tawar.infrastructure.security.hasher import hash_secret

    user_repo = SqliteUserRepository(db_connection)
    user_repo.create("admin", Role.OWNER, hash_secret("claveDueño12345"))

    response = client.get("/ruta-totalmente-inexistente")
    assert response.status_code == 404
    assert "text/html" in response.headers["content-type"]
    assert "Página no encontrada" in response.text
    assert "404" in response.text
    assert "TAWAR" in response.text
    assert '<a href="/login" class="btn btn-primary">Ir al inicio de sesión</a>' in response.text


def test_custom_404_json_when_requested(
    client: TestClient, db_connection: sqlite3.Connection
) -> None:
    from tawar.domain.auth import Role
    from tawar.infrastructure.repositories.user import SqliteUserRepository
    from tawar.infrastructure.security.hasher import hash_secret

    user_repo = SqliteUserRepository(db_connection)
    user_repo.create("admin", Role.OWNER, hash_secret("claveDueño12345"))

    response = client.get("/ruta-totalmente-inexistente", headers={"Accept": "application/json"})
    assert response.status_code == 404
    assert response.json()["error"] == "Página no encontrada"
