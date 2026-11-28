"""CSRF, XSS, transport mode, headers, and safe error-page regressions."""

import re
import sqlite3
from dataclasses import replace

from fastapi.testclient import TestClient

from tawar.application.services.setup import SetupService
from tawar.config import TransportMode
from tawar.domain.auth import Role
from tawar.infrastructure.repositories.audit_log import SqliteAuditLog
from tawar.infrastructure.repositories.user import SqliteUserRepository
from tawar.infrastructure.security.hashchain import VerificationResult
from tawar.infrastructure.security.hasher import hash_secret
from tawar.infrastructure.security.tokens import hash_token
from tawar.interfaces.web.app import create_app
from tawar.interfaces.web.csrf import create_csrf_token


def _create_owner(conn: sqlite3.Connection) -> int:
    user = SqliteUserRepository(conn).create(
        "owner",
        Role.OWNER,
        hash_secret("strongOwnerPassword!"),
    )
    return user.id


def _origin(client: TestClient) -> str:
    return str(client.base_url).rstrip("/")


def test_csrf_rejects_missing_invalid_and_foreign_origins_without_side_effects(
    client: TestClient,
    db_connection: sqlite3.Connection,
    csrf_token_for,
) -> None:
    _create_owner(db_connection)
    token = csrf_token_for(client)
    login_data = {"username": "owner", "password": "strongOwnerPassword!"}

    missing = client.post(
        "/login/owner",
        data=login_data,
        headers={"Origin": _origin(client)},
        follow_redirects=False,
    )
    invalid = client.post(
        "/login/owner",
        data={**login_data, "csrf_token": "0" * 64},
        headers={"Origin": _origin(client)},
        follow_redirects=False,
    )
    foreign_origin = client.post(
        "/login/owner",
        data={**login_data, "csrf_token": token},
        headers={"Origin": "http://attacker.invalid"},
        follow_redirects=False,
    )
    untrusted_host = client.post(
        "/login/owner",
        data={**login_data, "csrf_token": token},
        headers={
            "Host": "attacker.invalid",
            "Origin": "http://attacker.invalid",
        },
        follow_redirects=False,
    )
    malformed_origin = client.post(
        "/login/owner",
        data={**login_data, "csrf_token": token},
        headers={"Origin": "http://[invalid"},
        follow_redirects=False,
    )
    missing_origin_and_token = client.post(
        "/login/owner",
        data=login_data,
        follow_redirects=False,
    )
    null_origin_and_token = client.post(
        "/login/owner",
        data=login_data,
        headers={"Origin": "null"},
        follow_redirects=False,
    )

    for response in (
        missing,
        invalid,
        foreign_origin,
        untrusted_host,
        malformed_origin,
        missing_origin_and_token,
        null_origin_and_token,
    ):
        assert response.status_code == 403
        assert "Solicitud inválida" in response.text

    assert db_connection.execute("SELECT COUNT(*) FROM session").fetchone()[0] == 0
    assert db_connection.execute("SELECT COUNT(*) FROM login_attempt").fetchone()[0] == 0

    # Origin/Referer may be absent only when the session-bound token is valid.
    accepted_without_origin = client.post(
        "/login/owner",
        data={**login_data, "csrf_token": token},
        follow_redirects=False,
    )
    assert accepted_without_origin.status_code == 303

    refreshed_token = csrf_token_for(client)
    accepted_null_origin = client.post(
        "/login/owner",
        data={**login_data, "csrf_token": refreshed_token},
        headers={"Origin": "null"},
        follow_redirects=False,
    )
    assert accepted_null_origin.status_code == 303

    rejected_null_foreign_referer = client.post(
        "/login/owner",
        data={**login_data, "csrf_token": csrf_token_for(client)},
        headers={
            "Origin": "null",
            "Referer": "http://attacker.invalid/login",
        },
        follow_redirects=False,
    )
    assert rejected_null_foreign_referer.status_code == 403


def test_empty_session_cookie_can_bootstrap_pre_auth_csrf(
    test_config,
    fake_clock,
) -> None:
    app = create_app(test_config, fake_clock)
    with TestClient(app) as pre_auth_client:
        pre_auth_client.cookies.set("tawar_session", "")
        response = pre_auth_client.get("/setup")
        assert response.status_code == 200
        assert pre_auth_client.cookies.get("tawar_csrf_seed")


