"""Rutas de consulta y verificación de auditoría (/admin/audit).

Protegidas por Permission.VIEW_AUDIT.
"""

from html import escape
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
    limit = 25
    total_records = audit_repo.count_records(event_type=event_type, user_id=user_id)
    total_pages = max(1, (total_records + limit - 1) // limit)
    page = min(page, total_pages)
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
        name=(
            "partials/admin_audit_region.html"
            if request.headers.get("X-Tawar-Live") == "true"
            else "admin_audit.html"
        ),
        context={
            "records": records,
            "all_users": all_users,
            "selected_event": event_type or "",
            "selected_user": user_id,
            "page": page,
            "page_size": limit,
            "total_records": total_records,
            "total_pages": total_pages,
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
                '<div class="audit-integrity audit-integrity--valid">'
                "✓ Cadena de auditoría ÍNTEGRA. Todos los hashes y secuencias son válidos."
                "</div>"
            )
        else:
            html = (
                '<div class="audit-integrity audit-integrity--invalid">'
                f"✗ INTEGRIDAD COMPROMETIDA en seq {escape(str(result.failing_seq))}: "
                f"{escape(result.reason or 'Detalle no disponible')}"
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
