"""Ruta de configuración inicial (/setup)."""

from typing import Any

from fastapi import APIRouter, Depends, Form, Request, status
from fastapi.responses import HTMLResponse, RedirectResponse

from tawar.application.services.setup import SetupService
from tawar.interfaces.web.deps import get_setup_service

router = APIRouter()


@router.get("/setup", response_class=HTMLResponse)
def setup_page(
    request: Request,
    setup_svc: SetupService = Depends(get_setup_service),
) -> Any:
    if setup_svc.is_setup_completed():
        from fastapi import HTTPException

        raise HTTPException(status_code=404, detail="El sistema ya está configurado.")

    templates = request.app.state.templates
    return templates.TemplateResponse(
        request=request,
        name="setup.html",
        context={"title": "Configuración Inicial - TAWAR"},
    )


@router.post("/setup")
def setup_submit(
    request: Request,
    venue_name: str = Form(...),
    owner_username: str = Form(...),
    password: str = Form(...),
    password_confirm: str = Form(...),
    setup_svc: SetupService = Depends(get_setup_service),
) -> Any:
    if setup_svc.is_setup_completed():
        from fastapi import HTTPException

        raise HTTPException(status_code=404, detail="El sistema ya está configurado.")

    device_id = getattr(request.state, "device_id", "unknown-device")
    ip = request.client.host if request.client else "127.0.0.1"

    try:
        user = setup_svc.complete_setup(
            venue_name=venue_name,
            owner_username=owner_username,
            password=password,
            password_confirm=password_confirm,
            device_id=device_id,
            ip=ip,
        )
    except Exception as exc:
        templates = request.app.state.templates
        return templates.TemplateResponse(
            request=request,
            name="setup.html",
            context={
                "title": "Configuración Inicial - TAWAR",
                "error": str(exc),
                "venue_name": venue_name,
                "owner_username": owner_username,
            },
            status_code=400,
        )

    # Iniciar sesión automáticamente
    from tawar.interfaces.web.deps import get_auth_service

    auth_svc = get_auth_service(request)
    auth_result = auth_svc.authenticate_owner(
        username=user.username,
        password=password,
        device_id=device_id,
        ip=ip,
    )

    response = RedirectResponse(url="/", status_code=status.HTTP_303_SEE_OTHER)
    response.set_cookie(
        key="tawar_session",
        value=auth_result.raw_token,
        httponly=True,
        samesite="strict",
        path="/",
        secure=False,
    )
    return response
