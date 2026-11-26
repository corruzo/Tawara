"""Session-bound CSRF protection for browser requests."""

import hashlib
import hmac
import ipaddress
from urllib.parse import urlsplit

from fastapi import Request
from starlette.datastructures import FormData

from tawar.config import Config

CSRF_HEADER = "X-CSRF-Token"
CSRF_FIELD = "csrf_token"
_CSRF_PURPOSE = b"tawar-csrf-v1"
_SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})


class CsrfValidationError(Exception):
    """Raised when an unsafe browser request has no valid CSRF proof."""


def create_csrf_token(session_token: str | None, pre_auth_seed: str | None) -> str:
    """Derive a non-forgeable token from the authenticated or pre-auth identity."""
    key = session_token or pre_auth_seed
    if key is None:
        raise ValueError("A session token or pre-authentication CSRF seed is required.")
    return hmac.new(key.encode("utf-8"), _CSRF_PURPOSE, hashlib.sha256).hexdigest()


def _request_form_token(form: FormData) -> str | None:
    token = form.get(CSRF_FIELD)
    return token if isinstance(token, str) else None


def origin_is_trusted(request: Request, config: Config) -> bool:
    request_host = request.headers.get("host", "")
    try:
        parsed_host = urlsplit(f"//{request_host}")
        hostname = parsed_host.hostname
        host_username = parsed_host.username
        host_password = parsed_host.password
        port = parsed_host.port
    except ValueError:
        return False
    if (
        hostname is None
        or host_username is not None
        or host_password is not None
        or (port is not None and not 1 <= port <= 65535)
        or not _is_trusted_host(hostname, config)
    ):
        return False

    origin = request.headers.get("origin")
    referer = request.headers.get("referer")
    source = referer if origin == "null" else origin if origin is not None else referer
    if source is None:
        return origin in {None, "null"}

    try:
        parsed = urlsplit(source)
        parsed_port = parsed.port
        source_username = parsed.username
        source_password = parsed.password
    except ValueError:
        return False
    return (
        parsed.scheme == config.browser_scheme
        and bool(parsed.netloc)
        and parsed.netloc.casefold() == request_host.casefold()
        and source_username is None
        and source_password is None
        and (parsed_port is None or 1 <= parsed_port <= 65535)
    )


def _is_trusted_host(hostname: str, config: Config) -> bool:
    normalized = hostname.rstrip(".").casefold()
    if normalized == "localhost" or normalized in {
        host.rstrip(".").casefold() for host in config.trusted_hosts
    }:
        return True

    try:
        address = ipaddress.ip_address(normalized)
    except ValueError:
        return False
    return address.is_private or address.is_loopback or address.is_link_local


async def require_csrf(request: Request) -> None:
    """Require a session-bound token for every state-changing HTTP method."""
    if request.method.upper() in _SAFE_METHODS:
        return

    config: Config = request.app.state.config
    expected = getattr(request.state, "csrf_token", "")
    if not expected or not origin_is_trusted(request, config):
        raise CsrfValidationError

    header_token = request.headers.get(CSRF_HEADER)
    form_token: str | None = None
    if request.headers.get("content-type", "").split(";", maxsplit=1)[0].strip().lower() in {
        "application/x-www-form-urlencoded",
        "multipart/form-data",
    }:
        form_token = _request_form_token(await request.form())

    if header_token and form_token and not hmac.compare_digest(header_token, form_token):
        raise CsrfValidationError

    submitted = header_token or form_token
    if submitted is None or not hmac.compare_digest(expected, submitted):
        raise CsrfValidationError
