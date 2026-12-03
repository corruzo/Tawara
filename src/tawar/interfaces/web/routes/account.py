"""Rutas de autoservicio de cuenta y pantalla de inicio por rol."""

from typing import Any
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, Form, Request, status
from fastapi.responses import HTMLResponse, RedirectResponse

from tawar.application.services.auth import AuthService
from tawar.application.services.user_admin import UserService
from tawar.domain.auth import Permission, User
from tawar.domain.errors import AuthenticationError, ValidationError
from tawar.interfaces.web.cookies import clear_csrf_seed_cookie, clear_session_cookie
from tawar.interfaces.web.deps import (
    get_auth_service,
    get_current_user,
    get_user_service,
)

router = APIRouter()


def _account_modal_url(
    return_to: str,
    *,
    toast: str | None = None,
    error: str | None = None,
) -> str:
    if (
        not return_to.startswith("/")
        or return_to.startswith("//")
        or any(char in return_to for char in "\\?#")
    ):
        return_to = "/"

    params = {"modal": "account-modal"}
    if toast:
        params["toast"] = toast
    if error:
        params["account_error"] = error
    return f"{return_to}?{urlencode(params)}"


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


@router.get("/account/profile")
def profile_page(
    user: User = Depends(get_current_user),
) -> RedirectResponse:
    return RedirectResponse(
        url=_account_modal_url("/"),
        status_code=status.HTTP_303_SEE_OTHER,
    )


@router.post("/account/profile")
def profile_submit(
    request: Request,
    display_name: str = Form(...),
    return_to: str | None = Form(None),
    user: User = Depends(get_current_user),
    user_svc: UserService = Depends(get_user_service),
) -> Any:
    try:
        user_svc.update_display_name(user, user.id, display_name)
    except ValidationError as exc:
        return RedirectResponse(
            url=_account_modal_url(return_to or "/", error=exc.message),
            status_code=status.HTTP_303_SEE_OTHER,
        )

    return RedirectResponse(
        url=_account_modal_url(return_to or "/", toast="profile-saved"),
        status_code=status.HTTP_303_SEE_OTHER,
    )


@router.post("/account/update")
def account_update_submit(
    request: Request,
    display_name: str = Form(...),
    current_secret: str = Form(""),
    new_secret: str = Form(""),
    return_to: str | None = Form(None),
    user: User = Depends(get_current_user),
    user_svc: UserService = Depends(get_user_service),
    auth_svc: AuthService = Depends(get_auth_service),
) -> Any:
    """Guarda el perfil y, opcionalmente, cambia la clave desde una única acción."""
    has_current = bool(current_secret.strip())
    has_new = bool(new_secret.strip())
    if has_current != has_new:
        return RedirectResponse(
            url=_account_modal_url(
                return_to or "/", error="Para cambiar la clave debes completar ambos campos."
            ),
            status_code=status.HTTP_303_SEE_OTHER,
        )

    try:
        # Validar y aplicar el cambio de clave antes de modificar el perfil.
        if has_current and has_new:
            auth_svc.change_own_secret(
                user.id,
                current_secret,
                new_secret,
                device_id=getattr(request.state, "device_id", "unknown-device"),
                ip=request.client.host if request.client else "127.0.0.1",
            )
        user_svc.update_display_name(user, user.id, display_name)
    except (AuthenticationError, ValidationError) as exc:
        return RedirectResponse(
            url=_account_modal_url(return_to or "/", error=exc.message),
            status_code=status.HTTP_303_SEE_OTHER,
        )

    if has_current and has_new:
        response = RedirectResponse(
            url="/login?toast=account-updated-secret",
            status_code=status.HTTP_303_SEE_OTHER,
        )
        clear_session_cookie(response, request.app.state.config)
        clear_csrf_seed_cookie(response, request.app.state.config)
        return response

    return RedirectResponse(
        url=_account_modal_url(return_to or "/", toast="profile-saved"),
        status_code=status.HTTP_303_SEE_OTHER,
    )


@router.get("/account/secret")
def change_secret_page(
    user: User = Depends(get_current_user),
) -> RedirectResponse:
    return RedirectResponse(
        url=_account_modal_url("/"),
        status_code=status.HTTP_303_SEE_OTHER,
    )


@router.post("/account/secret")
def change_secret_submit(
    request: Request,
    current_secret: str = Form(...),
    new_secret: str = Form(...),
    return_to: str | None = Form(None),
    user: User = Depends(get_current_user),
    auth_svc: AuthService = Depends(get_auth_service),
) -> Any:
    try:
        auth_svc.change_own_secret(
            user.id,
            current_secret,
            new_secret,
            device_id=getattr(request.state, "device_id", "unknown-device"),
            ip=request.client.host if request.client else "127.0.0.1",
        )
    except (AuthenticationError, ValidationError) as exc:
        return RedirectResponse(
            url=_account_modal_url(return_to or "/", error=exc.message),
            status_code=status.HTTP_303_SEE_OTHER,
        )

    # Reautenticar o redirigir con mensaje de éxito
    response = RedirectResponse(
        url="/login?toast=secret-updated",
        status_code=status.HTTP_303_SEE_OTHER,
    )
    clear_session_cookie(response, request.app.state.config)
    clear_csrf_seed_cookie(response, request.app.state.config)
    return response
