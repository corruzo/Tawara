"""Servicio de configuración inicial (primer uso).

Permite registrar el nombre del local y crear el primer usuario con rol 'owner'.
Se ejecuta en una transacción protegida contra carreras.
"""

from tawar.application.ports import (
    AppMetaRepositoryPort,
    AuditLogPort,
    ClockPort,
    UnitOfWorkPort,
    UserRepositoryPort,
)
from tawar.domain.auth import Role, User
from tawar.domain.errors import ConflictError, ValidationError
from tawar.domain.password_policy import validate_secret_for_role
from tawar.infrastructure.security.hasher import hash_secret


class SetupService:
    """Caso de uso de configuración inicial del sistema."""

    def __init__(
        self,
        uow: UnitOfWorkPort,
        user_repo: UserRepositoryPort,
        meta_repo: AppMetaRepositoryPort,
        clock: ClockPort,
        audit: AuditLogPort,
    ) -> None:
        self._uow = uow
        self._user_repo = user_repo
        self._meta_repo = meta_repo
        self._clock = clock
        self._audit = audit

    def is_setup_completed(self) -> bool:
        """Determina si ya existe al menos un dueño registrado."""
        return self._user_repo.count_active_owners() > 0

    def complete_setup(
        self,
        venue_name: str,
        owner_username: str,
        password: str,
        password_confirm: str,
        device_id: str,
        ip: str,
        owner_display_name: str = '',
    ) -> User:
        """Configura el local y crea el dueño inicial atómicamente."""
        venue = venue_name.strip()
        username = owner_username.strip()
        display_name = owner_display_name.strip() or username

        if not venue:
            raise ValidationError("El nombre del local no puede estar vacío.")
        if not username:
            raise ValidationError("El nombre de usuario no puede estar vacío.")
        if not display_name or len(display_name) > 120:
            raise ValidationError(\n                "Indique nombre y apellido del propietario (máximo 120 caracteres)."\n            )
        if password != password_confirm:
            raise ValidationError("La contraseña y su confirmación no coinciden.")

        validate_secret_for_role(password, Role.OWNER)

        with self._uow.transaction(immediate=True):
            if self._user_repo.count_active_owners() > 0:
                raise ConflictError("El sistema ya ha sido configurado previamente.")

            existing_user = self._user_repo.get_by_username(username)
            if existing_user is not None:
                raise ConflictError(f"El nombre de usuario '{username}' ya está en uso.")

            secret_h = hash_secret(password)
            user = self._user_repo.create(
                username=username,
                role=Role.OWNER,
                secret_hash=secret_h,
                display_name=display_name,
            )

            self._meta_repo.set("venue_name", venue)

            self._audit.record(
                event_type="system_setup_completed",
                user_id=user.id,
                details={"venue_name": venue, "owner_username": user.username},
                device_id=device_id,
                ip=ip,
            )

            return user
