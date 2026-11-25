"""Rutas de consulta y verificación de auditoría (/admin/audit).

Protegidas por Permission.VIEW_AUDIT.
"""

from typing import Any

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import HTMLResponse, JSONResponse

from tawar.application.ports import UserRepositoryPort
from tawar.domain.auth import Permission, User
from tawar.infrastructure.repositories.audit_log import SqliteAuditLog
from tawar.interfaces.web.deps import get_audit_log, get_user_repo, require_permission

router = APIRouter(prefix="/admin/audit")


@router.get("", response_class=HTMLResponse)
def audit_list_page(
    request: Request,
    event_type: str | None = Query(None),
    user_id: int | None = Query(None),
    page: int = Query(1, ge=1),
    actor: User = Depends(require_permission(Permission.VIEW_AUDIT)),
    audit_repo: SqliteAuditLog = Depends(get_audit_log),
    user_repo: UserRepositoryPort = Depends(get_user_repo),
) -> Any:
    limit = 30
    offset = (page - 1) * limit
    records = audit_repo.list_records(
        event_type=event_type,
        user_id=user_id,
        limit=limit,
        offset=offset,
    )
    all_users = user_repo.list_all()
    templates = request.app.state.templates
    return templates.TemplateResponse(
        request=request,
        name="admin_audit.html",
        context={
            "records": records,
            "all_users": all_users,
            "selected_event": event_type or "",
            "selected_user": user_id,
            "page": page,
        },
    )


@router.get("/verify")
def verify_audit_chain(
    request: Request,
    actor: User = Depends(require_permission(Permission.VIEW_AUDIT)),
    audit_repo: SqliteAuditLog = Depends(get_audit_log),
) -> Any:
    result = audit_repo.verify_integrity()
    if "HX-Request" in request.headers:
        if result.valid:
            html = (
                '<div style="background: #14532d; color: #86efac; padding: 12px; '
                'border-radius: 6px; font-weight: bold;">'
                "✓ Cadena de auditoría ÍNTEGRA. Todos los hashes y secuencias son válidos."
                "</div>"
            )
        else:
            html = (
                '<div style="background: #7f1d1d; color: #fca5a5; padding: 12px; '
                'border-radius: 6px; font-weight: bold;">'
                f"✗ INTEGRIDAD COMPROMETIDA en seq {result.failing_seq}: {result.reason}"
                "</div>"
            )
        return HTMLResponse(content=html)

    return JSONResponse(
        content={
            "valid": result.valid,
            "failing_seq": result.failing_seq,
            "reason": result.reason,
        }
    )
