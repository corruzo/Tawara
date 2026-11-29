"""Local network connection helpers for opening TAWAR on another device."""

import io
import logging
import socket
from ipaddress import IPv4Address, IPv4Network, ip_address

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse, Response
from qrcode import QRCode
from qrcode.constants import ERROR_CORRECT_M
from qrcode.image.svg import SvgPathImage

from tawar.config import Config, TransportMode

router = APIRouter()
logger = logging.getLogger(__name__)

_PRIVATE_NETWORKS = (
    IPv4Network("10.0.0.0/8"),
    IPv4Network("172.16.0.0/12"),
    IPv4Network("192.168.0.0/16"),
)
_NO_LAN_ADDRESS = "No se detectó una dirección IPv4 privada para esta red."
_LOOPBACK_ONLY = "El servidor solo escucha en localhost; el acceso desde la red no está habilitado."
_NO_IPV4_BINDING = "El servidor no está enlazado a una interfaz IPv4 local compatible."


def _is_private_ipv4(address: IPv4Address) -> bool:
    return any(address in network for network in _PRIVATE_NETWORKS)


def _resolve_ipv4(host: str) -> set[IPv4Address]:
    try:
        results = socket.getaddrinfo(
            host,
            None,
            family=socket.AF_INET,
            type=socket.SOCK_STREAM,
        )
    except OSError as exc:
        logger.exception("No se pudo resolver una dirección IPv4 para el acceso local.")
        raise HTTPException(
            status_code=503,
            detail="No fue posible detectar las direcciones de red de este equipo.",
        ) from exc
    return {IPv4Address(result[4][0]) for result in results}


def _available_addresses(config: Config) -> tuple[list[IPv4Address], str | None]:
    if config.transport_mode is TransportMode.HTTPS_PROXY:
        return [], (
            "El modo HTTPS con proxy no permite generar un enlace directo por IP local. "
            "Usa el acceso configurado en el proxy."
        )

    if config.host == "0.0.0.0":
        bound_addresses: set[IPv4Address] | None = None
    else:
        try:
            configured_address = ip_address(config.host)
        except ValueError:
            bound_addresses = _resolve_ipv4(config.host)
        else:
            if not isinstance(configured_address, IPv4Address):
                return [], _NO_IPV4_BINDING
            if configured_address.is_unspecified:
                bound_addresses = None
            else:
                bound_addresses = {configured_address}

    local_addresses = {
        address for address in _resolve_ipv4(socket.gethostname()) if _is_private_ipv4(address)
    }
    if not local_addresses:
        return [], _NO_LAN_ADDRESS

    if bound_addresses is not None:
        local_addresses.intersection_update(bound_addresses)
    if not local_addresses:
        return [], _LOOPBACK_ONLY

    return sorted(local_addresses), None


def _require_local_client(request: Request) -> None:
    if request.client is None:
        raise HTTPException(status_code=403, detail="Acceso disponible solo desde la red local.")
    try:
        client_address = ip_address(request.client.host)
    except ValueError:
        raise HTTPException(
            status_code=403,
            detail="Acceso disponible solo desde la red local.",
        ) from None
    if client_address.is_loopback:
        return
    if isinstance(client_address, IPv4Address) and _is_private_ipv4(client_address):
        return
    raise HTTPException(status_code=403, detail="Acceso disponible solo desde la red local.")


def _connection_data(config: Config) -> tuple[bool, str, list[dict[str, str]]]:
    addresses, message = _available_addresses(config)
    if message is not None:
        return False, message, []
    return (
        True,
        "Elige la dirección que comparte la misma red Wi-Fi que tu teléfono.",
        [
            {
                "ip": str(address),
                "url": f"http://{address}:{config.port}/login",
            }
            for address in addresses
        ],
    )


@router.get("/connect/addresses")
def connection_addresses(request: Request) -> JSONResponse:
    """Return local IPv4 choices without trusting request-supplied host headers."""
    _require_local_client(request)
    config: Config = request.app.state.config
    available, message, addresses = _connection_data(config)
    return JSONResponse(
        {"available": available, "message": message, "addresses": addresses},
        headers={"Cache-Control": "no-store"},
    )


@router.get("/connect/qr.svg")
def connection_qr(request: Request, address: str) -> Response:
    """Generate an offline SVG QR code for one detected private IPv4 address."""
    _require_local_client(request)
    config: Config = request.app.state.config
    try:
        selected_address = IPv4Address(address)
    except ValueError:
        raise HTTPException(status_code=400, detail="La dirección IPv4 no es válida.") from None

    available, _, addresses = _connection_data(config)
    allowed_addresses = {item["ip"] for item in addresses}
    if not available or str(selected_address) not in allowed_addresses:
        raise HTTPException(status_code=400, detail="La dirección no está disponible para TAWAR.")

    url = f"http://{selected_address}:{config.port}/login"
    code = QRCode(error_correction=ERROR_CORRECT_M, box_size=8, border=4)
    code.add_data(url)
    code.make(fit=True)
    image = code.make_image(image_factory=SvgPathImage)
    buffer = io.BytesIO()
    image.save(buffer)
    return Response(
        content=buffer.getvalue(),
        media_type="image/svg+xml",
        headers={"Cache-Control": "no-store"},
    )
