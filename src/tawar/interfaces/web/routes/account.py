"""Rutas de autoservicio de cuenta y pantalla de inicio por rol."""

import sqlite3
from typing import Any

from fastapi import APIRouter, Depends, Form, Request, status
from fastapi.responses import HTMLResponse, RedirectResponse

from tawar.application.services.auth import AuthService
from tawar.application.services.user_admin import UserService
from tawar.domain.auth import Permission, User
from tawar.domain.errors import AuthenticationError, ValidationError
from tawar.infrastructure.db.migrator import Migrator
from tawar.interfaces.web.cookies import clear_csrf_seed_cookie, clear_session_cookie
from tawar.interfaces.web.deps import (
    get_auth_service,
    get_user_service,
    get_current_user,
    get_db_connection,
)

router = APIRouter()


@router.get("/", response_class=HTMLResponse)
def home_dashboard(
    request: Request,
    user: User = Depends(get_current_user),
    conn: sqlite3.Connection = Depends(get_db_connection),
) -> Any:
    """Pantalla principal personalizada según los permisos del rol del usuario."""
    templates = request.app.state.templates
    database_status = "ok"
    schema_version = 0
    try:
        cursor = conn.cursor()
        cursor.execute("SELECT 1")
        cursor.fetchone()
        cursor.close()
        schema_version = Migrator(conn).get_current_schema_version()
    except sqlite3.Error:
        database_status = "error"

    return templates.TemplateResponse(
        request=request,
        name="dashboard.html",
        context={
            "user": user,
            "server_status": "ok" if database_status == "ok" else "degraded",
            "database_status": database_status,
            "schema_version": schema_version,
            "permission_manage_users": Permission.MANAGE_USERS,
            "permission_view_audit": Permission.VIEW_AUDIT,
        },
    )


@router.get("/account/profile", response_class=HTMLResponse)
def profile_page(
    request: Request,
    user: User = Depends(get_current_user),
) -> Any:
    return request.app.state.templates.TemplateResponse(
        request=request,
        name="profile.html",
        context={"user": user},
    )


@router.post("/account/profile")
def profile_submit(
    request: Request,
    display_name: str = Form(...),
    user: User = Depends(get_current_user),
    user_svc: UserService = Depends(get_user_service),
) -> Any:
    user_svc.update_display_name(user, user.id, display_name)
    return RedirectResponse(
        url="/account/profile?toast=profile-saved",
        status_code=status.HTTP_303_SEE_OTHER,
    )


@router.get("/account/secret", response_class=HTMLResponse)
def change_secret_page(
    request: Request,
    user: User = Depends(get_current_user),
) -> Any:
    templates = request.app.state.templates
    return templates.TemplateResponse(
        request=request,
        name="change_secret.html",
        context={"user": user},
    )


@router.post("/account/secret")
def change_secret_submit(
    request: Request,
    current_secret: str = Form(...),
    new_secret: str = Form(...),
    user: User = Depends(get_current_user),
    auth_svc: AuthService = Depends(get_auth_service),
) -> Any:
    templates = request.app.state.templates
    try:
        auth_svc.change_own_secret(
            user.id,
            current_secret,
            new_secret,
            device_id=getattr(request.state, "device_id", "unknown-device"),
            ip=request.client.host if request.client else "127.0.0.1",
        )
    except (AuthenticationError, ValidationError) as exc:
        return templates.TemplateResponse(
            request=request,
            name="change_secret.html",
            context={"user": user, "error": exc.message},
            status_code=400,
        )

    # Reautenticar o redirigir con mensaje de éxito
    response = RedirectResponse(url="/login?toast=secret-updated", status_code=status.HTTP_303_SEE_OTHER)
    clear_session_cookie(response, request.app.state.config)
    clear_csrf_seed_cookie(response, request.app.state.config)
    return response
