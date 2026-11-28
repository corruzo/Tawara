"""Servicio de administración de usuarios.

Requiere permisos granulares (Permission.MANAGE_USERS, Permission.UNLOCK_USER).
No existe borrado de usuarios.
El último owner activo no puede ser desactivado ni degradado.
"""

from collections.abc import Sequence

from tawar.application.ports import (
    AuditLogPort,
    ClockPort,
    SessionRepositoryPort,
    UnitOfWorkPort,
    UserRepositoryPort,
)
from tawar.domain.auth import Permission, Role, User
from tawar.domain.errors import AuthorizationError, ConflictError, NotFoundError, ValidationError
from tawar.domain.password_policy import validate_secret_for_role
from tawar.infrastructure.security.hasher import hash_secret


class UserService:
    """Gestiona la administración y ciclo de vida de usuarios."""

    def __init__(
        self,
        uow: UnitOfWorkPort,
        user_repo: UserRepositoryPort,
        session_repo: SessionRepositoryPort,
        clock: ClockPort,
        audit: AuditLogPort,
    ) -> None:
        self._uow = uow
        self._user_repo = user_repo
        self._session_repo = session_repo
        self._clock = clock
        self._audit = audit

    def list_users(self, actor: User) -> Sequence[User]:
        if not actor.has_permission(Permission.MANAGE_USERS):
            raise AuthorizationError("Permiso insuficiente para gestionar usuarios.")
        return self._user_repo.list_all()

    def create_user(
        self,
        actor: User,
        username: str,
        role: Role,
        secret: str,
        display_name: str = "",
    ) -> User:
        if not actor.has_permission(Permission.MANAGE_USERS):
            raise AuthorizationError("Permiso insuficiente para crear usuarios.")

        clean_username = username.strip()
        clean_display_name = display_name.strip() or clean_username
        if len(clean_display_name) > 120:
            raise ValidationError("Indique nombre y apellido (máximo 120 caracteres).")
        if not clean_username:
            raise ValidationError("El nombre de usuario no puede estar vacío.")

        validate_secret_for_role(secret, role)

        with self._uow.transaction(immediate=True):
            existing = self._user_repo.get_by_username(clean_username)
            if existing is not None:
                raise ConflictError(f"El usuario '{clean_username}' ya existe.")

            secret_h = hash_secret(secret)
            user = self._user_repo.create(
                username=clean_username,
                role=role,
                secret_hash=secret_h,
                display_name=clean_display_name,
            )

            self._audit.record(
                "user_created",
                actor.id,
                {"created_user_id": user.id, "created_username": user.username, "role": role.value},
            )
            return user

    def update_display_name(self, actor: User, target_user_id: int, display_name: str) -> None:
        """Actualiza el nombre visible sin modificar el identificador de acceso."""
        if not actor.has_permission(Permission.MANAGE_USERS) and actor.id != target_user_id:
            raise AuthorizationError("No puede modificar el perfil de otro usuario.")
        clean_name = " ".join(display_name.split())
        if not clean_name or len(clean_name) > 120:
            raise ValidationError("Indique nombre y apellido (máximo 120 caracteres).")
        with self._uow.transaction(immediate=True):
            target = self._user_repo.get_by_id(target_user_id)
            if target is None:
                raise NotFoundError("Usuario no encontrado.")
            self._user_repo.update_display_name(target.id, clean_name)
            self._audit.record(
                "user_display_name_updated",
                actor.id,
                {"target_user_id": target.id},
            )

    def update_user_profile(
        self, actor: User, target_user_id: int, display_name: str, new_role: Role
    ) -> None:
        """Actualiza nombre y rol del usuario en una única transacción."""
        if not actor.has_permission(Permission.MANAGE_USERS):
            raise AuthorizationError("Permiso insuficiente para editar usuarios.")
        clean_name = " ".join(display_name.split())
        if not clean_name or len(clean_name) > 120:
            raise ValidationError("Indique nombre y apellido (máximo 120 caracteres).")
        with self._uow.transaction(immediate=True):
            target = self._user_repo.get_by_id(target_user_id)
            if target is None:
                raise NotFoundError("Usuario no encontrado.")
            if target.role == Role.OWNER and new_role != Role.OWNER and target.active:
                if self._user_repo.count_active_owners() <= 1:
                    raise ConflictError("No se puede degradar al único dueño activo del sistema.")
            self._user_repo.update_display_name(target.id, clean_name)
            self._user_repo.update_role(target.id, new_role)
            self._audit.record(
                "user_profile_updated",
                actor.id,
                {"target_user_id": target.id, "new_role": new_role.value},
            )

    def update_user_role(self, actor: User, target_user_id: int, new_role: Role) -> None:
        if not actor.has_permission(Permission.MANAGE_USERS):
            raise AuthorizationError("Permiso insuficiente para cambiar roles.")

        with self._uow.transaction(immediate=True):
            target = self._user_repo.get_by_id(target_user_id)
            if target is None:
                raise NotFoundError("Usuario no encontrado.")

            if target.role == Role.OWNER and new_role != Role.OWNER:
                if self._user_repo.count_active_owners() <= 1 and target.active:
                    raise ConflictError("No se puede degradar al único dueño activo del sistema.")

            self._user_repo.update_role(target.id, new_role)
            self._audit.record(
                "user_role_updated",
                actor.id,
                {"target_user_id": target.id, "new_role": new_role.value},
            )

    def set_user_active(self, actor: User, target_user_id: int, active: bool) -> None:
        if not actor.has_permission(Permission.MANAGE_USERS):
            raise AuthorizationError("Permiso insuficiente para activar o desactivar usuarios.")

        with self._uow.transaction(immediate=True):
            target = self._user_repo.get_by_id(target_user_id)
            if target is None:
                raise NotFoundError("Usuario no encontrado.")

            if not active and target.role == Role.OWNER:
                if self._user_repo.count_active_owners() <= 1:
                    raise ConflictError("No se puede desactivar al único dueño activo del sistema.")

            self._user_repo.set_active(target.id, active)

            if not active:
                # Al desactivar se revocan inmediatamente todas sus sesiones
                now_utc = self._clock.now_utc()
                self._session_repo.revoke_all_for_user(target.id, now_utc)

            self._audit.record(
                "user_active_status_changed",
                actor.id,
                {"target_user_id": target.id, "active": active},
            )

    def reset_user_secret(
        self,
        actor: User,
        target_user_id: int,
        new_secret: str,
    ) -> None:
        if not actor.has_permission(Permission.MANAGE_USERS):
            raise AuthorizationError("Permiso insuficiente para restablecer secretos.")

        with self._uow.transaction(immediate=True):
            target = self._user_repo.get_by_id(target_user_id)
            if target is None:
                raise NotFoundError("Usuario no encontrado.")

            validate_secret_for_role(new_secret, target.role)
            new_hash = hash_secret(new_secret)
            self._user_repo.update_secret(target.id, new_hash)

            now_utc = self._clock.now_utc()
            self._session_repo.revoke_all_for_user(target.id, now_utc)

            self._audit.record(
                "user_secret_reset_by_admin",
                actor.id,
                {"target_user_id": target.id},
            )

    def unlock_user(self, actor: User, target_user_id: int) -> None:
        if not actor.has_permission(Permission.UNLOCK_USER):
            raise AuthorizationError("Permiso insuficiente para desbloquear usuarios.")

        with self._uow.transaction(immediate=True):
            target = self._user_repo.get_by_id(target_user_id)
            if target is None:
                raise NotFoundError("Usuario no encontrado.")

            self._user_repo.reset_failed_count(target.id)
            self._audit.record(
                "user_unlocked_by_admin",
                actor.id,
                {"target_user_id": target.id},
            )
