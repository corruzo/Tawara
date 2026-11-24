"""Implementación nula (Null Object) del registro de auditoría.

Permite a los servicios llamar a audit.record() desde la Etapa 1B
sin operaciones reales, para conectarse a la auditoría encadenada en la 1C.
"""

from tawar.application.ports import AuditLogPort


class NullAuditLog(AuditLogPort):
    """Implementación sin efecto del puerto AuditLogPort."""

    def record(
        self,
        event_type: str,
        user_id: int | None,
        details: dict[str, object] | None = None,
        device_id: str | None = None,
        ip: str | None = None,
    ) -> None:
        # No-op en etapa 1B
        pass
