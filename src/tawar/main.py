"""Punto de entrada principal para ejecutar la aplicación TAWAR."""

import logging
import sys

import uvicorn

from tawar.config import TransportMode, load_config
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
    if config.transport_mode is TransportMode.HTTPS_PROXY:
        logger.info(
            "TAWAR en modo HTTPS-proxy; backend escuchando en http://%s:%d",
            config.host,
            config.port,
        )
    else:
        logger.warning(
            "TAWAR usa HTTP LAN sin cifrar en %s:%d; restrinja el acceso con "
            "firewall/red confiable",
            config.host,
            config.port,
        )

    app = create_app(config=config)

    uvicorn.run(
        app,
        host=config.host,
        port=config.port,
        log_level="info",
        proxy_headers=False,
        access_log=False,  # Nuestro propio logging registra las peticiones
    )


if __name__ == "__main__":
    main()
