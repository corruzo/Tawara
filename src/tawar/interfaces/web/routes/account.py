"""Rutas de autoservicio de cuenta y pantalla de inicio por rol."""

from typing import Any

from fastapi import APIRouter, Depends, Form, Request, status
from fastapi.responses import HTMLResponse, RedirectResponse

from tawar.application.services.auth import AuthService
from tawar.application.services.user_admin import UserService
from tawar.domain.auth import Permission, User
from tawar.domain.errors import AuthenticationError, ValidationError
from tawar.interfaces.web.cookies import clear_csrf_seed_cookie, clear_session_cookie
from tawar.interfaces.web.deps import (
    get_auth_service,
    get_user_service,
    get_current_user,
)

router = APIRouter()


@router.get("/", response_class=HTMLResponse)
def home_dashboard(
    request: Request,
    user: User = Depends(get_current_user),
) -> Any:
    """Pantalla principal personalizada según los permisos del rol del usuario."""
    templates = request.app.state.templates


    return templates.TemplateResponse(
        request=request,
        name="dashboard.html",
        context={
            "user": user,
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
    response = RedirectResponse(\n        url="/login?toast=secret-updated",\n        status_code=status.HTTP_303_SEE_OTHER,\n    )
    clear_session_cookie(response, request.app.state.config)
    clear_csrf_seed_cookie(response, request.app.state.config)
    return response
