"""Servicio de autenticación y sesiones.

Controla:
- Inicio de sesión por PIN (cajero, supervisor) y por contraseña (dueño).
- Detección de fuerza bruta (5 fallos de usuario -> 5 min bloqueo; 10 fallos IP/device en 10 min).
- Ciclo de vida de sesión: inactividad (180 s staff, 600 s owner), límite absoluto (12 h).
- Desbloqueo y revocación.
"""

from datetime import timedelta
from typing import NamedTuple

from tawar.application.ports import (
    AuditLogPort,
    ClockPort,
    LoginAttemptRepositoryPort,
    SessionRepositoryPort,
    UnitOfWorkPort,
    UserRepositoryPort,
)
from tawar.domain.auth import Role, Session, User
from tawar.domain.errors import AuthenticationError
from tawar.infrastructure.security.hasher import hash_secret, verify_secret
from tawar.infrastructure.security.tokens import generate_session_token, hash_token

MAX_USER_FAILED_ATTEMPTS = 5
USER_LOCKOUT_MINUTES = 5
MAX_GLOBAL_FAILED_ATTEMPTS = 10
GLOBAL_WINDOW_MINUTES = 10
MAX_SESSION_ABSOLUTE_HOURS = 12


class AuthResult(NamedTuple):
    user: User
    session: Session
    raw_token: str


