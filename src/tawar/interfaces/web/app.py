"""Fábrica de la aplicación FastAPI para TAWAR."""

import sqlite3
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
from tawar.infrastructure.db.connection import create_connection
from tawar.infrastructure.db.migrator import Migrator
from tawar.infrastructure.repositories.user import SqliteUserRepository
from tawar.interfaces.web.errors import register_error_handlers
from tawar.interfaces.web.routes.account import router as account_router
from tawar.interfaces.web.routes.admin_audit import router as admin_audit_router
from tawar.interfaces.web.routes.admin_users import router as admin_users_router
from tawar.interfaces.web.routes.auth import router as auth_router
from tawar.interfaces.web.routes.health import router as health_router
from tawar.interfaces.web.routes.setup import router as setup_router


def create_app(
    config: Config,
    db_connection: sqlite3.Connection | None = None,
    clock: ClockPort | None = None,
) -> FastAPI:
    """Crea y configura la instancia de FastAPI."""

    conn = db_connection if db_connection is not None else create_connection(config.db_path)
    app_clock = clock if clock is not None else SystemClock()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
        # Ejecutar migraciones al arranque
        migrator = Migrator(conn)
        migrator.run_migrations()
        yield
        # Cerrar conexión al apagar si fue creada internamente
        if db_connection is None:
            conn.close()

    app = FastAPI(
        title="TAWAR",
        description="Sistema offline para licorerías y expendios de licor",
        version="0.1.0",
        lifespan=lifespan,
    )

    # Estado global inmutable inyectado
    app.state.config = config
    app.state.db_connection = conn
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
        device_id = request.cookies.get("tawar_device")
        new_device_cookie = False
        if not device_id:
            device_id = str(uuid.uuid4())
            new_device_cookie = True
        request.state.device_id = device_id

        # Redirección obligatoria a /setup si no existe un owner
        path = request.url.path
        if not path.startswith("/static") and path != "/health" and path != "/setup":
            user_repo = SqliteUserRepository(conn)
            if user_repo.count_active_owners() == 0:
                return RedirectResponse(url="/setup", status_code=303)

        response: Response = await call_next(request)  # type: ignore[misc]
        response.headers["X-Request-ID"] = req_id
        if new_device_cookie:
            response.set_cookie(
                key="tawar_device",
                value=device_id,
                httponly=True,
                samesite="lax",
                path="/",
                max_age=365 * 24 * 3600,
            )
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
            return Response(status_code=200, headers={"HX-Redirect": "/login"})
        return RedirectResponse(url="/login", status_code=303)

    # Registro de routers
    app.include_router(health_router)
    app.include_router(setup_router)
    app.include_router(auth_router)
    app.include_router(admin_users_router)
    app.include_router(admin_audit_router)
    app.include_router(account_router)

    return app
