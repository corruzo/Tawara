"""Mapeador y manejador centralizado de errores para la interfaz web.

Convierte excepciones de dominio propias y errores HTTP en respuestas estandarizadas
con páginas HTML en español amigables y códigos de estado limpios, sin trazas técnicas.
"""

import logging
import sqlite3
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response
from fastapi.templating import Jinja2Templates

from tawar.domain.errors import (
    AuthenticationError,
    AuthorizationError,
    ConflictError,
    DomainError,
    NotFoundError,
    ValidationError,
)
from tawar.interfaces.web.security_headers import apply_security_headers

logger = logging.getLogger(__name__)


def register_error_handlers(app: FastAPI, templates: Jinja2Templates) -> None:
    """Registra manejadores de error centralizados en la aplicación FastAPI."""

    def _wants_json(request: Request) -> bool:
        accept = request.headers.get("accept", "")
        return "application/json" in accept

    async def _render_error(request: Request, status_code: int, title: str, message: str) -> Any:
        if _wants_json(request):
            response: Response = JSONResponse(
                status_code=status_code,
                content={"error": title, "detail": message},
            )
        else:
            template_name = (
                "error_404.html"
                if status_code == 404
                else (
                    "error_403.html"
                    if status_code == 403
                    else ("error_503.html" if status_code == 503 else "error_500.html")
                )
            )
            display_message = message
            if status_code == 403 and "permiso requerido" in message.casefold():
                display_message = (
                    "Tu cuenta no tiene acceso a esta función. "
                    "Si necesitas utilizarla, solicita al propietario que revise tus permisos."
                )
            response = templates.TemplateResponse(
                request=request,
                name=template_name,
                context={
                    "status_code": status_code,
                    "title": title,
                    "message": display_message,
                },
                status_code=status_code,
            )
        apply_security_headers(response, request, request.app.state.config)
        return response

    @app.exception_handler(NotFoundError)
    async def not_found_handler(request: Request, exc: NotFoundError) -> Any:
        return await _render_error(request, 404, "No encontrado", exc.message)

    @app.exception_handler(ValidationError)
    async def validation_handler(request: Request, exc: ValidationError) -> Any:
        return await _render_error(request, 400, "Dato inválido", exc.message)

    @app.exception_handler(AuthenticationError)
    async def auth_handler(request: Request, exc: AuthenticationError) -> Any:
        return await _render_error(request, 401, "No autenticado", exc.message)

    @app.exception_handler(AuthorizationError)
    async def forbidden_handler(request: Request, exc: AuthorizationError) -> Any:
        return await _render_error(request, 403, "Acceso no autorizado", exc.message)

    @app.exception_handler(ConflictError)
    async def conflict_handler(request: Request, exc: ConflictError) -> Any:
        return await _render_error(request, 409, "Conflicto", exc.message)

    @app.exception_handler(DomainError)
    async def generic_domain_handler(request: Request, exc: DomainError) -> Any:
        return await _render_error(request, 400, "Error de operación", exc.message)

    @app.exception_handler(404)
    async def http_404_handler(request: Request, exc: Any) -> Any:
        detail = getattr(exc, "detail", "La página o recurso solicitado no existe.")
        return await _render_error(request, 404, "Página no encontrada", str(detail))

    @app.exception_handler(403)
    async def http_403_handler(request: Request, exc: Any) -> Any:
        detail = getattr(exc, "detail", "No tienes permisos para ver esta sección.")
        return await _render_error(request, 403, "Acceso denegado", str(detail))

    @app.exception_handler(500)
    async def http_500_handler(request: Request, exc: Any) -> Any:
        logger.error(
            "Error HTTP 500 (request_id=%s, tipo=%s)",
            getattr(request.state, "request_id", "unknown"),
            type(exc).__name__,
        )
        return await _render_error(
            request, 500, "Error interno", "Ocurrió un error inesperado en el servidor."
        )

    @app.exception_handler(sqlite3.OperationalError)
    async def sqlite_operational_error_handler(
        request: Request, exc: sqlite3.OperationalError
    ) -> Any:
        error_code = exc.sqlite_errorcode
        primary_error_code = error_code & 0xFF if error_code is not None else None
        if primary_error_code in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED):
            logger.warning(
                "SQLite ocupado en %s (request_id=%s)",
                request.url.path,
                getattr(request.state, "request_id", "unknown"),
            )
            response = await _render_error(
                request,
                503,
                "Base de datos ocupada",
                "Otra operación está usando la base de datos. Intente de nuevo.",
            )
            response.headers["Retry-After"] = "1"
            return response

        logger.error(
            "Error SQLite no recuperable (request_id=%s, tipo=%s)",
            getattr(request.state, "request_id", "unknown"),
            type(exc).__name__,
        )
        return await _render_error(
            request, 500, "Error interno", "Ocurrió un error inesperado en el servidor."
        )

    @app.exception_handler(Exception)
    async def unhandled_exception_handler(request: Request, exc: Exception) -> Any:
        logger.error(
            "Excepción no capturada (request_id=%s, tipo=%s)",
            getattr(request.state, "request_id", "unknown"),
            type(exc).__name__,
        )
        return await _render_error(
            request,
            500,
            "Error interno",
            "Ocurrió un error inesperado. Por favor consulte al administrador.",
        )
