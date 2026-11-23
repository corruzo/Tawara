"""Configuración y utilidades de logging seguro para TAWAR.

Incluye filtro de enmascaramiento para no registrar secretos
(PIN, contraseñas, tokens, cookies).
"""

import logging
import re
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any

SENSITIVE_PATTERNS = [
    re.compile(
        r'("(?:pin|password|token|cookie|secret|authorization)"\s*:\s*)"[^"]*"',
        re.IGNORECASE,
    ),
    re.compile(
        r"((?:pin|password|token|cookie|secret|authorization)\s*=\s*)[^\s&,;]+",
        re.IGNORECASE,
    ),
]


class SensitiveDataFilter(logging.Filter):
    """Filtro de logging que reemplaza datos sensibles por [PROTEGIDO]."""

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.msg, str):
            record.msg = self.mask_sensitive(record.msg)
        if record.args:
            if isinstance(record.args, dict):
                clean_args: dict[str, Any] = {}
                for k, v in record.args.items():
                    sensitive_keys = ("pin", "password", "token", "cookie", "secret")
                    if any(s in k.lower() for s in sensitive_keys):
                        clean_args[k] = "[PROTEGIDO]"
                    elif isinstance(v, str):
                        clean_args[k] = self.mask_sensitive(v)
                    else:
                        clean_args[k] = v
                record.args = clean_args
            elif isinstance(record.args, tuple):
                record.args = tuple(
                    self.mask_sensitive(str(arg)) if isinstance(arg, str) else arg
                    for arg in record.args
                )
        return True

    @staticmethod
    def mask_sensitive(text: str) -> str:
        masked = text
        for pattern in SENSITIVE_PATTERNS:
            masked = pattern.sub(r'\1"[PROTEGIDO]"', masked)
        return masked


def setup_logging(log_dir: Path) -> None:
    """Configura logging seguro a archivo rotativo y a consola."""
    log_dir.mkdir(parents=True, exist_ok=True)
    log_file = log_dir / "tawar.log"

    root_logger = logging.getLogger()
    root_logger.setLevel(logging.INFO)

    # Limpiar handlers previos si existen
    root_logger.handlers.clear()

    formatter = logging.Formatter("%(asctime)s [%(levelname)s] [%(name)s] %(message)s")
    sensitive_filter = SensitiveDataFilter()

    # Handler archivo rotativo (10 MB, máx 5 backups)
    file_handler = RotatingFileHandler(
        log_file,
        maxBytes=10 * 1024 * 1024,
        backupCount=5,
        encoding="utf-8",
    )
    file_handler.setFormatter(formatter)
    file_handler.addFilter(sensitive_filter)
    root_logger.addHandler(file_handler)

    # Handler consola
    console_handler = logging.StreamHandler()
    console_handler.setFormatter(formatter)
    console_handler.addFilter(sensitive_filter)
    root_logger.addHandler(console_handler)
