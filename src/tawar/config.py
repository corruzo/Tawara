"""Configuración del sistema TAWAR.

Cargada desde config.toml opcional o variables de entorno TAWAR_*.
Inmutable y validada al instanciar.
"""

import os
import tomllib
from dataclasses import dataclass
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


@dataclass(frozen=True)
class Config:
    """Configuración inmutable de la aplicación TAWAR."""

    db_path: Path
    host: str
    port: int
    timezone: str
    idle_timeout_staff_seconds: int
    idle_timeout_owner_seconds: int
    log_dir: Path
    secure_cookies: bool = False

    def __post_init__(self) -> None:
        """Valida que los valores de configuración sean correctos."""
        if not self.host.strip():
            raise ValueError("El host no puede estar vacío.")

        if not (1 <= self.port <= 65535):
            raise ValueError(f"Puerto inválido ({self.port}). Debe estar entre 1 y 65535.")

        try:
            ZoneInfo(self.timezone)
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise ValueError(
                f"Zona horaria inválida: '{self.timezone}'. "
                "Debe ser una zona IANA válida (ej. America/Caracas)."
            ) from exc

        if self.idle_timeout_staff_seconds <= 0:
            raise ValueError("El tiempo de inactividad de personal debe ser mayor a 0 segundos.")

        if self.idle_timeout_owner_seconds <= 0:
            raise ValueError("El tiempo de inactividad de dueño/admin debe ser mayor a 0 segundos.")

        if self.idle_timeout_staff_seconds > self.idle_timeout_owner_seconds:
            raise ValueError(
                "El tiempo de inactividad de personal no puede ser mayor al del dueño."
            )

        if not isinstance(self.secure_cookies, bool):
            raise ValueError("secure_cookies debe ser booleano (true/false).")


def load_config(config_path: Path | None = None) -> Config:
    """Carga y valida la configuración desde archivo TOML y variables de entorno."""
    file_data: dict[str, object] = {}

    target_path = config_path if config_path is not None else Path("config.toml")
    if target_path.exists() and target_path.is_file():
        try:
            with target_path.open("rb") as f:
                file_data = tomllib.load(f)
        except Exception as exc:
            raise ValueError(
                f"Error al leer el archivo de configuración '{target_path}': {exc}"
            ) from exc

    def _get(key: str, default: object) -> object:
        env_key = f"TAWAR_{key.upper()}"
        if env_key in os.environ:
            return os.environ[env_key]
        return file_data.get(key, default)

    raw_db_path = _get("db_path", "data/tawar.db")
    raw_host = _get("host", "0.0.0.0")
    raw_port = _get("port", 8000)
    raw_timezone = _get("timezone", "America/Caracas")
    raw_idle_staff = _get("idle_timeout_staff_seconds", 180)
    raw_idle_owner = _get("idle_timeout_owner_seconds", 600)
    raw_log_dir = _get("log_dir", "data/logs")
    raw_secure_cookies = _get("secure_cookies", False)

    try:
        port = int(str(raw_port))
    except ValueError as exc:
        raise ValueError(f"El puerto configurado '{raw_port}' debe ser un número entero.") from exc

    try:
        idle_staff = int(str(raw_idle_staff))
    except ValueError as exc:
        raise ValueError(
            f"El tiempo idle_timeout_staff_seconds '{raw_idle_staff}' debe ser entero."
        ) from exc

    try:
        idle_owner = int(str(raw_idle_owner))
    except ValueError as exc:
        raise ValueError(
            f"El tiempo idle_timeout_owner_seconds '{raw_idle_owner}' debe ser entero."
        ) from exc

    if isinstance(raw_secure_cookies, bool):
        secure_cookies = raw_secure_cookies
    elif isinstance(raw_secure_cookies, str) and raw_secure_cookies.strip().lower() in (
        "true",
        "false",
    ):
        secure_cookies = raw_secure_cookies.strip().lower() == "true"
    else:
        raise ValueError("La opción secure_cookies debe ser true o false.")

    return Config(
        db_path=Path(str(raw_db_path)),
        host=str(raw_host),
        port=port,
        timezone=str(raw_timezone),
        idle_timeout_staff_seconds=idle_staff,
        idle_timeout_owner_seconds=idle_owner,
        log_dir=Path(str(raw_log_dir)),
        secure_cookies=secure_cookies,
    )
