"""Rutas de autoservicio de cuenta y pantalla de inicio por rol."""

from typing import Any

from fastapi import APIRouter, Depends, Form, Request, status
from fastapi.responses import HTMLResponse, RedirectResponse

from tawar.application.services.auth import AuthService
from tawar.domain.auth import User
from tawar.domain.errors import AuthenticationError, ValidationError
from tawar.interfaces.web.deps import get_auth_service, get_current_user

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
        context={"user": user},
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
        auth_svc.change_own_secret(user.id, current_secret, new_secret)
    except (AuthenticationError, ValidationError) as exc:
        return templates.TemplateResponse(
            request=request,
            name="change_secret.html",
            context={"user": user, "error": exc.message},
            status_code=400,
        )

    # Reautenticar o redirigir con mensaje de éxito
    return RedirectResponse(url="/login", status_code=status.HTTP_303_SEE_OTHER)