def test_stale_login_csrf_refreshes_form_without_authenticating(
    client: TestClient,
    db_connection: sqlite3.Connection,
) -> None:
    _create_owner(db_connection)
    foreign_origin = client.post(
        "/login",
        data={"username": "owner", "secret": "strongOwnerPassword!"},
        headers={"Origin": "http://attacker.invalid"},
        follow_redirects=False,
    )
    assert foreign_origin.status_code == 403
    assert "La página de acceso expiró" not in foreign_origin.text

    response = client.post(
        "/login",
        data={
            "username": "owner",
            "secret": "strongOwnerPassword!",
            "csrf_token": "0" * 64,
        },
        headers={"Origin": _origin(client)},
        follow_redirects=False,
    )

    assert response.status_code == 403
    assert "La página de acceso expiró" in response.text
    assert client.cookies.get("tawar_csrf_seed")
    assert db_connection.execute("SELECT COUNT(*) FROM session").fetchone()[0] == 0
    assert db_connection.execute("SELECT COUNT(*) FROM login_attempt").fetchone()[0] == 0

    match = re.search(r'<meta name="csrf-token" content="([a-f0-9]{64})"', response.text)
    assert match is not None
    retry = client.post(
        "/login",
        data={
            "username": "owner",
            "secret": "strongOwnerPassword!",
            "csrf_token": match.group(1),
        },
        headers={"Origin": _origin(client)},
        follow_redirects=False,
    )

    assert retry.status_code == 303
    assert "tawar_session" in retry.cookies


def test_csrf_tokens_rotate_at_login_and_are_bound_to_the_session(
    client: TestClient,
    db_connection: sqlite3.Connection,
    test_config,
    fake_clock,
    csrf_post,
    csrf_token_for,
) -> None:
    _create_owner(db_connection)
    cashier = SqliteUserRepository(db_connection).create(
        "cashier",
        Role.CASHIER,
        hash_secret("8492"),
    )
    pre_auth_token = csrf_token_for(client)
    pre_auth_seed = client.cookies.get("tawar_csrf_seed")
    assert pre_auth_seed is not None
    assert pre_auth_token == create_csrf_token(None, pre_auth_seed)
    assert pre_auth_token != create_csrf_token(None, client.cookies.get("tawar_device"))
    seed_cookie = next(value for value in client.cookies.jar if value.name == "tawar_csrf_seed")
    assert seed_cookie.has_nonstandard_attr("HttpOnly")
    assert seed_cookie.get_nonstandard_attr("SameSite") == "strict"
    login = csrf_post(
        "/login/owner",
        data={"username": "owner", "password": "strongOwnerPassword!"},
        follow_redirects=False,
    )
    assert login.status_code == 303
    owner_session_token = login.cookies["tawar_session"]
    owner_csrf_token = csrf_token_for(client)
    assert owner_csrf_token != pre_auth_token
    assert client.cookies.get("tawar_csrf_seed") is None

    stale_logout = client.post(
        "/logout",
        headers={
            "Origin": _origin(client),
            "X-CSRF-Token": pre_auth_token,
        },
        follow_redirects=False,
    )
    assert stale_logout.status_code == 403
    assert client.get("/").status_code == 200

    second_app = create_app(test_config, fake_clock)
    with TestClient(second_app) as second_client:
        second_token = csrf_token_for(second_client)
        cashier_login = second_client.post(
            "/login/staff",
            data={"user_id": cashier.id, "pin": "8492", "csrf_token": second_token},
            headers={"Origin": _origin(second_client)},
            follow_redirects=False,
        )
        assert cashier_login.status_code == 303

        before_secret_hash = SqliteUserRepository(db_connection).get_by_id(cashier.id)
        assert before_secret_hash is not None
        cross_session_attempt = second_client.post(
            "/account/secret",
            data={
                "current_secret": "8492",
                "new_secret": "6257",
                "csrf_token": owner_csrf_token,
            },
            headers={"Origin": _origin(second_client)},
            follow_redirects=False,
        )
        assert cross_session_attempt.status_code == 403
        current_cashier = SqliteUserRepository(db_connection).get_by_id(cashier.id)
        assert current_cashier is not None
        assert current_cashier.secret_hash == before_secret_hash.secret_hash

        owner_logout = client.post(
            "/logout",
            headers={
                "Origin": _origin(client),
                "X-CSRF-Token": owner_csrf_token,
            },
            follow_redirects=False,
        )
        assert owner_logout.status_code == 303
        stored_session = db_connection.execute(
            "SELECT revoked_at_utc FROM session WHERE token_hash = ?",
            (hash_token(owner_session_token),),
        ).fetchone()
        assert stored_session is not None
        assert stored_session["revoked_at_utc"] is not None
        assert second_client.get("/").status_code == 200


