"""Inyección de dependencias para los endpoints web de FastAPI."""

import sqlite3
from collections.abc import Callable
from typing import cast

from fastapi import HTTPException, Request

from tawar.application.ports import (
    AppMetaRepositoryPort,
    AuditLogPort,
    ClockPort,
    LoginAttemptRepositoryPort,
    SessionRepositoryPort,
    UnitOfWorkPort,
    UserRepositoryPort,
)
from tawar.application.services.auth import AuthService
from tawar.application.services.inventory import InventoryService
from tawar.application.services.inventory_operations import InventoryOperationsService
from tawar.application.services.setup import SetupService
from tawar.application.services.user_admin import UserService
from tawar.config import Config
from tawar.domain.auth import Permission, User
from tawar.domain.errors import AuthenticationError, AuthorizationError
from tawar.infrastructure.db.uow import SqliteUnitOfWork
from tawar.infrastructure.repositories.app_meta import SqliteAppMetaRepository
from tawar.infrastructure.repositories.audit_log import SqliteAuditLog
from tawar.infrastructure.repositories.session import (
    SqliteLoginAttemptRepository,
    SqliteSessionRepository,
)
from tawar.infrastructure.repositories.user import SqliteUserRepository
from tawar.interfaces.web.cookies import SESSION_COOKIE


def get_config(request: Request) -> Config:
    return cast(Config, request.app.state.config)


def get_clock(request: Request) -> ClockPort:
    return cast(ClockPort, request.app.state.clock)


def get_db_connection(request: Request) -> sqlite3.Connection:
    conn = getattr(request.state, "db_connection", None)
    if not isinstance(conn, sqlite3.Connection):
        raise RuntimeError("La conexión SQLite solo está disponible durante una solicitud HTTP.")
    return conn


def get_uow(request: Request) -> UnitOfWorkPort:
    return SqliteUnitOfWork(get_db_connection(request))


def get_meta_repo(request: Request) -> AppMetaRepositoryPort:
    return SqliteAppMetaRepository(get_db_connection(request))


def get_user_repo(request: Request) -> UserRepositoryPort:
    return SqliteUserRepository(get_db_connection(request))


def get_session_repo(request: Request) -> SessionRepositoryPort:
    return SqliteSessionRepository(get_db_connection(request))


def get_attempt_repo(request: Request) -> LoginAttemptRepositoryPort:
    return SqliteLoginAttemptRepository(get_db_connection(request))


def get_audit_log(request: Request) -> AuditLogPort:
    return SqliteAuditLog(get_db_connection(request))


def get_setup_service(request: Request) -> SetupService:
    return SetupService(
        uow=get_uow(request),
        user_repo=get_user_repo(request),
        meta_repo=get_meta_repo(request),
        clock=get_clock(request),
        audit=get_audit_log(request),
    )


def get_auth_service(request: Request) -> AuthService:
    return build_auth_service(
        get_config(request),
        get_clock(request),
        get_db_connection(request),
    )


def build_auth_service(
    config: Config,
    clock: ClockPort,
    conn: sqlite3.Connection,
) -> AuthService:
    return AuthService(
        uow=SqliteUnitOfWork(conn),
        user_repo=SqliteUserRepository(conn),
        session_repo=SqliteSessionRepository(conn),
        attempt_repo=SqliteLoginAttemptRepository(conn),
        clock=clock,
        audit=SqliteAuditLog(conn),
        idle_timeout_staff_seconds=config.idle_timeout_staff_seconds,
        idle_timeout_owner_seconds=config.idle_timeout_owner_seconds,
    )


def get_inventory_service(request: Request) -> InventoryService:
    conn = get_db_connection(request)
    return InventoryService(
        connection=conn,
        uow=SqliteUnitOfWork(conn),
        clock=get_clock(request),
        audit=SqliteAuditLog(conn),
    )



def get_inventory_operations_service(request: Request) -> InventoryOperationsService:
    conn = get_db_connection(request)
    return InventoryOperationsService(
        connection=conn,
        uow=SqliteUnitOfWork(conn),
        clock=get_clock(request),
        audit=SqliteAuditLog(conn),
    )


def get_user_service(request: Request) -> UserService:
    return UserService(
        uow=get_uow(request),
        user_repo=get_user_repo(request),
        session_repo=get_session_repo(request),
        clock=get_clock(request),
        audit=get_audit_log(request),
    )


def get_current_user(request: Request) -> User:
    """Extrae y valida el usuario activo a partir de la cookie de sesión."""
    token = request.cookies.get(SESSION_COOKIE)
    if not token:
        raise AuthenticationError("Sesión no iniciada.")

    auth_svc = get_auth_service(request)
    is_live_refresh = (
        request.method.upper() == "GET"
        and request.headers.get("X-Tawar-Live") == "true"
        and request.url.path in {"/admin/users", "/admin/audit", "/inventory/catalog"}
    )
    user, session, is_locked = auth_svc.validate_session(
        token,
        touch_last_seen=not is_live_refresh,
    )

    if is_locked:
        # Si la sesión está bloqueada, lanzar error para manejo o redirección a /locked
        raise HTTPException(status_code=307, detail="Sesión bloqueada por inactividad")

    request.state.current_user = user
    request.state.current_session = session
    return user


def require_permission(perm: Permission) -> Callable[[Request], User]:
    """Fábrica de dependencias para verificar permisos en endpoints."""

    def _dependency(request: Request) -> User:
        user = get_current_user(request)
        if not user.has_permission(perm):
            raise AuthorizationError(f"No cuenta con el permiso requerido: '{perm.value}'.")
        return user

    return _dependency
