"""Pruebas unitarias de configuración."""

from pathlib import Path

import pytest

from tawar.config import Config, TransportMode, load_config


def test_valid_config(tmp_path: Path) -> None:
    config = Config(
        db_path=tmp_path / "app.db",
        host="0.0.0.0",
        port=8080,
        timezone="America/Caracas",
        idle_timeout_staff_seconds=120,
        idle_timeout_owner_seconds=300,
        log_dir=tmp_path / "logs",
    )
    assert config.port == 8080
    assert config.timezone == "America/Caracas"


def test_invalid_port_fails(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="Puerto inválido"):
        Config(
            db_path=tmp_path / "app.db",
            host="0.0.0.0",
            port=99999,
            timezone="America/Caracas",
            idle_timeout_staff_seconds=120,
            idle_timeout_owner_seconds=300,
            log_dir=tmp_path / "logs",
        )


def test_caracas_timezone_is_valid(tmp_path: Path) -> None:
    """Venezuela timezone must work on supported platforms (tzdata supplies Windows)."""
    config = Config(
        db_path=tmp_path / "app.db",
        host="127.0.0.1",
        port=8000,
        timezone="America/Caracas",
        idle_timeout_staff_seconds=120,
        idle_timeout_owner_seconds=300,
        log_dir=tmp_path / "logs",
    )
    assert config.timezone == "America/Caracas"


def test_invalid_timezone_fails(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="Zona horaria inválida"):
        Config(
            db_path=tmp_path / "app.db",
            host="0.0.0.0",
            port=8000,
            timezone="Marte/Olympus",
            idle_timeout_staff_seconds=120,
            idle_timeout_owner_seconds=300,
            log_dir=tmp_path / "logs",
        )


def test_idle_timeout_validation(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="no puede ser mayor al del dueño"):
        Config(
            db_path=tmp_path / "app.db",
            host="0.0.0.0",
            port=8000,
            timezone="America/Caracas",
            idle_timeout_staff_seconds=500,
            idle_timeout_owner_seconds=100,
            log_dir=tmp_path / "logs",
        )


def test_load_config_from_toml(tmp_path: Path) -> None:
    toml_file = tmp_path / "custom_config.toml"
    toml_file.write_text(
        """
        host = "127.0.0.1"
        port = 9000
        timezone = "America/Caracas"
        idle_timeout_staff_seconds = 60
        idle_timeout_owner_seconds = 180
        trusted_hosts = ["tawara.local", "tawara.example.com"]
        backup_dir = "store/backups"
        """,
        encoding="utf-8",
    )
    config = load_config(toml_file)
    assert config.host == "127.0.0.1"
    assert config.port == 9000
    assert config.idle_timeout_staff_seconds == 60
    assert config.trusted_hosts == ("tawara.local", "tawara.example.com")
    assert config.backup_storage_dir == Path("store/backups")


def test_backup_directory_defaults_next_to_database(tmp_path: Path) -> None:
    config = Config(
        db_path=tmp_path / "data" / "tawar.db",
        host="127.0.0.1",
        port=8000,
        timezone="America/Caracas",
        idle_timeout_staff_seconds=120,
        idle_timeout_owner_seconds=300,
        log_dir=tmp_path / "logs",
    )

    assert config.backup_storage_dir == tmp_path / "data" / "backups"


def test_empty_backup_directory_is_rejected(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("TAWAR_BACKUP_DIR", "")

    with pytest.raises(ValueError, match="backup_dir debe ser"):
        load_config(tmp_path / "missing.toml")


def test_load_config_env_override(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TAWAR_PORT", "9191")
    monkeypatch.setenv("TAWAR_TRUSTED_HOSTS", "tawara.local, lan.tawara")
    config = load_config(tmp_path / "inexistente.toml")
    assert config.port == 9191
    assert config.trusted_hosts == ("tawara.local", "lan.tawara")


def test_wildcard_trusted_host_is_rejected(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="nombres de host exactos"):
        Config(
            db_path=tmp_path / "app.db",
            host="0.0.0.0",
            port=8000,
            timezone="America/Caracas",
            idle_timeout_staff_seconds=120,
            idle_timeout_owner_seconds=300,
            log_dir=tmp_path / "logs",
            trusted_hosts=("*",),
        )


def test_secure_cookies_can_be_enabled_from_environment(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("TAWAR_SECURE_COOKIES", "true")
    config = load_config(tmp_path / "inexistente.toml")
    assert config.secure_cookies is True
    assert config.transport_mode is TransportMode.HTTPS_PROXY


def test_transport_mode_can_be_configured_explicitly(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("TAWAR_TRANSPORT_MODE", "https_proxy")
    config = load_config(tmp_path / "inexistente.toml")
    assert config.transport_mode is TransportMode.HTTPS_PROXY
    assert config.secure_cookies is True
    assert config.browser_scheme == "https"


def test_invalid_transport_mode_is_rejected(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("TAWAR_TRANSPORT_MODE", "sometimes")
    with pytest.raises(ValueError, match="transport_mode debe ser"):
        load_config(tmp_path / "inexistente.toml")


def test_inconsistent_legacy_cookie_setting_is_rejected(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("TAWAR_TRANSPORT_MODE", "lan_http")
    monkeypatch.setenv("TAWAR_SECURE_COOKIES", "true")
    with pytest.raises(ValueError, match="contradice"):
        load_config(tmp_path / "inexistente.toml")


def test_transport_mode_must_be_enum(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="transport_mode debe ser"):
        Config(
            db_path=tmp_path / "app.db",
            host="127.0.0.1",
            port=8000,
            timezone="America/Caracas",
            idle_timeout_staff_seconds=120,
            idle_timeout_owner_seconds=300,
            log_dir=tmp_path / "logs",
            transport_mode="https_proxy",  # type: ignore[arg-type]
        )