def test_htmx_uses_csrf_header_and_rejected_admin_form_has_no_effect(
    client: TestClient,
    db_connection: sqlite3.Connection,
    csrf_post,
    csrf_token_for,
) -> None:
    _create_owner(db_connection)
    assert (
        csrf_post(
            "/login/owner",
            data={"username": "owner", "password": "strongOwnerPassword!"},
            follow_redirects=False,
        ).status_code
        == 303
    )

    admin_page = client.get("/admin/users")
    assert 'name="csrf_token"' in admin_page.text
    form = {\n        "username": "htmx-user",\n        "display_name": "HTMX Test User",\n        "role": "cashier",\n        "secret": "8492",\n    }
    rejected = client.post(
        "/admin/users/create",
        data=form,
        headers={
            "HX-Request": "true",
            "Origin": _origin(client),
            "X-CSRF-Token": "invalid",
        },
        follow_redirects=False,
    )
    assert rejected.status_code == 403
    assert rejected.headers["HX-CSRF-Error"] == "true"
    assert "Solicitud inválida" in rejected.text
    assert SqliteUserRepository(db_connection).get_by_username("htmx-user") is None
    assert len(SqliteAuditLog(db_connection).list_records(event_type="user_created")) == 0

    token = csrf_token_for(client)
    accepted = client.post(
        "/admin/users/create",
        data=form,
        headers={
            "HX-Request": "true",
            "Origin": _origin(client),
            "X-CSRF-Token": token,
        },
        follow_redirects=False,
    )
    assert accepted.status_code == 303
    assert SqliteUserRepository(db_connection).get_by_username("htmx-user") is not None
    assert len(SqliteAuditLog(db_connection).list_records(event_type="user_created")) == 1


def test_security_headers_and_https_mode_ignore_forwarded_proto(
    client: TestClient,
    db_connection: sqlite3.Connection,
    test_config,
    fake_clock,
    csrf_token_for,
) -> None:
    _create_owner(db_connection)
    local_response = client.get("/login", headers={"X-Forwarded-Proto": "https"})
    assert local_response.status_code == 200
    assert local_response.headers["X-Content-Type-Options"] == "nosniff"
    assert local_response.headers["X-Frame-Options"] == "DENY"
    assert local_response.headers["Referrer-Policy"] == "no-referrer"
    assert "camera=()" in local_response.headers["Permissions-Policy"]
    assert "frame-ancestors 'none'" in local_response.headers["Content-Security-Policy"]
    assert "script-src 'self'" in local_response.headers["Content-Security-Policy"]
    assert "'unsafe-inline'" not in local_response.headers["Content-Security-Policy"]
    assert local_response.headers["Cache-Control"] == "no-store"
    assert "Strict-Transport-Security" not in local_response.headers

    https_app = create_app(
        replace(test_config, transport_mode=TransportMode.HTTPS_PROXY),
        fake_clock,
    )
    with TestClient(https_app, base_url="https://testserver") as https_client:
        https_page = https_client.get("/login", headers={"X-Forwarded-Proto": "http"})
        assert https_page.status_code == 200
        assert https_page.headers["Strict-Transport-Security"] == "max-age=31536000"
        token = csrf_token_for(https_client)
        rejected_http_origin = https_client.post(
            "/login/owner",
            data={"username": "owner", "password": "strongOwnerPassword!", "csrf_token": token},
            headers={
                "Origin": "http://testserver",
                "X-Forwarded-Proto": "https",
            },
            follow_redirects=False,
        )
        assert rejected_http_origin.status_code == 403

        accepted_https_origin = https_client.post(
            "/login/owner",
            data={"username": "owner", "password": "strongOwnerPassword!", "csrf_token": token},
            headers={
                "Origin": "https://testserver",
                "X-Forwarded-Proto": "http",
            },
            follow_redirects=False,
        )
        assert accepted_https_origin.status_code == 303
        session_cookie = next(
            value
            for value in accepted_https_origin.headers.get_list("set-cookie")
            if value.startswith("tawar_session=")
        ).lower()
        assert "secure" in session_cookie


