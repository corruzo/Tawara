"""Tests for the local phone connection and offline QR endpoints."""

from dataclasses import replace
from ipaddress import IPv4Address

from fastapi.testclient import TestClient

from tawar.config import Config, TransportMode
from tawar.infrastructure.clock import FakeClock
from tawar.interfaces.web.app import create_app
from tawar.interfaces.web.routes import connection


def _client(
    config: Config,
    fake_clock: FakeClock,
    client_address: tuple[str, int] = ("127.0.0.1", 50000),
) -> TestClient:
    return TestClient(
        create_app(config=config, clock=fake_clock),
        client=client_address,
    )


def test_qr_uses_detected_ip_and_does_not_trust_host_header(
    test_config: Config,
    fake_clock: FakeClock,
    monkeypatch,
) -> None:
    address = IPv4Address("192.168.30.4")
    monkeypatch.setattr(connection, "_resolve_ipv4", lambda _: {address})
    config = replace(test_config, host="0.0.0.0")

    with _client(config, fake_clock) as client:
        response = client.get(
            "/connect/addresses",
            headers={"host": "attacker.example"},
        )
        assert response.status_code == 200
        assert response.json()["addresses"] == [
            {"ip": "192.168.30.4", "url": "http://192.168.30.4:8000/login"}
        ]

        qr_response = client.get(
            "/connect/qr.svg?address=192.168.30.4",
            headers={"host": "attacker.example"},
        )
        assert qr_response.status_code == 200
        assert qr_response.headers["content-type"].startswith("image/svg+xml")
        assert qr_response.headers["cache-control"] == "no-store"
        assert b"<svg" in qr_response.content
        assert b"attacker.example" not in qr_response.content

        invalid_address = client.get("/connect/qr.svg?address=192.168.30.5")
        assert invalid_address.status_code == 400


def test_connection_is_unavailable_for_loopback_and_https_proxy(
    test_config: Config,
    monkeypatch,
) -> None:
    address = IPv4Address("192.168.30.4")
    monkeypatch.setattr(connection, "_resolve_ipv4", lambda _: {address})

    available, message, addresses = connection._connection_data(test_config)
    assert not available
    assert "localhost" in message
    assert addresses == []

    proxy_config = replace(
        test_config,
        host="0.0.0.0",
        transport_mode=TransportMode.HTTPS_PROXY,
    )
    available, message, addresses = connection._connection_data(proxy_config)
    assert not available
    assert "proxy" in message
    assert addresses == []


def test_connection_filters_non_private_addresses_and_respects_the_bind(
    test_config: Config,
    monkeypatch,
) -> None:
    addresses = {
        IPv4Address("10.0.0.8"),
        IPv4Address("172.27.240.1"),
        IPv4Address("192.168.30.4"),
        IPv4Address("127.0.0.1"),
        IPv4Address("8.8.8.8"),
    }
    monkeypatch.setattr(connection, "_resolve_ipv4", lambda _: addresses)
    config = replace(test_config, host="192.168.30.4")

    available, _, choices = connection._connection_data(config)
    assert available
    assert choices == [{"ip": "192.168.30.4", "url": "http://192.168.30.4:8000/login"}]


def test_connection_endpoints_reject_non_local_clients(
    test_config: Config,
    fake_clock: FakeClock,
    monkeypatch,
) -> None:
    monkeypatch.setattr(
        connection,
        "_resolve_ipv4",
        lambda _: {IPv4Address("192.168.30.4")},
    )
    config = replace(test_config, host="0.0.0.0")
    with _client(config, fake_clock, ("8.8.8.8", 50000)) as client:
        response = client.get("/connect/addresses")
    assert response.status_code == 403


def test_login_exposes_phone_connection_modal(
    client: TestClient,
    db_connection,
) -> None:
    from tawar.domain.auth import Role
    from tawar.infrastructure.repositories.user import SqliteUserRepository
    from tawar.infrastructure.security.hasher import hash_secret

    SqliteUserRepository(db_connection).create(
        "owner",
        Role.OWNER,
        hash_secret("owner-secret"),
    )
    response = client.get("/login")
    assert response.status_code == 200
    assert 'data-modal-open="connection-modal"' in response.text
    assert 'id="connection-modal"' in response.text
