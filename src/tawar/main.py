"""Punto de entrada principal para ejecutar la aplicación TAWAR."""

import logging
import sys

import uvicorn

from tawar.config import load_config
from tawar.infrastructure.logging import setup_logging
from tawar.interfaces.web.app import create_app

logger = logging.getLogger("tawar")


def main() -> None:
    """Carga configuración, inicializa migraciones y arranca el servidor web."""
    try:
        config = load_config()
    except ValueError as exc:
        print(f"Error de configuración al arrancar TAWAR: {exc}", file=sys.stderr)
        sys.exit(1)

    setup_logging(config.log_dir)
    logger.info("Iniciando TAWAR en http://%s:%d...", config.host, config.port)

    app = create_app(config=config)

    uvicorn.run(
        app,
        host=config.host,
        port=config.port,
        log_level="info",
        access_log=False,  # Nuestro propio logging registra las peticiones
    )


if __name__ == "__main__":
    main()
