"""Central HTTP security-header policy."""

from fastapi import Request, Response

from tawar.config import Config, TransportMode

CONTENT_SECURITY_POLICY = (
    "default-src 'self'; "
    "base-uri 'self'; "
    "object-src 'none'; "
    "script-src 'self'; "
    "style-src 'self'; "
    "img-src 'self' data:; "
    "font-src 'self'; "
    "connect-src 'self'; "
    "form-action 'self'; "
    "frame-ancestors 'none'"
)


def apply_security_headers(
    response: Response,
    request: Request,
    config: Config,
) -> None:
    """Apply browser protections consistently to dynamic and static responses."""
    response.headers["Content-Security-Policy"] = CONTENT_SECURITY_POLICY
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Permissions-Policy"] = (
        "camera=(), microphone=(), geolocation=(), payment=(), usb=()"
    )

    if config.transport_mode is TransportMode.HTTPS_PROXY:
        response.headers["Strict-Transport-Security"] = "max-age=31536000"
    elif "Strict-Transport-Security" in response.headers:
        del response.headers["Strict-Transport-Security"]

    if not request.url.path.startswith("/static"):
        response.headers["Cache-Control"] = "no-store"
