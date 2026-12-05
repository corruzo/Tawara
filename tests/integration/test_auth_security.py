"""Pruebas de límites, sesiones, cookies y autorización."""

import re
import sqlite3
from dataclasses import replace
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from tawar.application.services.auth import MAX_SESSION_ABSOLUTE_HOURS, AuthService
from tawar.application.services.user_admin import UserService
from tawar.config import TransportMode
from tawar.domain.auth import Permission, Role, User, get_role_permissions
from tawar.domain.errors import AuthenticationError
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

GENERIC_LOGIN_ERROR = "Credenciales inválidas o inicio de sesión temporalmente limitado."


def _auth_service(conn, fake_clock: FakeClock) -> AuthService:
    return AuthService(
        uow=SqliteUnitOfWork(conn),
        user_repo=SqliteUserRepository(conn),
        session_repo=SqliteSessionRepository(conn),
        attempt_repo=SqliteLoginAttemptRepository(conn),
        clock=fake_clock,
        audit=SqliteAuditLog(conn),
    )


def test_unknown_inactive_wrong_role_and_bad_secret_are_generic(
    client: TestClient, db_connection: sqlite3.Connection, csrf_post
) -> None:
    user_repo = SqliteUserRepository(db_connection)
    owner = user_repo.create("owner", Role.OWNER, hash_secret("strongOwnerPassword!"))
    cashier = user_repo.create("cashier", Role.CASHIER, hash_secret("8492"))
    inactive = user_repo.create("inactive", Role.CASHIER, hash_secret("7391"))
    user_repo.set_active(inactive.id, False)

    responses = [
        csrf_post("/login/staff", data={"user_id": 9999, "pin": "0000"}),
        csrf_post("/login/staff", data={"user_id": owner.id, "pin": "wrong"}),
        csrf_post("/login/staff", data={"user_id": inactive.id, "pin": "7391"}),
        csrf_post("/login/staff", data={"user_id": cashier.id, "pin": "0000"}),
        csrf_post("/login/owner", data={"username": "missing", "password": "wrong"}),
        csrf_post("/login/owner", data={"username": cashier.username, "password": "wrong"}),
    ]

    assert all(response.status_code == 400 for response in responses)
    assert all(GENERIC_LOGIN_ERROR in response.text for response in responses)

    rows = db_connection.execute(
        "SELECT user_id, identifier_key FROM login_attempt WHERE success = 0 ORDER BY id"
    ).fetchall()
    assert len(rows) == 6
    assert rows[0]["user_id"] is None
    assert all(len(str(row["identifier_key"])) == 64 for row in rows)
    assert "9999" not in {str(row["identifier_key"]) for row in rows}

    inactive_after = user_repo.get_by_id(inactive.id)
    assert inactive_after is not None
    assert inactive_after.failed_count == 0
    events = SqliteAuditLog(db_connection).list_records(event_type="user_login_failed")
    assert len(events) == 6


def test_changing_unknown_identifiers_does_not_bypass_device_limit(
    client: TestClient, db_connection, fake_clock: FakeClock, csrf_post
) -> None:
    user_repo = SqliteUserRepository(db_connection)
    user_repo.create("owner", Role.OWNER, hash_secret("strongOwnerPassword!"))
    cashier = user_repo.create("cashier", Role.CASHIER, hash_secret("8492"))
    client.cookies.set("tawar_device", "stable-device")

    for guessed_id in range(1000, 1000 + 10):
        response = csrf_post(
            "/login/staff",
            data={"user_id": guessed_id, "pin": "0000"},
        )
        assert response.status_code == 400
        assert GENERIC_LOGIN_ERROR in response.text

    valid_credentials = csrf_post(
        "/login/staff",
        data={"user_id": cashier.id, "pin": "8492"},
    )
    assert valid_credentials.status_code == 400
    assert GENERIC_LOGIN_ERROR in valid_credentials.text

    attempts = db_connection.execute(
        "SELECT COUNT(*) FROM login_attempt WHERE success = 0"
    ).fetchone()[0]
    assert attempts == 10
    assert len(SqliteAuditLog(db_connection).list_records(event_type="rate_limit_reached")) == 1


