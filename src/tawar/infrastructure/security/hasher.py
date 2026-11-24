"""Hashing y verificación de secretos mediante hashlib.scrypt.

Formato del hash guardado:
scrypt$n$r$p$salt_hex$hash_hex
Permite verificar y actualizar parámetros de derivación en el futuro.
"""

import hashlib
import hmac
import os

DEFAULT_N = 2**14  # 16384
DEFAULT_R = 8
DEFAULT_P = 1
DEFAULT_MAXMEM = 32 * 1024 * 1024  # 32 MB
KEY_LEN = 32


def hash_secret(secret: str, salt: bytes | None = None) -> str:
    """Genera un hash scrypt seguro con sal criptográfica única."""
    if salt is None:
        salt = os.urandom(16)

    secret_bytes = secret.encode("utf-8")
    derived = hashlib.scrypt(
        secret_bytes,
        salt=salt,
        n=DEFAULT_N,
        r=DEFAULT_R,
        p=DEFAULT_P,
        maxmem=DEFAULT_MAXMEM,
        dklen=KEY_LEN,
    )

    salt_hex = salt.hex()
    hash_hex = derived.hex()
    return f"scrypt${DEFAULT_N}${DEFAULT_R}${DEFAULT_P}${salt_hex}${hash_hex}"


def verify_secret(secret: str, stored_hash: str) -> bool:
    """Verifica si el secreto coincide con el hash almacenado en tiempo constante."""
    try:
        parts = stored_hash.split("$")
        if len(parts) != 6 or parts[0] != "scrypt":
            return False

        n = int(parts[1])
        r = int(parts[2])
        p = int(parts[3])
        salt = bytes.fromhex(parts[4])
        expected_hash = bytes.fromhex(parts[5])

        derived = hashlib.scrypt(
            secret.encode("utf-8"),
            salt=salt,
            n=n,
            r=r,
            p=p,
            maxmem=DEFAULT_MAXMEM,
            dklen=len(expected_hash),
        )

        return hmac.compare_digest(derived, expected_hash)
    except Exception:
        return False
