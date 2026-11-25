"""Pruebas unitarias de configuración."""

from pathlib import Path

import pytest

from tawar.config import Config, load_config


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
        """,
        encoding="utf-8",
    )
    config = load_config(toml_file)
    assert config.host == "127.0.0.1"
    assert config.port == 9000
    assert config.idle_timeout_staff_seconds == 60


def test_load_config_env_override(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TAWAR_PORT", "9191")
    config = load_config(tmp_path / "inexistente.toml")
    assert config.port == 9191


def test_secure_cookies_can_be_enabled_from_environment(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("TAWAR_SECURE_COOKIES", "true")
    config = load_config(tmp_path / "inexistente.toml")
    assert config.secure_cookies is True


def test_invalid_secure_cookies_value_is_rejected(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("TAWAR_SECURE_COOKIES", "sometimes")
    with pytest.raises(ValueError, match="secure_cookies debe ser true o false"):
        load_config(tmp_path / "inexistente.toml")


def test_secure_cookies_must_be_boolean(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="secure_cookies debe ser booleano"):
        Config(
            db_path=tmp_path / "app.db",
            host="127.0.0.1",
            port=8000,
            timezone="America/Caracas",
            idle_timeout_staff_seconds=120,
            idle_timeout_owner_seconds=300,
            log_dir=tmp_path / "logs",
            secure_cookies="true",  # type: ignore[arg-type]
        )
