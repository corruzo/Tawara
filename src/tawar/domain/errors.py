"""Excepciones base y de dominio de TAWAR."""


class DomainError(Exception):
    """Excepción base para errores de dominio y reglas de negocio."""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class NotFoundError(DomainError):
    """Recurso o entidad no encontrada."""


class ValidationError(DomainError):
    """Error de validación de datos o invariantes."""


class AuthenticationError(DomainError):
    """Fallo de autenticación o credenciales inválidas."""


class AuthorizationError(DomainError):
    """Permisos insuficientes para realizar la acción."""


class ConflictError(DomainError):
    """Conflicto con el estado actual o clave de idempotencia duplicada."""
