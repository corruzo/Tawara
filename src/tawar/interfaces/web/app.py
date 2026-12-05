"""Fábrica de la aplicación FastAPI para TAWAR."""

import logging
import secrets
import uuid
from collections.abc import AsyncGenerator, Callable
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import Depends, FastAPI, Request, Response
from fastapi.responses import PlainTextResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from tawar.application.ports import ClockPort
from tawar.config import Config
from tawar.domain.auth import Permission
from tawar.domain.errors import AuthenticationError
from tawar.infrastructure.clock import SystemClock
from tawar.infrastructure.db.backup import BackupError, SqliteBackupManager
from tawar.infrastructure.db.connection import connection_scope
from tawar.infrastructure.db.locks import DatabaseFileLock, instance_lock_path
from tawar.infrastructure.db.migrator import Migrator
from tawar.infrastructure.repositories.user import SqliteUserRepository
from tawar.interfaces.web.cookies import (
    CSRF_SEED_COOKIE,
    DEVICE_COOKIE,
    SESSION_COOKIE,
    clear_csrf_seed_cookie,
    clear_session_cookie,
    set_csrf_seed_cookie,
    set_device_cookie,
)
from tawar.interfaces.web.csrf import (
    CsrfValidationError,
    create_csrf_token,
    origin_is_trusted,
    require_csrf,
)
from tawar.interfaces.web.errors import register_error_handlers
from tawar.interfaces.web.routes.account import router as account_router
from tawar.interfaces.web.routes.admin_audit import router as admin_audit_router
from tawar.interfaces.web.routes.admin_users import router as admin_users_router
from tawar.interfaces.web.routes.auth import router as auth_router
from tawar.interfaces.web.routes.connection import router as connection_router
from tawar.interfaces.web.routes.health import router as health_router
from tawar.interfaces.web.routes.inventory import router as inventory_router
from tawar.interfaces.web.routes.realtime import router as realtime_router
from tawar.interfaces.web.routes.setup import router as setup_router
from tawar.interfaces.web.security_headers import apply_security_headers

logger = logging.getLogger(__name__)


def create_app(
    config: Config,
    clock: ClockPort | None = None,
) -> FastAPI:
    """Crea y configura la instancia de FastAPI."""

    app_clock = clock if clock is not None else SystemClock()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
        with DatabaseFileLock(
            instance_lock_path(config.db_path),
            "iniciar Tawara",
            allow_same_process_reentry=True,
        ):
            try:
                # Before a schema upgrade, preserve and validate the existing installation.
                # A fresh/empty database has no user data and does not need a snapshot.
                if config.db_path.is_file():
                    with connection_scope(config.db_path) as probe_conn:
                        current_version = Migrator(probe_conn).get_current_schema_version()
                    if current_version > 0 and current_version < 9:
                        backup_manager = SqliteBackupManager(
                            config.db_path, config.backup_storage_dir
                        )
                        manifest = backup_manager.create_backup()
                        backup_manager.validate_backup(manifest.backup_id)
                        logger.info(
                            "Backup preventivo validado antes de migrar: %s (esquema %d)",
                            manifest.backup_id,
                            manifest.schema_version,
                        )
                with connection_scope(config.db_path) as migration_conn:
                    applied = Migrator(migration_conn).run_migrations()
            except (BackupError, Exception):
                logger.exception(
                    "No se pudo respaldar o migrar la base de datos; el arranque se detiene."
                )
                raise
            if applied:
                logger.info("Migraciones aplicadas con éxito: %s", ", ".join(applied))
            yield

    app = FastAPI(
        title="TAWAR",
        description="Sistema offline para licorerías y expendios de licor",
        version="0.1.0",
        lifespan=lifespan,
        dependencies=[Depends(require_csrf)],
    )

    # Estado global inmutable inyectado
    app.state.config = config
    app.state.clock = app_clock

    # Middleware de request ID, CSRF, cabeceras y cookie de dispositivo
    @app.middleware("http")
    async def request_id_and_device_middleware(
        request: Request,
        call_next: Callable[[Request], AsyncGenerator[Response, None] | Any],
    ) -> Response:
        req_id = uuid.uuid4().hex
        request.state.request_id = req_id

        # Cookie de dispositivo persistente (tawar_device)
        device_id = request.cookies.get(DEVICE_COOKIE)
        new_device_cookie = False
        if not device_id:
            device_id = str(uuid.uuid4())
            new_device_cookie = True
        request.state.device_id = device_id
        path = request.url.path
        session_token = request.cookies.get(SESSION_COOKIE) or None
        csrf_seed = request.cookies.get(CSRF_SEED_COOKIE) or None
        csrf_seed_to_set: str | None = None
        if session_token is None and csrf_seed is None:
            csrf_seed = secrets.token_urlsafe(32)
            csrf_seed_to_set = csrf_seed
        request.state.csrf_token = create_csrf_token(session_token, csrf_seed)

        # Cada request tiene una conexión exclusiva, cerrada al terminar la respuesta.
        if path.startswith("/static"):
            response: Response = await call_next(request)  # type: ignore[misc]
        else:
            with connection_scope(config.db_path) as conn:
                request.state.db_connection = conn
                if path != "/health" and path != "/setup":
                    user_repo = SqliteUserRepository(conn)
                    if user_repo.count_active_owners() == 0:
                        if request.method.upper() in {"GET", "HEAD"} and not path.startswith(
                            "/connect/"
                        ):
                            response = RedirectResponse(url="/setup", status_code=303)
                        else:
                            response = await call_next(request)  # type: ignore[misc]
                    else:
                        response = await call_next(request)  # type: ignore[misc]
                else:
                    response = await call_next(request)  # type: ignore[misc]

        response.headers["X-Request-ID"] = req_id
        if new_device_cookie:
            set_device_cookie(response, device_id, config)
        if csrf_seed_to_set is not None:
            set_csrf_seed_cookie(response, csrf_seed_to_set, config)
        apply_security_headers(response, request, config)
        return response

    # Plantillas y archivos estáticos
    web_dir = Path(__file__).parent
    templates_dir = web_dir / "templates"
    static_dir = web_dir / "static"

    templates = Jinja2Templates(directory=str(templates_dir))
    templates.env.globals["Permission"] = Permission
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
        clear_csrf_seed_cookie(response, config)
        return response

    @app.exception_handler(CsrfValidationError)
    async def csrf_error_handler(request: Request, exc: CsrfValidationError) -> Response:
        if request.method.upper() == "POST" and request.url.path == "/login":
            if origin_is_trusted(request, config):
                response = templates.TemplateResponse(
                    request=request,
                    name="login_staff.html",
                    context={
                        "error": "La página de acceso expiró. Vuelve a ingresar tus credenciales."
                    },
                    status_code=403,
                )
                return response

        message = "Solicitud inválida o vencida. Recargue la página e intente de nuevo."
        if request.headers.get("HX-Request"):
            return PlainTextResponse(
                message,
                status_code=403,
                headers={"HX-CSRF-Error": "true"},
            )
        return templates.TemplateResponse(
            request=request,
            name="error_403.html",
            context={"title": "Solicitud no válida", "message": message},
            status_code=403,
        )

    # Registro de routers
    app.include_router(health_router)
    app.include_router(setup_router)
    app.include_router(auth_router)
    app.include_router(connection_router)
    app.include_router(admin_users_router)
    app.include_router(admin_audit_router)
    app.include_router(inventory_router)
    app.include_router(account_router)
    app.include_router(realtime_router)

    return app
