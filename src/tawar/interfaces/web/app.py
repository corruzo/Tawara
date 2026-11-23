"""Fábrica de la aplicación FastAPI para TAWAR."""

import sqlite3
import uuid
from collections.abc import AsyncGenerator, Callable
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Request, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from tawar.application.ports import ClockPort
from tawar.config import Config
from tawar.infrastructure.clock import SystemClock
from tawar.infrastructure.db.connection import create_connection
from tawar.infrastructure.db.migrator import Migrator
from tawar.interfaces.web.errors import register_error_handlers
from tawar.interfaces.web.routes.health import router as health_router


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

    # Middleware de Request ID
    @app.middleware("http")
    async def request_id_middleware(
        request: Request,
        call_next: Callable[[Request], AsyncGenerator[Response, None] | Any],
    ) -> Response:
        req_id = request.headers.get("X-Request-ID", str(uuid.uuid4()))
        request.state.request_id = req_id
        response: Response = await call_next(request)  # type: ignore[misc]
        response.headers["X-Request-ID"] = req_id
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

    # Registro de routers
    app.include_router(health_router)

    return app