class AuthService:
    """Gestiona la autenticación, sesiones y seguridad de acceso."""

    def __init__(
        self,
        uow: UnitOfWorkPort,
        user_repo: UserRepositoryPort,
        session_repo: SessionRepositoryPort,
        attempt_repo: LoginAttemptRepositoryPort,
        clock: ClockPort,
        audit: AuditLogPort,
        idle_timeout_staff_seconds: int = 180,
        idle_timeout_owner_seconds: int = 600,
    ) -> None:
        self._uow = uow
        self._user_repo = user_repo
        self._session_repo = session_repo
        self._attempt_repo = attempt_repo
        self._clock = clock
        self._audit = audit
        self._idle_timeout_staff = idle_timeout_staff_seconds
        self._idle_timeout_owner = idle_timeout_owner_seconds

    def authenticate_staff_by_pin(
        self,
        user_id: int,
        pin: str,
        device_id: str,
        ip: str,
    ) -> AuthResult:
        """Autentica a un cajero o supervisor mediante su PIN."""
        user = self._user_repo.get_by_id(user_id)
        if user is None or user.role == Role.OWNER:
            raise AuthenticationError("Credenciales inválidas.")

        return self._authenticate_user(user, pin, device_id, ip)

    def authenticate_owner(
        self,
        username: str,
        password: str,
        device_id: str,
        ip: str,
    ) -> AuthResult:
        """Autentica al dueño con nombre de usuario y contraseña."""
        user = self._user_repo.get_by_username(username)
        if user is None or user.role != Role.OWNER:
            # Registrar intento fallido para mitigar enumeración
            now_utc = self._clock.now_utc()
            self._attempt_repo.record_attempt(device_id, ip, None, success=False, at_utc=now_utc)
            raise AuthenticationError("Credenciales inválidas.")

        return self._authenticate_user(user, password, device_id, ip)

    def _authenticate_user(
        self,
        user: User,
        secret: str,
        device_id: str,
        ip: str,
    ) -> AuthResult:
        now_utc = self._clock.now_utc()

        # 1. Verificar bloqueo por tasa de intentos de IP/dispositivo
        recent_cutoff = now_utc - timedelta(minutes=GLOBAL_WINDOW_MINUTES)
        recent_fails = self._attempt_repo.count_recent_failures(device_id, ip, recent_cutoff)
        if recent_fails >= MAX_GLOBAL_FAILED_ATTEMPTS:
            self._audit.record(
                "rate_limit_blocked",
                user.id,
                {"ip": ip, "device_id": device_id},
                device_id,
                ip,
            )
            raise AuthenticationError("Demasiados intentos fallidos. Intente de nuevo más tarde.")

        # 2. Verificar si el usuario está activo
        if not user.active:
            raise AuthenticationError("Credenciales inválidas.")

        # 3. Verificar si el usuario está bloqueado temporalmente
        if user.locked_until_utc and user.locked_until_utc > now_utc:
            self._audit.record("login_blocked_user_locked", user.id, None, device_id, ip)
            raise AuthenticationError(
                "Usuario bloqueado temporalmente por intentos fallidos. Intente más tarde."
            )

        # 4. Validar secreto
        matches = verify_secret(secret, user.secret_hash)
        if not matches:
            with self._uow.transaction(immediate=True):
                current_user = self._user_repo.get_by_id(user.id)
                if current_user is None:
                    raise AuthenticationError("Credenciales inválidas.")

                self._attempt_repo.record_attempt(
                    device_id, ip, user.id, success=False, at_utc=now_utc
                )
                new_fail_count = current_user.failed_count + 1
                lock_until = None
                already_locked = (
                    current_user.locked_until_utc is not None
                    and current_user.locked_until_utc > now_utc
                )
                if new_fail_count >= MAX_USER_FAILED_ATTEMPTS and not already_locked:
                    lock_until = now_utc + timedelta(minutes=USER_LOCKOUT_MINUTES)
                    self._audit.record(
                        "user_temporarily_locked",
                        user.id,
                        {"locked_until": lock_until.isoformat()},
                        device_id,
                        ip,
                    )
                self._user_repo.increment_failed_count(user.id, lock_until)
                self._audit.record("user_login_failed", user.id, None, device_id, ip)

            raise AuthenticationError("Credenciales inválidas.")

        # 5. Éxito: crear sesión y resetear intentos
        with self._uow.transaction(immediate=True):
            self._attempt_repo.record_attempt(device_id, ip, user.id, success=True, at_utc=now_utc)
            self._user_repo.reset_failed_count(user.id)

            raw_token = generate_session_token()
            token_h = hash_token(raw_token)

            session = self._session_repo.create(
                token_hash=token_h,
                user_id=user.id,
                device_id=device_id,
                created_at_utc=now_utc,
                last_seen_at_utc=now_utc,
            )

            self._audit.record("user_login_success", user.id, None, device_id, ip)

        return AuthResult(user=user, session=session, raw_token=raw_token)

    def validate_session(self, raw_token: str) -> tuple[User, Session, bool]:
        """Valida una sesión existente por token crudo.

        Retorna (User, Session, is_locked).
        Si la sesión es inválida, expirada o revocada, lanza AuthenticationError.
        """
        token_h = hash_token(raw_token)
        session = self._session_repo.get_by_token_hash(token_h)
        if session is None or session.revoked_at_utc is not None:
            raise AuthenticationError("Sesión inválida o revocada.")

        user = self._user_repo.get_by_id(session.user_id)
        if user is None or not user.active:
            raise AuthenticationError("Usuario inactivo o no encontrado.")

        now_utc = self._clock.now_utc()

        # Duración máxima absoluta: 12 horas
        if now_utc - session.created_at_utc > timedelta(hours=MAX_SESSION_ABSOLUTE_HOURS):
            self._session_repo.revoke_session(token_h, now_utc)
            raise AuthenticationError("La sesión ha expirado (límite de 12 horas alcanzado).")

        # Tiempo de inactividad
        idle_limit = (
            self._idle_timeout_owner if user.role == Role.OWNER else self._idle_timeout_staff
        )

        is_locked = session.locked_at_utc is not None
        if not is_locked and (now_utc - session.last_seen_at_utc).total_seconds() > idle_limit:
            with self._uow.transaction(immediate=True):
                self._session_repo.lock_session(token_h, now_utc)
                self._audit.record(
                    "session_locked_inactivity",
                    user.id,
                    None,
                    session.device_id,
                )
            is_locked = True

        if not is_locked:
            self._session_repo.update_last_seen(token_h, now_utc)

        return user, session, is_locked

    def unlock_session(self, raw_token: str, secret: str) -> None:
        """Desbloquea una sesión bloqueada por inactividad comprobando el secreto."""
        token_h = hash_token(raw_token)
        session = self._session_repo.get_by_token_hash(token_h)
        if session is None or session.revoked_at_utc is not None:
            raise AuthenticationError("Sesión inválida.")

        user = self._user_repo.get_by_id(session.user_id)
        if user is None or not user.active:
            raise AuthenticationError("Usuario no disponible.")

        if not verify_secret(secret, user.secret_hash):
            raise AuthenticationError("PIN o contraseña incorrecta.")

        now_utc = self._clock.now_utc()
        with self._uow.transaction(immediate=True):
            self._session_repo.unlock_session(token_h, now_utc)
            self._audit.record("session_unlocked", user.id, None, session.device_id)

    def logout_session(self, raw_token: str) -> None:
        """Revoca la sesión activa."""
        token_h = hash_token(raw_token)
        session = self._session_repo.get_by_token_hash(token_h)
        now_utc = self._clock.now_utc()
        with self._uow.transaction(immediate=True):
            self._session_repo.revoke_session(token_h, now_utc)
            if session:
                self._audit.record("user_logout", session.user_id, None, session.device_id)

    def change_own_secret(self, user_id: int, current_secret: str, new_secret: str) -> None:
        """Permite a un usuario cambiar su propio PIN/contraseña."""
        user = self._user_repo.get_by_id(user_id)
        if user is None or not user.active:
            raise AuthenticationError("Usuario no encontrado o inactivo.")

        if not verify_secret(current_secret, user.secret_hash):
            raise AuthenticationError("El secreto actual es incorrecto.")

        from tawar.domain.password_policy import validate_secret_for_role

        validate_secret_for_role(new_secret, user.role)

        new_hash = hash_secret(new_secret)
        now_utc = self._clock.now_utc()

        with self._uow.transaction(immediate=True):
            self._user_repo.update_secret(user.id, new_hash)
            # Al cambiar secreto se revocan las demás sesiones
            self._session_repo.revoke_all_for_user(user.id, now_utc)
            self._audit.record("user_changed_own_secret", user.id)