def test_session_rotation_revokes_previous_session_and_keeps_parallel_users(
    db_connection, fake_clock: FakeClock
) -> None:
    user_repo = SqliteUserRepository(db_connection)
    owner = user_repo.create("owner", Role.OWNER, hash_secret("strongOwnerPassword!"))
    cashier = user_repo.create("cashier", Role.CASHIER, hash_secret("8492"))
    service = _auth_service(db_connection, fake_clock)

    first_cashier = service.authenticate_staff_by_pin(
        cashier.id, "8492", "device-1", "192.168.1.10"
    )
    parallel_cashier = service.authenticate_staff_by_pin(
        cashier.id, "8492", "device-2", "192.168.1.11"
    )
    rotated_cashier = service.authenticate_staff_by_pin(
        cashier.id,
        "8492",
        "device-1",
        "192.168.1.10",
        first_cashier.raw_token,
    )
    owner_session = service.authenticate_owner(
        owner.username, "strongOwnerPassword!", "device-3", "192.168.1.12"
    )

    assert first_cashier.raw_token != rotated_cashier.raw_token
    with pytest.raises(AuthenticationError):
        service.validate_session(first_cashier.raw_token)
    assert service.validate_session(parallel_cashier.raw_token)[0].id == cashier.id
    assert service.validate_session(rotated_cashier.raw_token)[0].id == cashier.id
    assert service.validate_session(owner_session.raw_token)[0].id == owner.id

    service.logout_session(rotated_cashier.raw_token)
    service.logout_session(rotated_cashier.raw_token)
    with pytest.raises(AuthenticationError):
        service.validate_session(rotated_cashier.raw_token)
    assert service.validate_session(parallel_cashier.raw_token)[0].id == cashier.id
    assert service.validate_session(owner_session.raw_token)[0].id == owner.id
    assert len(SqliteAuditLog(db_connection).list_records(event_type="session_replaced")) == 1
    assert len(SqliteAuditLog(db_connection).list_records(event_type="user_logout")) == 1
    details = [
        row["detail_json"]
        for row in db_connection.execute("SELECT detail_json FROM audit_log").fetchall()
    ]
    assert all("8492" not in detail for detail in details)
    assert all(
        result.raw_token not in detail
        for result in (first_cashier, parallel_cashier, rotated_cashier, owner_session)
        for detail in details
    )


def test_absolute_expiration_revokes_session_and_audits(
    db_connection, fake_clock: FakeClock
) -> None:
    user = SqliteUserRepository(db_connection).create("cashier", Role.CASHIER, hash_secret("8492"))
    service = _auth_service(db_connection, fake_clock)
    result = service.authenticate_staff_by_pin(user.id, "8492", "device", "192.168.1.10")

    fake_clock.set_time(fake_clock.now_utc() + timedelta(hours=MAX_SESSION_ABSOLUTE_HOURS))
    with pytest.raises(AuthenticationError):
        service.validate_session(result.raw_token)

    session = SqliteSessionRepository(db_connection).get_by_token_hash(result.session.token_hash)
    assert session is not None
    assert session.revoked_at_utc == fake_clock.now_utc()
    assert len(SqliteAuditLog(db_connection).list_records(event_type="session_expired")) == 1


def test_stream_session_checks_do_not_extend_idle_timeout(
    db_connection, fake_clock: FakeClock
) -> None:
    user = SqliteUserRepository(db_connection).create("cashier", Role.CASHIER, hash_secret("8492"))
    service = _auth_service(db_connection, fake_clock)
    result = service.authenticate_staff_by_pin(user.id, "8492", "device", "192.168.1.10")
    original_last_seen = result.session.last_seen_at_utc

    fake_clock.set_time(original_last_seen + timedelta(seconds=60))
    _, active_session, is_locked = service.validate_session(
        result.raw_token,
        touch_last_seen=False,
    )
    assert not is_locked
    assert active_session.last_seen_at_utc == original_last_seen

    fake_clock.set_time(original_last_seen + timedelta(seconds=180))
    _, idle_session, is_locked = service.validate_session(
        result.raw_token,
        touch_last_seen=False,
    )
    assert is_locked
    assert idle_session.last_seen_at_utc == original_last_seen
    assert idle_session.locked_at_utc == fake_clock.now_utc()
    assert (
        len(SqliteAuditLog(db_connection).list_records(event_type="session_locked_inactivity")) == 1
    )


