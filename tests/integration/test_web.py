"""Pruebas de integración de la interfaz web y endpoints."""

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


def test_custom_404_page(client: TestClient) -> None:
    response = client.get("/ruta-totalmente-inexistente")
    assert response.status_code == 404
    assert "text/html" in response.headers["content-type"]
    assert "Página no encontrada" in response.text
    assert "404" in response.text
    assert "TAWAR" in response.text


def test_custom_404_json_when_requested(client: TestClient) -> None:
    response = client.get("/ruta-totalmente-inexistente", headers={"Accept": "application/json"})
    assert response.status_code == 404
    assert response.json()["error"] == "Página no encontrada"
