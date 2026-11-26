"""Rutas de administración de usuarios (/admin/users).

Protegidas por Permission.MANAGE_USERS y Permission.UNLOCK_USER.
"""

from typing import Any

from fastapi import APIRouter, Depends, Form, Request, status
from fastapi.responses import HTMLResponse, RedirectResponse

from tawar.application.services.user_admin import UserService
from tawar.domain.auth import Permission, Role, User
from tawar.interfaces.web.deps import get_user_service, require_permission

router = APIRouter(prefix="/admin/users")


@router.get("", response_class=HTMLResponse)
def list_users(
    request: Request,
    actor: User = Depends(require_permission(Permission.MANAGE_USERS)),
    user_svc: UserService = Depends(get_user_service),
) -> Any:
    users = user_svc.list_users(actor)
    templates = request.app.state.templates
    return templates.TemplateResponse(
        request=request,
        name="admin_users.html",
        context={"users": users, "actor": actor, "roles": list(Role)},
    )


@router.post("/create")
def create_user(
    request: Request,
    username: str = Form(...),
    display_name: str = Form(...),
    role: str = Form(...),
    secret: str = Form(...),
    actor: User = Depends(require_permission(Permission.MANAGE_USERS)),
    user_svc: UserService = Depends(get_user_service),
) -> Any:
    target_role = Role(role)
    user_svc.create_user(
        actor=actor,
        username=username,
        display_name=display_name,
        role=target_role,
        secret=secret,
    )
    return RedirectResponse(url="/admin/users", status_code=status.HTTP_303_SEE_OTHER)


@router.post("/{user_id}/role")
def update_role(
    request: Request,
    user_id: int,
    role: str = Form(...),
    actor: User = Depends(require_permission(Permission.MANAGE_USERS)),
    user_svc: UserService = Depends(get_user_service),
) -> Any:
    target_role = Role(role)
    user_svc.update_user_role(actor, user_id, target_role)
    return RedirectResponse(url="/admin/users", status_code=status.HTTP_303_SEE_OTHER)


@router.post("/{user_id}/toggle-active")
def toggle_active(
    request: Request,
    user_id: int,
    active: bool = Form(...),
    actor: User = Depends(require_permission(Permission.MANAGE_USERS)),
    user_svc: UserService = Depends(get_user_service),
) -> Any:
    user_svc.set_user_active(actor, user_id, active)
    return RedirectResponse(url="/admin/users", status_code=status.HTTP_303_SEE_OTHER)


@router.post("/{user_id}/reset-secret")
def reset_secret(
    request: Request,
    user_id: int,
    new_secret: str = Form(...),
    actor: User = Depends(require_permission(Permission.MANAGE_USERS)),
    user_svc: UserService = Depends(get_user_service),
) -> Any:
    user_svc.reset_user_secret(actor, user_id, new_secret)
    return RedirectResponse(url="/admin/users", status_code=status.HTTP_303_SEE_OTHER)


@router.post("/{user_id}/unlock")
def unlock_user(
    request: Request,
    user_id: int,
    actor: User = Depends(require_permission(Permission.UNLOCK_USER)),
    user_svc: UserService = Depends(get_user_service),
) -> Any:
    user_svc.unlock_user(actor, user_id)
    return RedirectResponse(url="/admin/users", status_code=status.HTTP_303_SEE_OTHER)
