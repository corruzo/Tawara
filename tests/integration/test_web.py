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
    assert '<a href="/" class="btn btn-primary">Volver al Inicio</a>' in response.text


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
