"""Servicio de autenticación y sesiones.

Controla:
- Inicio de sesión por PIN (cajero, supervisor) y por contraseña (dueño).
- Límites temporales por cuenta, dispositivo e IP; la cuota IP es alta para redes LAN compartidas.
- Ciclo de vida de sesión: inactividad (180 s staff, 600 s owner), límite absoluto (12 h).
- Desbloqueo y revocación.
"""

import hashlib
import secrets
from datetime import datetime, timedelta
from typing import NamedTuple

from tawar.application.ports import (
    AuditLogPort,
    ClockPort,
    LoginAttemptRepositoryPort,
    SessionRepositoryPort,
    UnitOfWorkPort,
    UserRepositoryPort,
)
from tawar.domain.auth import LoginFailureCounts, Role, Session, User
from tawar.domain.errors import AuthenticationError
from tawar.infrastructure.security.hasher import hash_secret, verify_secret
from tawar.infrastructure.security.tokens import generate_session_token, hash_token

MAX_USER_FAILED_ATTEMPTS = 5
USER_LOCKOUT_MINUTES = 5
MAX_ACCOUNT_FAILED_ATTEMPTS = 5
ACCOUNT_WINDOW_MINUTES = 5
MAX_DEVICE_FAILED_ATTEMPTS = 10
MAX_IP_FAILED_ATTEMPTS = 60
GLOBAL_WINDOW_MINUTES = 10
MAX_SESSION_ABSOLUTE_HOURS = 12

