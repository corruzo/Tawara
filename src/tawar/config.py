"""Configuración del sistema TAWAR.

Cargada desde config.toml opcional o variables de entorno TAWAR_*.
Inmutable y validada al instanciar.
"""

import os
import tomllib
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


class TransportMode(StrEnum):
    """Public transport contract for LAN HTTP or an HTTPS-terminating proxy."""

    LAN_HTTP = "lan_http"
    HTTPS_PROXY = "https_proxy"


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
    backup_dir: Path | None = None
    transport_mode: TransportMode = TransportMode.LAN_HTTP
    trusted_hosts: tuple[str, ...] = ()

    @property
    def backup_storage_dir(self) -> Path:
        """Directorio local de backups, separado del contenido público de la aplicación."""
        return self.backup_dir or self.db_path.parent / "backups"

    @property
    def secure_cookies(self) -> bool:
        """Return whether the configured browser-facing transport is HTTPS."""
        return self.transport_mode is TransportMode.HTTPS_PROXY

    @property
    def browser_scheme(self) -> str:
        """Return the scheme expected from browsers, independent of proxy headers."""
        return "https" if self.secure_cookies else "http"

    def __post_init__(self) -> None:
        """Valida que los valores de configuración sean correctos."""
        if not isinstance(self.transport_mode, TransportMode):
            raise ValueError("transport_mode debe ser 'lan_http' o 'https_proxy'.")
        if not isinstance(self.trusted_hosts, tuple) or any(
            not isinstance(host, str)
            or not host.strip()
            or host.strip() != host
            or "*" in host
            or any(character in host for character in "/:@?#[]")
            for host in self.trusted_hosts
        ):
            raise ValueError("trusted_hosts debe ser una lista de nombres de host exactos.")

        if not self.host.strip():
            raise ValueError("El host no puede estar vacío.")

        if not (1 <= self.port <= 65535):
            raise ValueError(f"Puerto inválido ({self.port}). Debe estar entre 1 y 65535.")

        try:
            ZoneInfo(self.timezone)
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise ValueError(
                f"Zona horaria inválida: '{self.timezone}'. "
                "Debe ser una zona IANA válida (ej. America/Caracas). "
                "En Windows, verifique que tzdata esté instalado (uv sync)."
            ) from exc

        if self.idle_timeout_staff_seconds <= 0:
            raise ValueError("El tiempo de inactividad de personal debe ser mayor a 0 segundos.")

        if self.idle_timeout_owner_seconds <= 0:
            raise ValueError("El tiempo de inactividad de dueño/admin debe ser mayor a 0 segundos.")

        if self.idle_timeout_staff_seconds > self.idle_timeout_owner_seconds:
            raise ValueError(
                "El tiempo de inactividad de personal no puede ser mayor al del dueño."
            )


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
    raw_backup_dir = _get("backup_dir", None)
    raw_transport_mode = _get("transport_mode", None)
    raw_legacy_secure_cookies = _get("secure_cookies", None)
    raw_trusted_hosts = _get("trusted_hosts", ())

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

    if raw_backup_dir is None:
        backup_dir = None
    elif isinstance(raw_backup_dir, str) and raw_backup_dir.strip():
        backup_dir = Path(raw_backup_dir)
    else:
        raise ValueError("backup_dir debe ser una ruta no vacía.")

    legacy_transport_mode: TransportMode | None = None
    if raw_legacy_secure_cookies is not None:
        if isinstance(raw_legacy_secure_cookies, bool):
            legacy_secure_cookies = raw_legacy_secure_cookies
        elif isinstance(
            raw_legacy_secure_cookies, str
        ) and raw_legacy_secure_cookies.strip().lower() in (
            "true",
            "false",
        ):
            legacy_secure_cookies = raw_legacy_secure_cookies.strip().lower() == "true"
        else:
            raise ValueError("La opción secure_cookies heredada debe ser true o false.")
        legacy_transport_mode = (
            TransportMode.HTTPS_PROXY if legacy_secure_cookies else TransportMode.LAN_HTTP
        )

    if raw_transport_mode is None:
        transport_mode = legacy_transport_mode or TransportMode.LAN_HTTP
    else:
        try:
            transport_mode = TransportMode(str(raw_transport_mode).strip().lower())
        except ValueError as exc:
            raise ValueError("transport_mode debe ser 'lan_http' o 'https_proxy'.") from exc
        if legacy_transport_mode is not None and legacy_transport_mode is not transport_mode:
            raise ValueError("transport_mode contradice la opción heredada secure_cookies.")

    if isinstance(raw_trusted_hosts, str):
        trusted_hosts = tuple(host.strip() for host in raw_trusted_hosts.split(",") if host.strip())
    elif isinstance(raw_trusted_hosts, (list, tuple)) and all(
        isinstance(host, str) for host in raw_trusted_hosts
    ):
        trusted_hosts = tuple(host.strip() for host in raw_trusted_hosts if host.strip())
    else:
        raise ValueError("trusted_hosts debe ser una lista de nombres de host.")

    return Config(
        db_path=Path(str(raw_db_path)),
        host=str(raw_host),
        port=port,
        timezone=str(raw_timezone),
        idle_timeout_staff_seconds=idle_staff,
        idle_timeout_owner_seconds=idle_owner,
        log_dir=Path(str(raw_log_dir)),
        backup_dir=backup_dir,
        transport_mode=transport_mode,
        trusted_hosts=trusted_hosts,
    )
