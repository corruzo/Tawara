"""Política centralizada de cookies de sesión y dispositivo."""

from fastapi import Response

from tawar.application.services.auth import MAX_SESSION_ABSOLUTE_HOURS
from tawar.config import Config

SESSION_COOKIE = "tawar_session"
DEVICE_COOKIE = "tawar_device"
SESSION_COOKIE_MAX_AGE_SECONDS = MAX_SESSION_ABSOLUTE_HOURS * 60 * 60
DEVICE_COOKIE_MAX_AGE_SECONDS = 365 * 24 * 60 * 60


def set_session_cookie(response: Response, raw_token: str, config: Config) -> None:
    response.set_cookie(
        key=SESSION_COOKIE,
        value=raw_token,
        max_age=SESSION_COOKIE_MAX_AGE_SECONDS,
        httponly=True,
        samesite="strict",
        path="/",
        secure=config.secure_cookies,
    )
    response.headers["Cache-Control"] = "no-store"


def clear_session_cookie(response: Response, config: Config) -> None:
    response.delete_cookie(
        key=SESSION_COOKIE,
        path="/",
        secure=config.secure_cookies,
        httponly=True,
        samesite="strict",
    )
    response.headers["Cache-Control"] = "no-store"


def set_device_cookie(response: Response, device_id: str, config: Config) -> None:
    response.set_cookie(
        key=DEVICE_COOKIE,
        value=device_id,
        httponly=True,
        samesite="lax",
        path="/",
        max_age=DEVICE_COOKIE_MAX_AGE_SECONDS,
        secure=config.secure_cookies,
    )
