"""Fábrica de la aplicación FastAPI para TAWAR."""

import logging
import uuid
from collections.abc import AsyncGenerator, Callable
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Request, Response
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from tawar.application.ports import ClockPort
from tawar.config import Config
from tawar.domain.errors import AuthenticationError
from tawar.infrastructure.clock import SystemClock
from tawar.infrastructure.db.connection import connection_scope
from tawar.infrastructure.db.migrator import Migrator
from tawar.infrastructure.repositories.user import SqliteUserRepository
from tawar.interfaces.web.cookies import (
    DEVICE_COOKIE,
    clear_session_cookie,
    set_device_cookie,
)
from tawar.interfaces.web.errors import register_error_handlers
from tawar.interfaces.web.routes.account import router as account_router
from tawar.interfaces.web.routes.admin_audit import router as admin_audit_router
from tawar.interfaces.web.routes.admin_users import router as admin_users_router
from tawar.interfaces.web.routes.auth import router as auth_router
from tawar.interfaces.web.routes.health import router as health_router
from tawar.interfaces.web.routes.setup import router as setup_router

logger = logging.getLogger(__name__)


def create_app(
    config: Config,
    clock: ClockPort | None = None,
) -> FastAPI:
    """Crea y configura la instancia de FastAPI."""

    app_clock = clock if clock is not None else SystemClock()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
        # Ejecutar migraciones al arranque
        try:
            with connection_scope(config.db_path) as migration_conn:
                applied = Migrator(migration_conn).run_migrations()
        except Exception:
            logger.exception("Error al aplicar migraciones de base de datos.")
            raise
        if applied:
            logger.info("Migraciones aplicadas con éxito: %s", ", ".join(applied))
        yield

    app = FastAPI(
        title="TAWAR",
        description="Sistema offline para licorerías y expendios de licor",
        version="0.1.0",
        lifespan=lifespan,
    )

    # Estado global inmutable inyectado
    app.state.config = config
    app.state.clock = app_clock

    # Middleware de Request ID y Cookie de Dispositivo
    @app.middleware("http")
    async def request_id_and_device_middleware(
        request: Request,
        call_next: Callable[[Request], AsyncGenerator[Response, None] | Any],
    ) -> Response:
        req_id = request.headers.get("X-Request-ID", str(uuid.uuid4()))
        request.state.request_id = req_id

        # Cookie de dispositivo persistente (tawar_device)
        device_id = request.cookies.get(DEVICE_COOKIE)
        new_device_cookie = False
        if not device_id:
            device_id = str(uuid.uuid4())
            new_device_cookie = True
        request.state.device_id = device_id

        # Cada request tiene una conexión exclusiva, cerrada al terminar la respuesta.
        path = request.url.path
        if path.startswith("/static"):
            response: Response = await call_next(request)  # type: ignore[misc]
        else:
            with connection_scope(config.db_path) as conn:
                request.state.db_connection = conn
                if path != "/health" and path != "/setup":
                    user_repo = SqliteUserRepository(conn)
                    if user_repo.count_active_owners() == 0:
                        response = RedirectResponse(url="/setup", status_code=303)
                    else:
                        response = await call_next(request)  # type: ignore[misc]
                else:
                    response = await call_next(request)  # type: ignore[misc]

        response.headers["X-Request-ID"] = req_id
        if new_device_cookie:
            set_device_cookie(response, device_id, config)
        return response

    # Plantillas y archivos estáticos
    web_dir = Path(__file__).parent
    templates_dir = web_dir / "templates"
    static_dir = web_dir / "static"

    templates = Jinja2Templates(directory=str(templates_dir))
    app.state.templates = templates

    if static_dir.exists():
        app.mount("/static", StaticFiles(directory=str(static_dir)), name="static")

    # Registro de errores
    register_error_handlers(app, templates)

    # Manejo global de bloqueo por inactividad hacia /locked
    @app.exception_handler(307)
    async def redirect_to_locked(request: Request, exc: Any) -> Response:
        if "HX-Request" in request.headers:
            return Response(status_code=200, headers={"HX-Redirect": "/locked"})
        return RedirectResponse(url="/locked", status_code=303)

    @app.exception_handler(AuthenticationError)
    async def redirect_to_login(request: Request, exc: AuthenticationError) -> Response:
        if "HX-Request" in request.headers:
            response = Response(status_code=200, headers={"HX-Redirect": "/login"})
        else:
            response = RedirectResponse(url="/login", status_code=303)
        clear_session_cookie(response, config)
        return response

    # Registro de routers
    app.include_router(health_router)
    app.include_router(setup_router)
    app.include_router(auth_router)
    app.include_router(admin_users_router)
    app.include_router(admin_audit_router)
    app.include_router(account_router)

    return app