def test_unlock_and_secret_change_failures_are_counted_and_audited(
    db_connection, fake_clock: FakeClock
) -> None:
    user_repo = SqliteUserRepository(db_connection)
    user = user_repo.create("cashier", Role.CASHIER, hash_secret("8492"))
    service = _auth_service(db_connection, fake_clock)
    session = service.authenticate_staff_by_pin(user.id, "8492", "device", "192.168.1.10")
    session_repo = SqliteSessionRepository(db_connection)
    session_repo.lock_session(session.session.token_hash, fake_clock.now_utc())

    with pytest.raises(AuthenticationError):
        service.unlock_session(session.raw_token, "0000", "192.168.1.10")
    with pytest.raises(AuthenticationError):
        service.change_own_secret(
            user.id,
            "0000",
            "6257",
            device_id="device",
            ip="192.168.1.10",
        )

    current_user = user_repo.get_by_id(user.id)
    assert current_user is not None
    assert current_user.failed_count == 2
    assert len(SqliteAuditLog(db_connection).list_records(event_type="session_unlock_failed")) == 1
    assert (
        len(SqliteAuditLog(db_connection).list_records(event_type="user_secret_change_failed")) == 1
    )

    service.unlock_session(session.raw_token, "8492", "192.168.1.10")
    assert service.validate_session(session.raw_token)[2] is False


def test_password_change_revokes_all_device_sessions_and_audits(
    db_connection, fake_clock: FakeClock
) -> None:
    user = SqliteUserRepository(db_connection).create("cashier", Role.CASHIER, hash_secret("8492"))
    service = _auth_service(db_connection, fake_clock)
    first = service.authenticate_staff_by_pin(user.id, "8492", "device-1", "192.168.1.10")
    second = service.authenticate_staff_by_pin(user.id, "8492", "device-2", "192.168.1.11")

    service.change_own_secret(
        user.id,
        "8492",
        "6257",
        device_id="device-1",
        ip="192.168.1.10",
    )

    for token in (first.raw_token, second.raw_token):
        with pytest.raises(AuthenticationError):
            service.validate_session(token)
    replacement = service.authenticate_staff_by_pin(user.id, "6257", "device-1", "192.168.1.10")
    assert replacement.user.id == user.id
    assert (
        len(SqliteAuditLog(db_connection).list_records(event_type="user_changed_own_secret")) == 1
    )


@pytest.mark.parametrize(
    ("role", "expected"),
    [
        (
            Role.OWNER,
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
            },
        ),
        (
            Role.SUPERVISOR,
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
            },
        ),
        (Role.CASHIER, {Permission.VIEW_INVENTORY}),
    ],
)
def test_role_permission_matrix(role: Role, expected: set[Permission]) -> None:
    assert get_role_permissions(role) == expected


def test_cookie_attributes_are_explicit_for_local_http_and_https(
    db_connection, test_config, fake_clock: FakeClock, csrf_token_for
) -> None:
    user = SqliteUserRepository(db_connection).create(
        "owner", Role.OWNER, hash_secret("strongOwnerPassword!")
    )

    http_app = create_app(test_config, fake_clock)
    with TestClient(http_app) as http_client:
        login_page = http_client.get("/login")
        csrf_match = re.search(
            r'<meta name="csrf-token" content="([a-f0-9]{64})"',
            login_page.text,
        )
        assert csrf_match is not None
        http_csrf = csrf_match.group(1)
        http_response = http_client.post(
            "/login/owner",
            data={
                "username": user.username,
                "password": "strongOwnerPassword!",
                "csrf_token": http_csrf,
            },
            headers={"Origin": str(http_client.base_url).rstrip("/")},
            follow_redirects=False,
        )
        logout_csrf = csrf_token_for(http_client)
        logout_response = http_client.post(
            "/logout",
            data={"csrf_token": logout_csrf},
            headers={"Origin": str(http_client.base_url).rstrip("/")},
            follow_redirects=False,
        )
    local_cookie = next(
        value
        for value in http_response.headers.get_list("set-cookie")
        if value.startswith("tawar_session=")
    ).lower()
    assert "httponly" in local_cookie
    assert "samesite=strict" in local_cookie
    assert "path=/" in local_cookie
    assert "max-age=43200" in local_cookie
    assert "secure" not in local_cookie
    device_cookie = next(
        value
        for value in login_page.headers.get_list("set-cookie")
        if value.startswith("tawar_device=")
    ).lower()
    assert "httponly" in device_cookie
    assert "samesite=lax" in device_cookie
    assert "max-age=31536000" in device_cookie
    assert "secure" not in device_cookie
    csrf_seed_cookie = next(
        value
        for value in login_page.headers.get_list("set-cookie")
        if value.startswith("tawar_csrf_seed=")
    ).lower()
    assert "httponly" in csrf_seed_cookie
    assert "samesite=strict" in csrf_seed_cookie
    assert "max-age=3600" in csrf_seed_cookie
    assert "secure" not in csrf_seed_cookie
    deleted_cookie = next(
        value
        for value in logout_response.headers.get_list("set-cookie")
        if value.startswith("tawar_session=")
    ).lower()
    assert "max-age=0" in deleted_cookie
    assert "path=/" in deleted_cookie

    https_app = create_app(
        replace(test_config, transport_mode=TransportMode.HTTPS_PROXY),
        fake_clock,
    )
    with TestClient(https_app, base_url="https://testserver") as https_client:
        https_csrf = csrf_token_for(https_client)
        https_response = https_client.post(
            "/login/owner",
            data={
                "username": user.username,
                "password": "strongOwnerPassword!",
                "csrf_token": https_csrf,
            },
            headers={"Origin": str(https_client.base_url).rstrip("/")},
            follow_redirects=False,
        )
    secure_cookie = next(
        value
        for value in https_response.headers.get_list("set-cookie")
        if value.startswith("tawar_session=")
    ).lower()
    assert "secure" in secure_cookie
    assert "httponly" in secure_cookie


