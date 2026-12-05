"""Pruebas de integración de autenticación, lockout, inactividad y seguridad."""

import sqlite3
from datetime import timedelta

from fastapi.testclient import TestClient

from tawar.domain.auth import Role
from tawar.infrastructure.clock import FakeClock
from tawar.infrastructure.repositories.user import SqliteUserRepository
from tawar.infrastructure.security.hasher import hash_secret


def setup_users(conn: sqlite3.Connection) -> None:
    user_repo = SqliteUserRepository(conn)
    user_repo.create("el_dueno", Role.OWNER, hash_secret("claveDueño12345"))
    user_repo.create("cajero1", Role.CASHIER, hash_secret("8492"))
    user_repo.create("supervisor1", Role.SUPERVISOR, hash_secret("849201"))


def test_login_and_owner_admin_pages_load(
    client: TestClient, db_connection: sqlite3.Connection, csrf_post
) -> None:
    setup_users(db_connection)

    assert client.get("/login").status_code == 200
    login_page = client.get("/login")
    assert 'name="username"' in login_page.text
    assert 'name="secret"' in login_page.text
    assert 'class="staff-card"' not in login_page.text
    assert client.get("/login/owner", follow_redirects=False).status_code == 303

    login_response = csrf_post(
        "/login",
        data={"username": "el_dueno", "secret": "claveDueño12345"},
        follow_redirects=False,
    )
    assert login_response.status_code == 303
    client.cookies.set("tawar_session", login_response.cookies["tawar_session"])

    assert client.get("/admin/users").status_code == 200
    assert client.get("/admin/audit").status_code == 200


def test_pin_login_staff(client: TestClient, db_connection: sqlite3.Connection, csrf_post) -> None:
    setup_users(db_connection)
    user_repo = SqliteUserRepository(db_connection)
    cajero = user_repo.get_by_username("cajero1")
    assert cajero is not None

    # Login correcto
    response = csrf_post(
        "/login",
        data={"username": "cajero1", "secret": "8492"},
        follow_redirects=False,
    )
    assert response.status_code == 303
    assert "tawar_session" in response.cookies


def test_failed_unified_login_shows_error(
    client: TestClient,
    db_connection: sqlite3.Connection,
    csrf_post,
) -> None:
    setup_users(db_connection)
    user_repo = SqliteUserRepository(db_connection)
    cajero = user_repo.get_by_username("cajero1")
    assert cajero is not None

    response = csrf_post(
        "/login",
        data={"username": cajero.username, "secret": "0001"},
        follow_redirects=False,
    )

    assert response.status_code == 400
    assert "cajero1" in response.text


def test_unified_login_accepts_recovery_owner(
    client: TestClient,
    db_connection: sqlite3.Connection,
    csrf_post,
) -> None:
    user_repo = SqliteUserRepository(db_connection)
    user_repo.create("admin", Role.OWNER, hash_secret("Nixiton27$"))

    response = csrf_post(
        "/login",
        data={"username": "admin", "secret": "Nixiton27$"},
        follow_redirects=False,
    )

    assert response.status_code == 303
    assert "tawar_session" in response.cookies


def test_dashboard_permission_navigation_and_server_status(
    client: TestClient,
    db_connection: sqlite3.Connection,
    csrf_post,
) -> None:
    setup_users(db_connection)

    owner_login = csrf_post(
        "/login/owner",
        data={"username": "el_dueno", "password": "claveDueño12345"},
        follow_redirects=False,
    )
    client.cookies.set("tawar_session", owner_login.cookies["tawar_session"])
    owner_page = client.get("/")
    assert owner_page.status_code == 200
    assert "Personal y accesos" in owner_page.text
    assert "Auditoría y actividad" in owner_page.text
    assert 'class="app-sidebar"' in owner_page.text
    assert 'href="/admin/users" class="sidebar-link' in owner_page.text
    assert 'href="/admin/audit" class="sidebar-link' in owner_page.text
    assert 'id="account-modal"' in owner_page.text
    sidebar_nav = owner_page.text.split('<nav class="sidebar-nav"', 1)[1].split("</nav>", 1)[0]
    assert "Mi cuenta" not in sidebar_nav
    assert 'id="profile-dropdown"' in owner_page.text
    assert owner_page.text.count('data-modal-open="account-modal"') == 1
    assert 'action="/account/update" class="account-unified-form"' in owner_page.text
    assert owner_page.text.count(">Guardar cambios</button>") == 1
    assert 'action="/account/profile" class="form-stack account-form"' not in owner_page.text
    assert 'action="/account/secret" class="form-stack account-form"' not in owner_page.text
    assert 'name="current_secret"' in owner_page.text
    assert 'name="new_secret"' in owner_page.text
    assert 'action="/logout"' in owner_page.text
    assert "data-modal-autopen" not in owner_page.text
    assert "Cerrar sesión" in owner_page.text
    assert "Mi cuenta" in owner_page.text

    client.cookies.clear()
    cajero_repo = SqliteUserRepository(db_connection)
    cajero = cajero_repo.get_by_username("cajero1")
    assert cajero is not None
    cashier_login = csrf_post(
        "/login/staff",
        data={"user_id": cajero.id, "pin": "8492"},
        follow_redirects=False,
    )
    client.cookies.set("tawar_session", cashier_login.cookies["tawar_session"])
    cashier_page = client.get("/")
    assert cashier_page.status_code == 200
    assert 'class="app-sidebar"' in cashier_page.text
    assert "Personal y accesos" not in cashier_page.text
    assert "Auditoría y actividad" not in cashier_page.text
    assert "Catálogo" in cashier_page.text
    assert "Sin módulos administrativos" not in cashier_page.text
    assert 'data-modal-open="account-modal"' in cashier_page.text


