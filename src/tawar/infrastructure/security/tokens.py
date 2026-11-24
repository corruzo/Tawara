"""Generación de tokens y hashes para sesiones seguras."""

import hashlib
import secrets


def generate_session_token() -> str:
    """Genera un token de sesión aleatorio criptográficamente seguro (256 bits)."""
    return secrets.token_hex(32)


def hash_token(token: str) -> str:
    """Calcula el hash SHA-256 del token para almacenar en base de datos."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()
