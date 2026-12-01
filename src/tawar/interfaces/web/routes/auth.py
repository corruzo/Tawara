"""Rutas de autenticación, login de personal, login de dueño, bloqueo y desbloqueo."""

from typing import Any

from fastapi import APIRouter, Depends, Form, Request, Response, status
from fastapi.responses import HTMLResponse, RedirectResponse

from tawar.application.ports import UserRepositoryPort
from tawar.application.services.auth import AuthService
from tawar.domain.errors import AuthenticationError
from tawar.interfaces.web.cookies import (
    SESSION_COOKIE,
    clear_csrf_seed_cookie,
    clear_session_cookie,
    set_session_cookie,
)
from tawar.interfaces.web.deps import get_auth_service, get_user_repo

router = APIRouter()


def _valid_login_text(value: str, max_length: int) -> bool:
    if len(value) > max_length:
        return False
    return not any(ord(character) < 32 or ord(character) == 127 for character in value)


@router.get("/login", response_class=HTMLResponse)
def login_staff_page(
    request: Request,
) -> Any:
    """Pantalla única de inicio de sesión."""
    templates = request.app.state.templates
    return templates.TemplateResponse(
        request=request,
        name="login_staff.html",
        context={},
    )


@router.post("/login")
def login_submit(
    request: Request,
    username: str = Form(...),
    secret: str = Form(...),
    auth_svc: AuthService = Depends(get_auth_service),
    user_repo: UserRepositoryPort = Depends(get_user_repo),
) -> Any:
    device_id = getattr(request.state, "device_id", "unknown-device")
    ip = request.client.host if request.client else "127.0.0.1"
    normalized_username = username.strip()

    if not _valid_login_text(normalized_username, 100) or not normalized_username:
        templates = request.app.state.templates
        return templates.TemplateResponse(
            request=request,
            name="login_staff.html",
            context={"error": "Credenciales inválidas o inicio de sesión temporalmente limitado."},
            status_code=400,
        )
    if not _valid_login_text(secret, 512):
        templates = request.app.state.templates
        return templates.TemplateResponse(
            request=request,
            name="login_staff.html",
            context={
                "error": "Credenciales inválidas o inicio de sesión temporalmente limitado.",
                "username": normalized_username,
            },
            status_code=400,
        )

    user = user_repo.get_by_username(normalized_username)

    try:
        if user is not None and user.role.value in {"cashier", "supervisor"}:
            result = auth_svc.authenticate_staff_by_pin(
                user_id=user.id,
                pin=secret,
                device_id=device_id,
                ip=ip,
                previous_token=request.cookies.get(SESSION_COOKIE),
            )
        else:
            result = auth_svc.authenticate_owner(
                username=username,
                password=secret,
                device_id=device_id,
                ip=ip,
                previous_token=request.cookies.get(SESSION_COOKIE),
            )
    except AuthenticationError as exc:
        templates = request.app.state.templates
        return templates.TemplateResponse(
            request=request,
            name="login_staff.html",
            context={"error": exc.message, "username": username},
            status_code=400,
        )

    redirect_url = "/"
    if "HX-Request" in request.headers:
        response = Response(status_code=200, headers={"HX-Redirect": redirect_url})
    else:
        response = RedirectResponse(url=redirect_url, status_code=status.HTTP_303_SEE_OTHER)

    set_session_cookie(response, result.raw_token, request.app.state.config)
    clear_csrf_seed_cookie(response, request.app.state.config)
    return response