_DUMMY_SECRET_HASH = hash_secret(secrets.token_urlsafe(32))
_GENERIC_AUTH_FAILURE = "Credenciales inválidas o inicio de sesión temporalmente limitado."
_GENERIC_CHALLENGE_FAILURE = "No se pudo completar la verificación."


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
        previous_token: str | None = None,
    ) -> AuthResult:
        """Autentica a un cajero o supervisor mediante su PIN."""
        user = self._user_repo.get_by_id(user_id)
        allowed_roles = frozenset({Role.CASHIER, Role.SUPERVISOR})
        role_matches = user is not None and user.role in allowed_roles
        identifier_key = self._identifier_key(
            "account" if role_matches else "staff-identifier",
            str(user.id) if role_matches and user is not None else str(user_id),
        )
        return self._authenticate(
            user=user,
            allowed_roles=allowed_roles,
            secret=pin,
            identifier_key=identifier_key,
            device_id=device_id,
            ip=ip,
            previous_token=previous_token,
        )

    def authenticate_owner(
        self,
        username: str,
        password: str,
        device_id: str,
        ip: str,
        previous_token: str | None = None,
    ) -> AuthResult:
        """Autentica al dueño con nombre de usuario y contraseña."""
        user = self._user_repo.get_by_username(username)
        allowed_roles = frozenset({Role.OWNER})
        role_matches = user is not None and user.role in allowed_roles
        normalized_username = username.strip().casefold()
        identifier_key = self._identifier_key(
            "account" if role_matches else "owner-identifier",
            str(user.id) if role_matches and user is not None else normalized_username,
        )
        return self._authenticate(
            user=user,
            allowed_roles=allowed_roles,
            secret=password,
            identifier_key=identifier_key,
            device_id=device_id,
            ip=ip,
            previous_token=previous_token,
        )

    @staticmethod
    def _identifier_key(namespace: str, value: str) -> str:
        normalized_value = value.strip().casefold()
        material = f"tawar-login:{namespace}:{normalized_value}".encode()
        return hashlib.sha256(material).hexdigest()

    def _failure_counts(
        self, identifier_key: str, device_id: str, ip: str, now_utc: datetime
    ) -> LoginFailureCounts:
        return self._attempt_repo.count_recent_failures(
            device_id=device_id,
            ip=ip,
            identifier_key=identifier_key,
            account_since_utc=now_utc - timedelta(minutes=ACCOUNT_WINDOW_MINUTES),
            source_since_utc=now_utc - timedelta(minutes=GLOBAL_WINDOW_MINUTES),
        )

    @staticmethod
    def _is_rate_limited(counts: LoginFailureCounts) -> bool:
        return (
            counts.account >= MAX_ACCOUNT_FAILED_ATTEMPTS
            or counts.device >= MAX_DEVICE_FAILED_ATTEMPTS
            or counts.ip >= MAX_IP_FAILED_ATTEMPTS
        )

    def _increment_user_failure(
        self, user_id: int, now_utc: datetime, device_id: str, ip: str
    ) -> None:
        current_user = self._user_repo.get_by_id(user_id)
        if current_user is None or not current_user.active:
            return

        new_fail_count = current_user.failed_count + 1
        already_locked = (
            current_user.locked_until_utc is not None and current_user.locked_until_utc > now_utc
        )
        lock_until = None
        if new_fail_count >= MAX_USER_FAILED_ATTEMPTS and not already_locked:
            lock_until = now_utc + timedelta(minutes=USER_LOCKOUT_MINUTES)
            self._audit.record(
                "user_temporarily_locked",
                user_id,
                {"locked_until": lock_until.isoformat()},
                device_id,
                ip,
            )
        self._user_repo.increment_failed_count(user_id, lock_until)

    def _record_failed_attempt(
        self,
        *,
        identifier_key: str,
        device_id: str,
        ip: str,
        user_id: int | None,
        lock_user_id: int | None,
        at_utc: datetime,
        event_type: str,
    ) -> None:
        self._attempt_repo.record_attempt(
            device_id=device_id,
            ip=ip,
            identifier_key=identifier_key,
            user_id=user_id,
            success=False,
            at_utc=at_utc,
        )
        if lock_user_id is not None:
            self._increment_user_failure(lock_user_id, at_utc, device_id, ip)
        counts = self._failure_counts(identifier_key, device_id, ip, at_utc)
        reached_scope = None
        if counts.account == MAX_ACCOUNT_FAILED_ATTEMPTS:
            reached_scope = "account"
        elif counts.device == MAX_DEVICE_FAILED_ATTEMPTS:
            reached_scope = "device"
        elif counts.ip == MAX_IP_FAILED_ATTEMPTS:
            reached_scope = "ip"
        if reached_scope is not None:
            self._audit.record(
                "rate_limit_reached",
                user_id,
                {"scope": reached_scope},
                device_id,
                ip,
            )
        self._audit.record(
            event_type,
            user_id,
            {"reason": "invalid_credentials"},
            device_id,
            ip,
        )

    def _authenticate(
        self,
        *,
        user: User | None,
        allowed_roles: frozenset[Role],
        secret: str,
        identifier_key: str,
        device_id: str,
        ip: str,
        previous_token: str | None,
    ) -> AuthResult:
        now_utc = self._clock.now_utc()
        counts = self._failure_counts(identifier_key, device_id, ip, now_utc)
        candidate_hash = user.secret_hash if user is not None else _DUMMY_SECRET_HASH
        matches = verify_secret(secret, candidate_hash)
        if self._is_rate_limited(counts):
            raise AuthenticationError(_GENERIC_AUTH_FAILURE)

        failed = False
        result: AuthResult | None = None
        with self._uow.transaction(immediate=True):
            now_utc = self._clock.now_utc()
            counts = self._failure_counts(identifier_key, device_id, ip, now_utc)
            current_user = self._user_repo.get_by_id(user.id) if user is not None else None
            role_matches = current_user is not None and current_user.role in allowed_roles
            account_locked = (
                current_user is not None
                and current_user.locked_until_utc is not None
                and current_user.locked_until_utc > now_utc
            )

            if self._is_rate_limited(counts) or account_locked:
                failed = True
            elif (
                current_user is None
                or not role_matches
                or not current_user.active
                or (user is not None and current_user.secret_hash != user.secret_hash)
                or not matches
            ):
                failed = True
                self._record_failed_attempt(
                    identifier_key=identifier_key,
                    device_id=device_id,
                    ip=ip,
                    user_id=current_user.id if current_user is not None else None,
                    lock_user_id=(
                        current_user.id
                        if current_user is not None
                        and role_matches
                        and current_user.active
                        and not matches
                        else None
                    ),
                    at_utc=now_utc,
                    event_type="user_login_failed",
                )
            else:
                self._attempt_repo.record_attempt(
                    device_id=device_id,
                    ip=ip,
                    identifier_key=identifier_key,
                    user_id=current_user.id,
                    success=True,
                    at_utc=now_utc,
                )
                self._user_repo.reset_failed_count(current_user.id)

                if previous_token:
                    old_token_hash = hash_token(previous_token)
                    old_session = self._session_repo.get_by_token_hash(old_token_hash)
                    if old_session is not None and old_session.revoked_at_utc is None:
                        self._session_repo.revoke_session(old_token_hash, now_utc)
                        self._audit.record(
                            "session_replaced",
                            old_session.user_id,
                            None,
                            old_session.device_id,
                            ip,
                        )

                raw_token = generate_session_token()
                token_hash = hash_token(raw_token)
                session = self._session_repo.create(
                    token_hash=token_hash,
                    user_id=current_user.id,
                    device_id=device_id,
                    created_at_utc=now_utc,
                    last_seen_at_utc=now_utc,
                )
                self._audit.record(
                    "user_login_success",
                    current_user.id,
                    None,
                    device_id,
                    ip,
                )
                result = AuthResult(user=current_user, session=session, raw_token=raw_token)

        if failed or result is None:
            raise AuthenticationError(_GENERIC_AUTH_FAILURE)
        return result

    def validate_session(
        self, raw_token: str, *, touch_last_seen: bool = True
    ) -> tuple[User, Session, bool]:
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
        if now_utc - session.created_at_utc >= timedelta(hours=MAX_SESSION_ABSOLUTE_HOURS):
            with self._uow.transaction(immediate=True):
                expired_session = self._session_repo.get_by_token_hash(token_h)
                if expired_session is not None and expired_session.revoked_at_utc is None:
                    self._session_repo.revoke_session(token_h, now_utc)
                    self._audit.record(
                        "session_expired",
                        user.id,
                        None,
                        session.device_id,
                    )
            raise AuthenticationError("Sesión inválida o revocada.")

        # Tiempo de inactividad
        idle_limit = (
            self._idle_timeout_owner if user.role == Role.OWNER else self._idle_timeout_staff
        )

        is_locked = False
        current_session: Session | None = None
        with self._uow.transaction(immediate=True):
            current_session = self._session_repo.get_by_token_hash(token_h)
            if current_session is None or current_session.revoked_at_utc is not None:
                raise AuthenticationError("Sesión inválida o revocada.")

            is_locked = current_session.locked_at_utc is not None
            idle_seconds = (now_utc - current_session.last_seen_at_utc).total_seconds()
            if not is_locked and idle_seconds >= idle_limit:
                self._session_repo.lock_session(token_h, now_utc)
                self._audit.record(
                    "session_locked_inactivity",
                    user.id,
                    None,
                    current_session.device_id,
                )
                is_locked = True
            elif not is_locked and touch_last_seen:
                self._session_repo.update_last_seen(token_h, now_utc)

            current_session = self._session_repo.get_by_token_hash(token_h)

        if current_session is None:
            raise AuthenticationError("Sesión inválida o revocada.")
        return user, current_session, is_locked

    def unlock_session(self, raw_token: str, secret: str, ip: str = "127.0.0.1") -> None:
        """Desbloquea una sesión bloqueada por inactividad comprobando el secreto."""
        token_h = hash_token(raw_token)
        session = self._session_repo.get_by_token_hash(token_h)
        if session is None or session.revoked_at_utc is not None or session.locked_at_utc is None:
            raise AuthenticationError(_GENERIC_CHALLENGE_FAILURE)

        user = self._user_repo.get_by_id(session.user_id)
        if user is None or not user.active:
            raise AuthenticationError(_GENERIC_CHALLENGE_FAILURE)

        identifier_key = self._identifier_key("account", str(user.id))
        now_utc = self._clock.now_utc()
        rate_limited = self._is_rate_limited(
            self._failure_counts(identifier_key, session.device_id, ip, now_utc)
        )
        matches = verify_secret(secret, user.secret_hash)
        failed = rate_limited
        with self._uow.transaction(immediate=True):
            now_utc = self._clock.now_utc()
            current_session = self._session_repo.get_by_token_hash(token_h)
            current_user = self._user_repo.get_by_id(user.id)
            counts = self._failure_counts(identifier_key, session.device_id, ip, now_utc)
            rate_limited = self._is_rate_limited(counts)
            account_locked = (
                current_user is not None
                and current_user.locked_until_utc is not None
                and current_user.locked_until_utc > now_utc
            )

            if (
                rate_limited
                or account_locked
                or current_session is None
                or current_session.revoked_at_utc is not None
                or current_session.locked_at_utc is None
                or current_user is None
                or not current_user.active
                or current_user.secret_hash != user.secret_hash
                or not matches
            ):
                failed = True
                if (
                    not rate_limited
                    and not account_locked
                    and current_session is not None
                    and current_session.revoked_at_utc is None
                    and current_session.locked_at_utc is not None
                    and current_user is not None
                    and current_user.active
                    and current_user.secret_hash == user.secret_hash
                    and not matches
                ):
                    self._record_failed_attempt(
                        identifier_key=identifier_key,
                        device_id=session.device_id,
                        ip=ip,
                        user_id=user.id,
                        lock_user_id=user.id,
                        at_utc=now_utc,
                        event_type="session_unlock_failed",
                    )
            else:
                self._attempt_repo.record_attempt(
                    device_id=session.device_id,
                    ip=ip,
                    identifier_key=identifier_key,
                    user_id=user.id,
                    success=True,
                    at_utc=now_utc,
                )
                self._user_repo.reset_failed_count(user.id)
                self._session_repo.unlock_session(token_h, now_utc)
                self._audit.record("session_unlocked", user.id, None, session.device_id, ip)

        if failed:
            raise AuthenticationError(_GENERIC_CHALLENGE_FAILURE)

    def logout_session(self, raw_token: str) -> None:
        """Revoca la sesión activa."""
        token_h = hash_token(raw_token)
        session = self._session_repo.get_by_token_hash(token_h)
        now_utc = self._clock.now_utc()
        with self._uow.transaction(immediate=True):
            current_session = self._session_repo.get_by_token_hash(token_h)
            if (
                session is not None
                and current_session is not None
                and current_session.revoked_at_utc is None
            ):
                self._session_repo.revoke_session(token_h, now_utc)
                self._audit.record("user_logout", session.user_id, None, session.device_id)

    def change_own_secret(
        self,
        user_id: int,
        current_secret: str,
        new_secret: str,
        device_id: str = "unknown-device",
        ip: str = "127.0.0.1",
    ) -> None:
        """Permite a un usuario cambiar su propio PIN/contraseña."""
        user = self._user_repo.get_by_id(user_id)
        if user is None or not user.active:
            raise AuthenticationError(_GENERIC_CHALLENGE_FAILURE)

        from tawar.domain.password_policy import validate_secret_for_role

        identifier_key = self._identifier_key("account", str(user.id))
        now_utc = self._clock.now_utc()
        rate_limited = self._is_rate_limited(
            self._failure_counts(identifier_key, device_id, ip, now_utc)
        )
        matches = verify_secret(current_secret, user.secret_hash)
        if rate_limited:
            raise AuthenticationError(_GENERIC_CHALLENGE_FAILURE)

        if matches:
            validate_secret_for_role(new_secret, user.role)
            new_hash = hash_secret(new_secret)
        else:
            new_hash = ""

        failed = False
        with self._uow.transaction(immediate=True):
            now_utc = self._clock.now_utc()
            current_user = self._user_repo.get_by_id(user_id)
            counts = self._failure_counts(identifier_key, device_id, ip, now_utc)
            rate_limited = self._is_rate_limited(counts)
            account_locked = (
                current_user is not None
                and current_user.locked_until_utc is not None
                and current_user.locked_until_utc > now_utc
            )

            if (
                rate_limited
                or account_locked
                or current_user is None
                or not current_user.active
                or current_user.secret_hash != user.secret_hash
            ):
                failed = True
            elif not matches:
                failed = True
                self._record_failed_attempt(
                    identifier_key=identifier_key,
                    device_id=device_id,
                    ip=ip,
                    user_id=user.id,
                    lock_user_id=user.id,
                    at_utc=now_utc,
                    event_type="user_secret_change_failed",
                )
            else:
                validate_secret_for_role(new_secret, current_user.role)
                self._attempt_repo.record_attempt(
                    device_id=device_id,
                    ip=ip,
                    identifier_key=identifier_key,
                    user_id=user.id,
                    success=True,
                    at_utc=now_utc,
                )
                self._user_repo.update_secret(user.id, new_hash)
                self._user_repo.reset_failed_count(user.id)
                self._session_repo.revoke_all_for_user(user.id, now_utc)
                self._audit.record("user_changed_own_secret", user.id, None, device_id, ip)

        if failed:
            raise AuthenticationError(_GENERIC_CHALLENGE_FAILURE)
