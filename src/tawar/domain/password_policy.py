"""Validación pura de políticas de secretos según el rol.

- cashier: PIN numérico de 4 a 6 dígitos.
- supervisor: PIN numérico de 6 dígitos.
- owner: Contraseña de al menos 10 caracteres.
Rechaza secuencias triviales (dígitos iguales, secuencias ascendentes o descendentes).
"""

from tawar.domain.auth import Role
from tawar.domain.errors import ValidationError


def is_trivial_pin(pin: str) -> bool:
    """Detecta si un PIN es trivial (todos iguales o secuencias continuas)."""
    if len(pin) < 2:
        return False

    # Todos iguales (e.g. 1111, 000000)
    if len(set(pin)) == 1:
        return True

    digits = [int(c) for c in pin]

    # Secuencia ascendente continua (e.g. 1234, 234567)
    is_ascending = all(digits[i + 1] - digits[i] == 1 for i in range(len(digits) - 1))
    if is_ascending:
        return True

    # Secuencia descendente continua (e.g. 4321, 654321)
    is_descending = all(digits[i + 1] - digits[i] == -1 for i in range(len(digits) - 1))
    if is_descending:
        return True

    return False


def validate_secret_for_role(secret: str, role: Role) -> None:
    """Valida que el secreto cumpla las reglas específicas según el rol."""
    if not secret:
        raise ValidationError("El secreto no puede estar vacío.")

    if role == Role.CASHIER:
        if not secret.isdigit():
            raise ValidationError("El PIN de cajero debe contener únicamente dígitos numéricos.")
        if not (4 <= len(secret) <= 6):
            raise ValidationError("El PIN de cajero debe tener entre 4 y 6 dígitos.")
        if is_trivial_pin(secret):
            raise ValidationError("PIN demasiado simple. Evite números repetidos o consecutivos.")

    elif role == Role.SUPERVISOR:
        if not secret.isdigit():
            raise ValidationError(
                "El PIN de supervisor debe contener únicamente dígitos numéricos."
            )
        if len(secret) != 6:
            raise ValidationError("El PIN de supervisor debe tener exactamente 6 dígitos.")
        if is_trivial_pin(secret):
            raise ValidationError("PIN demasiado simple. Evite números repetidos o consecutivos.")

    elif role == Role.OWNER:
        if len(secret) < 10:
            raise ValidationError(
                "La contraseña del dueño debe tener al menos 10 caracteres de longitud."
            )
