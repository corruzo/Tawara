"""Rutas de administración de usuarios (/admin/users).

Protegidas por Permission.MANAGE_USERS y Permission.UNLOCK_USER.
"""

from typing import Any

from fastapi import APIRouter, Depends, Form, Query, Request, status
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
    page: int = Query(1, ge=1),
    search: str = Query("", max_length=100),
) -> Any:
    all_users = list(user_svc.list_users(actor))
    normalized_search = search.strip().casefold()
    if normalized_search:
        all_users = [
            u
            for u in all_users
            if normalized_search in u.username.casefold()
            or normalized_search in (u.display_name or "").casefold()
        ]
    page_size = 15
    total_users = len(all_users)
    total_pages = max(1, (total_users + page_size - 1) // page_size)
    page = min(page, total_pages)
    users = all_users[(page - 1) * page_size : page * page_size]
    templates = request.app.state.templates
    return templates.TemplateResponse(
        request=request,
        name=(
            "partials/admin_users_region.html"
            if request.headers.get("X-Tawar-Live") == "true"
            else "admin_users.html"
        ),
        context={
            "users": users,
            "actor": actor,
            "roles": list(Role),
            "page": page,
            "page_size": page_size,
            "total_users": total_users,
            "total_pages": total_pages,
            "search": search,
            "toast": request.query_params.get("toast", ""),
        },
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
    return RedirectResponse(
        url="/admin/users?toast=user-created",
        status_code=status.HTTP_303_SEE_OTHER,
    )


@router.post("/{user_id}/update")
def update_user(
    request: Request,
    user_id: int,
    display_name: str = Form(...),
    role: str = Form(...),
    actor: User = Depends(require_permission(Permission.MANAGE_USERS)),
    user_svc: UserService = Depends(get_user_service),
) -> Any:
    user_svc.update_user_profile(actor, user_id, display_name, Role(role))
    return RedirectResponse(
        url="/admin/users?toast=user-updated",
        status_code=status.HTTP_303_SEE_OTHER,
    )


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
    return RedirectResponse(
        url="/admin/users?toast=role-updated",
        status_code=status.HTTP_303_SEE_OTHER,
    )


@router.post("/{user_id}/toggle-active")
def toggle_active(
    request: Request,
    user_id: int,
    active: bool = Form(...),
    actor: User = Depends(require_permission(Permission.MANAGE_USERS)),
    user_svc: UserService = Depends(get_user_service),
) -> Any:
    user_svc.set_user_active(actor, user_id, active)
    return RedirectResponse(
        url="/admin/users?toast=user-status-updated",
        status_code=status.HTTP_303_SEE_OTHER,
    )


@router.post("/{user_id}/reset-secret")
def reset_secret(
    request: Request,
    user_id: int,
    new_secret: str = Form(...),
    actor: User = Depends(require_permission(Permission.MANAGE_USERS)),
    user_svc: UserService = Depends(get_user_service),
) -> Any:
    user_svc.reset_user_secret(actor, user_id, new_secret)
    return RedirectResponse(
        url="/admin/users?toast=secret-reset",
        status_code=status.HTTP_303_SEE_OTHER,
    )


@router.post("/{user_id}/unlock")
def unlock_user(
    request: Request,
    user_id: int,
    actor: User = Depends(require_permission(Permission.UNLOCK_USER)),
    user_svc: UserService = Depends(get_user_service),
) -> Any:
    user_svc.unlock_user(actor, user_id)
    return RedirectResponse(
        url="/admin/users?toast=user-unlocked",
        status_code=status.HTTP_303_SEE_OTHER,
    )