@router.post("/login/staff")
def login_staff_submit(
    request: Request,
    user_id: int = Form(...),
    pin: str = Form(...),
    auth_svc: AuthService = Depends(get_auth_service),
) -> Any:
    """Compatibilidad con clientes existentes; el flujo visible usa /login."""
    device_id = getattr(request.state, "device_id", "unknown-device")
    ip = request.client.host if request.client else "127.0.0.1"
    try:
        result = auth_svc.authenticate_staff_by_pin(
            user_id=user_id,
            pin=pin,
            device_id=device_id,
            ip=ip,
            previous_token=request.cookies.get(SESSION_COOKIE),
        )
    except AuthenticationError as exc:
        templates = request.app.state.templates
        return templates.TemplateResponse(
            request=request,
            name="login_staff.html",
            context={"error": exc.message},
            status_code=400,
        )
    response = RedirectResponse(url="/", status_code=status.HTTP_303_SEE_OTHER)
    set_session_cookie(response, result.raw_token, request.app.state.config)
    clear_csrf_seed_cookie(response, request.app.state.config)
    return response


@router.get("/login/owner", response_class=HTMLResponse)
def login_owner_page(request: Request) -> Any:
    return RedirectResponse(url="/login", status_code=status.HTTP_303_SEE_OTHER)


@router.post("/login/owner")
def login_owner_submit(
    request: Request,
    username: str = Form(...),
    password: str = Form(...),
    auth_svc: AuthService = Depends(get_auth_service),
) -> Any:
    device_id = getattr(request.state, "device_id", "unknown-device")
    ip = request.client.host if request.client else "127.0.0.1"

    try:
        result = auth_svc.authenticate_owner(
            username=username,
            password=password,
            device_id=device_id,
            ip=ip,
            previous_token=request.cookies.get(SESSION_COOKIE),
        )
    except AuthenticationError as exc:
        templates = request.app.state.templates
        return templates.TemplateResponse(
            request=request,
            name="login_staff.html",
            context={"error": exc.message, "username": username},
            status_code=400,
        )

    response = RedirectResponse(url="/", status_code=status.HTTP_303_SEE_OTHER)
    set_session_cookie(response, result.raw_token, request.app.state.config)
    clear_csrf_seed_cookie(response, request.app.state.config)
    return response


@router.get("/locked", response_class=HTMLResponse)
def locked_page(request: Request) -> Any:
    """Pantalla de sesión bloqueada por inactividad."""
    token = request.cookies.get(SESSION_COOKIE)
    if not token:
        return RedirectResponse(url="/login")

    auth_svc = get_auth_service(request)
    try:
        user, session, _ = auth_svc.validate_session(token)
    except AuthenticationError:
        response = RedirectResponse(url="/login")
        clear_session_cookie(response, request.app.state.config)
        return response

    templates = request.app.state.templates
    return templates.TemplateResponse(
        request=request,
        name="locked.html",
        context={"user": user},
    )


@router.post("/unlock")
def unlock_submit(
    request: Request,
    secret: str = Form(...),
    auth_svc: AuthService = Depends(get_auth_service),
) -> Any:
    token = request.cookies.get(SESSION_COOKIE)
    if not token:
        return RedirectResponse(url="/login")

    try:
        auth_svc.unlock_session(
            token,
            secret,
            ip=request.client.host if request.client else "127.0.0.1",
        )
    except AuthenticationError as exc:
        try:
            user, _, _ = auth_svc.validate_session(token)
        except AuthenticationError:
            response = RedirectResponse(url="/login", status_code=status.HTTP_303_SEE_OTHER)
            clear_session_cookie(response, request.app.state.config)
            clear_csrf_seed_cookie(response, request.app.state.config)
            return response
        templates = request.app.state.templates
        return templates.TemplateResponse(
            request=request,
            name="locked.html",
            context={"error": exc.message, "user": user},
            status_code=400,
        )

    return RedirectResponse(url="/", status_code=status.HTTP_303_SEE_OTHER)


@router.post("/logout")
def logout_submit(
    request: Request,
    auth_svc: AuthService = Depends(get_auth_service),
) -> Any:
    token = request.cookies.get(SESSION_COOKIE)
    if token:
        auth_svc.logout_session(token)

    response = RedirectResponse(url="/login", status_code=status.HTTP_303_SEE_OTHER)
    clear_session_cookie(response, request.app.state.config)
    clear_csrf_seed_cookie(response, request.app.state.config)
    return response
