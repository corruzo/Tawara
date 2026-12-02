"""Pruebas del flujo de eventos SSE y sus límites de autorización."""

import asyncio
from datetime import timedelta
from typing import cast

from fastapi import Request
from fastapi.responses import StreamingResponse
from fastapi.testclient import TestClient

from tawar.application.services.auth import AuthService
from tawar.config import Config
from tawar.domain.auth import Role, User
from tawar.infrastructure.clock import FakeClock
from tawar.infrastructure.db.uow import SqliteUnitOfWork
from tawar.infrastructure.repositories.audit_log import SqliteAuditLog
from tawar.infrastructure.repositories.session import (
    SqliteLoginAttemptRepository,
    SqliteSessionRepository,
)
from tawar.infrastructure.repositories.user import SqliteUserRepository
from tawar.infrastructure.security.hasher import hash_secret
from tawar.interfaces.web.app import create_app
from tawar.interfaces.web.cookies import SESSION_COOKIE
from tawar.interfaces.web.routes.realtime import _event_stream, realtime_events


class DisconnectAfterOnePoll:
    def __init__(self) -> None:
        self._checks = 0

    async def is_disconnected(self) -> bool:
        self._checks += 1
        return self._checks > 1


def _create_user(db_connection, role: Role) -> User:
    return SqliteUserRepository(db_connection).create(
        f"live_{role.value}",
        role,
        hash_secret("strongOwnerPassword!"),
    )


def test_stream_replays_authorized_audit_user_and_inventory_events(
    db_connection,
    test_config: Config,
    fake_clock: FakeClock,
) -> None:
    owner = _create_user(db_connection, Role.OWNER)
    audit = SqliteAuditLog(db_connection)
    audit.record("user_created", owner.id)
    record = audit.record("inventory_product_created", owner.id)
    request = cast(Request, DisconnectAfterOnePoll())

    async def collect() -> list[str]:
        return [
            item
            async for item in _event_stream(
                request,
                test_config,
                fake_clock,
                "unused-test-token",
                owner,
                0,
            )
        ]

    events = asyncio.run(collect())

    assert any("event: audit.changed" in event for event in events)
    assert any("event: users.changed" in event for event in events)
    assert any("event: inventory.changed" in event for event in events)
    assert any(
        "event: inventory.changed" in event and f'"audit_sequence":{record.seq}' in event
        for event in events
    )


def test_stream_only_delivers_topics_allowed_by_user_permissions(
    db_connection,
    test_config: Config,
    fake_clock: FakeClock,
) -> None:
    cashier = _create_user(db_connection, Role.CASHIER)
    audit = SqliteAuditLog(db_connection)
    audit.record("user_created", cashier.id)
    audit.record("inventory_stock_movement", cashier.id)
    request = cast(Request, DisconnectAfterOnePoll())

    async def collect() -> list[str]:
        return [
            item
            async for item in _event_stream(
                request,
                test_config,
                fake_clock,
                "unused-test-token",
                cashier,
                0,
            )
        ]

    events = asyncio.run(collect())

    assert len(events) == 1
    assert "inventory.changed" in events[0]
    assert "audit.changed" not in events[0]
    assert "users.changed" not in events[0]


def test_live_fragments_refresh_without_touching_session_activity(
    client: TestClient,
    db_connection,
    test_config: Config,
    fake_clock: FakeClock,
) -> None:
    owner = _create_user(db_connection, Role.OWNER)
    auth_service = AuthService(
        uow=SqliteUnitOfWork(db_connection),
        user_repo=SqliteUserRepository(db_connection),
        session_repo=SqliteSessionRepository(db_connection),
        attempt_repo=SqliteLoginAttemptRepository(db_connection),
        clock=fake_clock,
        audit=SqliteAuditLog(db_connection),
        idle_timeout_staff_seconds=test_config.idle_timeout_staff_seconds,
        idle_timeout_owner_seconds=test_config.idle_timeout_owner_seconds,
    )
    login = auth_service.authenticate_owner(
        owner.username,
        "strongOwnerPassword!",
        "live-test",
        "127.0.0.1",
    )
    client.cookies.set(SESSION_COOKIE, login.raw_token)

    original_last_seen = login.session.last_seen_at_utc
    fake_clock.set_time(original_last_seen + timedelta(seconds=30))
    for path, region_id in (
        ("/admin/users", "users-live-region"),
        ("/admin/audit", "audit-live-region"),
    ):
        response = client.get(path, headers={"X-Tawar-Live": "true"})
        assert response.status_code == 200
        assert f'id="{region_id}"' in response.text
        assert "<html" not in response.text

    catalog = client.get("/inventory/catalog", headers={"X-Tawar-Live": "true"})
    assert catalog.status_code == 200
    assert 'id="inventory-live-region"' in catalog.text
    assert "<html" not in catalog.text

    session = SqliteSessionRepository(db_connection).get_by_token_hash(login.session.token_hash)
    assert session is not None
    assert session.last_seen_at_utc == original_last_seen


def test_events_endpoint_streams_authenticated_sse(
    db_connection,
    test_config: Config,
    fake_clock: FakeClock,
) -> None:
    owner = _create_user(db_connection, Role.OWNER)
    auth_service = AuthService(
        uow=SqliteUnitOfWork(db_connection),
        user_repo=SqliteUserRepository(db_connection),
        session_repo=SqliteSessionRepository(db_connection),
        attempt_repo=SqliteLoginAttemptRepository(db_connection),
        clock=fake_clock,
        audit=SqliteAuditLog(db_connection),
        idle_timeout_staff_seconds=test_config.idle_timeout_staff_seconds,
        idle_timeout_owner_seconds=test_config.idle_timeout_owner_seconds,
    )
    login = auth_service.authenticate_owner(
        owner.username,
        "strongOwnerPassword!",
        "live-test",
        "127.0.0.1",
    )
    app = create_app(test_config, fake_clock)

    async def disconnect() -> dict[str, str]:
        return {"type": "http.disconnect"}

    request = Request(
        {
            "type": "http",
            "asgi": {"version": "3.0", "spec_version": "2.3"},
            "http_version": "1.1",
            "method": "GET",
            "scheme": "http",
            "path": "/events",
            "raw_path": b"/events",
            "query_string": b"",
            "root_path": "",
            "headers": [
                (b"cookie", f"{SESSION_COOKIE}={login.raw_token}".encode("ascii")),
            ],
            "client": ("127.0.0.1", 12345),
            "server": ("testserver", 80),
            "state": {},
            "app": app,
        },
        receive=disconnect,
    )
    request.state.db_connection = db_connection

    response = asyncio.run(realtime_events(request))

    assert isinstance(response, StreamingResponse)
    assert response.media_type == "text/event-stream"
    assert response.headers["cache-control"].startswith("no-cache")

    async def collect_body() -> list[str]:
        return [chunk async for chunk in response.body_iterator]

    body = asyncio.run(collect_body())
    assert len(body) == 1
    assert "event: live.connected" in body[0]
    assert login.raw_token not in body[0]