def test_admin_user_changes_are_audited_without_credentials(
    db_connection, fake_clock: FakeClock
) -> None:
    user_repo = SqliteUserRepository(db_connection)
    owner = user_repo.create("owner", Role.OWNER, hash_secret("strongOwnerPassword!"))
    staff = user_repo.create("cashier", Role.CASHIER, hash_secret("8492"))
    audit = SqliteAuditLog(db_connection)
    service = UserService(
        uow=SqliteUnitOfWork(db_connection),
        user_repo=user_repo,
        session_repo=SqliteSessionRepository(db_connection),
        clock=fake_clock,
        audit=audit,
    )

    service.update_user_role(owner, staff.id, Role.SUPERVISOR)
    service.set_user_active(owner, staff.id, False)
    service.reset_user_secret(owner, staff.id, "925150")
    service.unlock_user(owner, staff.id)

    for event_type in (
        "user_role_updated",
        "user_active_status_changed",
        "user_secret_reset_by_admin",
        "user_unlocked_by_admin",
    ):
        assert len(audit.list_records(event_type=event_type)) == 1
    details = [
        row["detail_json"]
        for row in db_connection.execute("SELECT detail_json FROM audit_log").fetchall()
    ]
    assert all("925150" not in detail for detail in details)
    assert all("8492" not in detail for detail in details)


def test_staff_login_template_escapes_user_controlled_names(
    client: TestClient, db_connection: sqlite3.Connection
) -> None:
    SqliteUserRepository(db_connection).create(
        "staff' onmouseover='alert(1)",
        Role.CASHIER,
        hash_secret("8492"),
    )

    response = client.get("/login")
    assert response.status_code == 200
    assert 'onclick="selectStaff' not in response.text
    assert "onmouseover='alert(1)'" not in response.text


def test_backend_authorization_enforces_permissions_for_each_role(
    client: TestClient, db_connection, csrf_post
) -> None:
    user_repo = SqliteUserRepository(db_connection)
    owner = user_repo.create("owner", Role.OWNER, hash_secret("strongOwnerPassword!"))
    supervisor = user_repo.create("supervisor", Role.SUPERVISOR, hash_secret("925148"))
    cashier = user_repo.create("cashier", Role.CASHIER, hash_secret("8492"))

    cases: tuple[tuple[User, str, dict[str, str], bool], ...] = (
        (
            owner,
            "/login/owner",
            {"username": owner.username, "password": "strongOwnerPassword!"},
            True,
        ),
        (supervisor, "/login/staff", {"user_id": str(supervisor.id), "pin": "925148"}, False),
        (cashier, "/login/staff", {"user_id": str(cashier.id), "pin": "8492"}, False),
    )
    for user, login_path, credentials, is_owner in cases:
        login = csrf_post(login_path, data=credentials, follow_redirects=False)
        assert login.status_code == 303
        users_response = client.get("/admin/users")
        audit_response = client.get("/admin/audit")
        unlock_response = csrf_post(
            f"/admin/users/{user.id}/unlock",
            follow_redirects=False,
        )
        expected_status = 303 if is_owner else 403
        assert users_response.status_code == (200 if is_owner else 403)
        assert audit_response.status_code == (200 if is_owner else 403)
        assert unlock_response.status_code == expected_status
