"""Pruebas de integración del flujo de configuración inicial (/setup)."""

from fastapi.testclient import TestClient


def test_setup_redirect_when_no_owner(client: TestClient) -> None:
    # Cualquier ruta no estática redirige a /setup si no hay un owner
    response = client.get("/", follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == "/setup"


def test_setup_flow_and_subsequent_404(client: TestClient, csrf_post) -> None:
    # 1. Página de setup carga OK
    resp_get = client.get("/setup")
    assert resp_get.status_code == 200
    assert "Configura tu negocio" in resp_get.text
    assert 'minlength="10"' in resp_get.text
    assert "owner-password-help" in resp_get.text

    # 2. Enviar formulario con contraseñas que no coinciden
    resp_bad = csrf_post(
        "/setup",
        data={
            "venue_name": "Licorería El Tamarindo",
            "owner_username": "administrador",
            "password": "claveValida1234",
            "password_confirm": "claveDistinta1234",
        },
    )
    assert resp_bad.status_code == 400
    assert "no coinciden" in resp_bad.text

    # 3. Completar setup exitosamente
    resp_ok = csrf_post(
        "/setup",
        data={
            "venue_name": "Licorería El Tamarindo",
            "owner_username": "administrador",
            "password": "claveValida1234",
            "password_confirm": "claveValida1234",
        },
        follow_redirects=False,
    )
    assert resp_ok.status_code == 303
    assert resp_ok.headers["location"] == "/"
    assert "tawar_session" in resp_ok.cookies

    # 4. Una vez creado el owner, /setup debe responder 404 siempre
    resp_after = client.get("/setup")
    assert resp_after.status_code == 404