def test_lockout_after_five_failed_attempts(
    client: TestClient,
    db_connection: sqlite3.Connection,
    fake_clock: FakeClock,
    csrf_post,
) -> None:
    setup_users(db_connection)
    user_repo = SqliteUserRepository(db_connection)
    cajero = user_repo.get_by_username("cajero1")
    assert cajero is not None

    # 5 intentos fallidos
    for _ in range(5):
        resp = csrf_post(
            "/login/staff",
            data={"user_id": cajero.id, "pin": "0001"},
            follow_redirects=False,
        )
        assert resp.status_code == 400

    # Sexto intento bloqueado temporalmente
    resp_blocked = csrf_post(
        "/login/staff",
        data={"user_id": cajero.id, "pin": "8492"},
        follow_redirects=False,
    )
    assert resp_blocked.status_code == 400
    assert "Credenciales inválidas o inicio de sesión temporalmente limitado." in resp_blocked.text

    # Avanzar el reloj 6 minutos con FakeClock
    fake_clock.set_time(fake_clock.now_utc() + timedelta(minutes=6))

    # Ahora debe permitir iniciar sesión
    resp_unlocked = csrf_post(
        "/login/staff",
        data={"user_id": cajero.id, "pin": "8492"},
        follow_redirects=False,
    )
    assert resp_unlocked.status_code == 303


def test_session_idle_timeout(
    client: TestClient,
    db_connection: sqlite3.Connection,
    fake_clock: FakeClock,
    csrf_post,
) -> None:
    setup_users(db_connection)
    user_repo = SqliteUserRepository(db_connection)
    cajero = user_repo.get_by_username("cajero1")
    assert cajero is not None

    # Login cajero
    resp_login = csrf_post(
        "/login/staff",
        data={"user_id": cajero.id, "pin": "8492"},
        follow_redirects=False,
    )
    token = resp_login.cookies["tawar_session"]

    # Acceso normal dentro del tiempo
    client.cookies.set("tawar_session", token)
    resp_home = client.get("/")
    assert resp_home.status_code == 200

    # Avanzar reloj 181 segundos (inactividad superada para staff)
    fake_clock.set_time(fake_clock.now_utc() + timedelta(seconds=185))

    # Intento de acceso redirige a /locked
    resp_locked = client.get("/", follow_redirects=False)
    assert resp_locked.status_code == 303
    assert resp_locked.headers["location"] == "/locked"

    # Desbloquear con PIN
    resp_unlock = csrf_post("/unlock", data={"secret": "8492"}, follow_redirects=False)
    assert resp_unlock.status_code == 303

    # Sesión reanudada
    assert client.get("/").status_code == 200


def test_permissions_access_control(
    client: TestClient, db_connection: sqlite3.Connection, csrf_post
) -> None:
    setup_users(db_connection)
    user_repo = SqliteUserRepository(db_connection)
    cajero = user_repo.get_by_username("cajero1")
    assert cajero is not None

    resp_login = csrf_post(
        "/login/staff",
        data={"user_id": cajero.id, "pin": "8492"},
        follow_redirects=False,
    )
    client.cookies.set("tawar_session", resp_login.cookies["tawar_session"])

    # Cajero intentando acceder a /admin/users da 403
    resp_admin = client.get("/admin/users")
    assert resp_admin.status_code == 403
    assert "Acceso Denegado" in resp_admin.text
    assert "Tu cuenta no tiene acceso a esta función" in resp_admin.text
    assert "manage_users" not in resp_admin.text


def test_last_owner_cannot_be_deactivated(
    client: TestClient, db_connection: sqlite3.Connection, csrf_post
) -> None:
    setup_users(db_connection)
    user_repo = SqliteUserRepository(db_connection)
    owner = user_repo.get_by_username("el_dueno")
    assert owner is not None

    # Login como owner
    resp_login = csrf_post(
        "/login/owner",
        data={"username": "el_dueno", "password": "claveDueño12345"},
        follow_redirects=False,
    )
    client.cookies.set("tawar_session", resp_login.cookies["tawar_session"])

    # Intentar desactivar al único owner
    resp_deactivate = csrf_post(
        f"/admin/users/{owner.id}/toggle-active",
        data={"active": "false"},
    )
    assert resp_deactivate.status_code == 409
    assert "No se puede desactivar al único dueño" in resp_deactivate.text