def test_user_input_and_audit_error_are_escaped_in_html(
    client: TestClient,
    db_connection: sqlite3.Connection,
    csrf_post,
    monkeypatch,
) -> None:
    payload = "<img src=x onerror=alert(1)>"
    _create_owner(db_connection)
    SqliteUserRepository(db_connection).create(
        payload,
        Role.CASHIER,
        hash_secret("8492"),
    )
    assert (
        csrf_post(
            "/login/owner",
            data={"username": "owner", "password": "strongOwnerPassword!"},
            follow_redirects=False,
        ).status_code
        == 303
    )

    users_response = client.get("/admin/users")
    assert "&lt;img" in users_response.text
    assert payload not in users_response.text

    login_error = csrf_post(
        "/login/owner",
        data={"username": payload, "password": "not-the-password"},
        follow_redirects=False,
    )
    assert login_error.status_code == 400
    assert "&lt;img" in login_error.text
    assert payload not in login_error.text

    audit_response = client.get("/admin/audit?event_type=%3Cscript%3Ealert(1)%3C%2Fscript%3E")
    assert "&lt;script&gt;" in audit_response.text
    assert "<script>alert(1)</script>" not in audit_response.text

    def corrupted_result(self) -> VerificationResult:
        return VerificationResult(False, 1, payload)

    monkeypatch.setattr(SqliteAuditLog, "verify_integrity", corrupted_result)
    htmx_response = client.get(
        "/admin/audit/verify",
        headers={"HX-Request": "true"},
    )
    assert htmx_response.status_code == 200
    assert "&lt;img" in htmx_response.text
    assert payload not in htmx_response.text


def test_setup_escapes_user_input_and_hides_unexpected_errors(
    test_config,
    fake_clock,
    db_connection: sqlite3.Connection,
    monkeypatch,
    caplog,
) -> None:
    payload = "<script>alert(1)</script>"
    app = create_app(test_config, fake_clock)
    with TestClient(app, raise_server_exceptions=False) as setup_client:
        page = setup_client.get("/setup")
        assert page.status_code == 200
        token = setup_client.cookies.get("tawar_csrf_seed")
        assert token is not None
        csrf_token = create_csrf_token(None, token)
        validation_error = setup_client.post(
            "/setup",
            data={
                "venue_name": payload,
                "owner_username": "owner",
                "password": "strongOwnerPassword!",
                "password_confirm": "differentOwnerPassword!",
                "csrf_token": csrf_token,
            },
            headers={"Origin": _origin(setup_client)},
            follow_redirects=False,
        )
        assert validation_error.status_code == 400
        assert "&lt;script&gt;" in validation_error.text
        assert payload not in validation_error.text

        def unexpected_failure(*_args: object, **_kwargs: object) -> None:
            raise RuntimeError("SQLITE_ERROR C:\\private\\tawar-secret.db")

        monkeypatch.setattr(SetupService, "complete_setup", unexpected_failure)
        unexpected_error = setup_client.post(
            "/setup",
            data={
                "venue_name": "Tawara",
                "owner_username": "owner",
                "password": "strongOwnerPassword!",
                "password_confirm": "strongOwnerPassword!",
                "csrf_token": csrf_token,
            },
            headers={"Origin": _origin(setup_client)},
            follow_redirects=False,
        )
        assert unexpected_error.status_code == 500
        assert "SQLITE_ERROR" not in unexpected_error.text
        assert "tawar-secret.db" not in unexpected_error.text
        assert "tawar-secret.db" not in caplog.text
        assert SqliteUserRepository(db_connection).count_active_owners() == 0
        assert (
            db_connection.execute(
                "SELECT COUNT(*) FROM app_meta WHERE key = 'venue_name'"
            ).fetchone()[0]
            == 0
        )