def test_profile_name_can_be_updated(
    client: TestClient, db_connection: sqlite3.Connection, csrf_post
) -> None:
    setup_users(db_connection)
    login = csrf_post(
        "/login",
        data={"username": "el_dueno", "secret": "claveDueño12345"},
        follow_redirects=False,
    )
    client.cookies.set("tawar_session", login.cookies["tawar_session"])

    page = client.get("/account/profile", follow_redirects=False)
    assert page.status_code == 303
    assert page.headers["location"] == "/?modal=account-modal"
    modal_page = client.get(page.headers["location"])
    assert 'action="/account/update" class="account-unified-form"' in modal_page.text

    response = csrf_post(
        "/account/update",
        data={
            "display_name": "Elena García",
            "current_secret": "",
            "new_secret": "",
            "return_to": "/",
        },
        follow_redirects=False,
    )
    assert response.status_code == 303
    assert response.headers["location"] == "/?modal=account-modal&toast=profile-saved"
    modal_page = client.get(response.headers["location"])
    assert "data-modal-autopen" in modal_page.text
    assert 'name="current_secret"' in modal_page.text
    assert 'id="account-new-secret"' in modal_page.text
    assert 'minlength="10" maxlength="512"' in modal_page.text
    assert "Contraseña de propietario: mínimo 10 caracteres." in modal_page.text

    user = SqliteUserRepository(db_connection).get_by_username("el_dueno")
    assert user is not None
    assert user.display_name == "Elena García"


def test_invalid_modal_secret_returns_to_open_account_dialog(
    client: TestClient, db_connection: sqlite3.Connection, csrf_post
) -> None:
    setup_users(db_connection)
    login = csrf_post(
        "/login",
        data={"username": "el_dueno", "secret": "claveDueño12345"},
        follow_redirects=False,
    )
    client.cookies.set("tawar_session", login.cookies["tawar_session"])

    response = csrf_post(
        "/account/secret",
        data={
            "current_secret": "claveIncorrecta",
            "new_secret": "NuevaClave12345",
            "return_to": "/",
        },
        follow_redirects=False,
    )
    assert response.status_code == 303
    assert response.headers["location"].startswith("/?modal=account-modal&account_error=")

    modal_page = client.get(response.headers["location"])
    assert "data-modal-autopen" in modal_page.text
    assert 'class="alert alert-error account-form-error"' in modal_page.text


def test_user_creation_uses_modal_and_table_actions(
    client: TestClient, db_connection: sqlite3.Connection, csrf_post
) -> None:
    setup_users(db_connection)
    login = csrf_post(
        "/login",
        data={"username": "el_dueno", "secret": "claveDueño12345"},
        follow_redirects=False,
    )
    client.cookies.set("tawar_session", login.cookies["tawar_session"])

    page = client.get("/admin/users")
    assert page.status_code == 200
    assert 'id="create-user-modal"' in page.text
    assert 'data-modal-open="create-user-modal"' in page.text
    assert "Editar" in page.text
    assert "Desactivar" in page.text
    assert "Restablecer acceso" in page.text
    assert page.text.count('id="edit-user-modal"') == 1
    assert page.text.count('id="reset-user-modal"') == 1
    assert "data-user-edit" in page.text
    assert "data-user-reset" in page.text
    assert "data-role-secret-input" in page.text
    assert "data-role-secret-help" in page.text
    assert 'data-user-role="owner"' in page.text

    response = csrf_post(
        "/admin/users/create",
        data={
            "username": "cajero2",
            "display_name": "Carlos Pérez",
            "role": "cashier",
            "secret": "4826",
        },
        follow_redirects=False,
    )
    assert response.status_code == 303
    assert "user-created" in response.headers["location"]
    user = SqliteUserRepository(db_connection).get_by_username("cajero2")
    assert user is not None
    assert user.display_name == "Carlos Pérez"


def test_invalid_user_roles_are_rejected_by_form_validation(
    client: TestClient, db_connection: sqlite3.Connection, csrf_post
) -> None:
    setup_users(db_connection)
    login = csrf_post(
        "/login/owner",
        data={"username": "el_dueno", "password": "claveDueño12345"},
        follow_redirects=False,
    )
    assert login.status_code == 303
    client.cookies.set("tawar_session", login.cookies["tawar_session"])

    invalid_create = csrf_post(
        "/admin/users/create",
        data={
            "username": "intruso",
            "display_name": "Usuario inválido",
            "role": "superadmin",
            "secret": "4826",
        },
        follow_redirects=False,
    )
    assert invalid_create.status_code == 422
    assert SqliteUserRepository(db_connection).get_by_username("intruso") is None

    cashier = SqliteUserRepository(db_connection).get_by_username("cajero1")
    assert cashier is not None
    invalid_update = csrf_post(
        f"/admin/users/{cashier.id}/role",
        data={"role": "superadmin"},
        follow_redirects=False,
    )
    assert invalid_update.status_code == 422
    updated_cashier = SqliteUserRepository(db_connection).get_by_id(cashier.id)
    assert updated_cashier is not None
    assert updated_cashier.role is Role.CASHIER
