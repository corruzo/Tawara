"""Pruebas de invariantes de autenticación con solicitudes concurrentes."""

import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from pathlib import Path

import pytest

import tawar.application.services.auth as auth_module
from tawar.application.services.auth import AuthService
from tawar.domain.auth import Role
from tawar.domain.errors import AuthenticationError
from tawar.infrastructure.clock import FakeClock
from tawar.infrastructure.db.connection import connection_scope
from tawar.infrastructure.db.migrator import Migrator
from tawar.infrastructure.db.uow import SqliteUnitOfWork
from tawar.infrastructure.repositories.audit_log import SqliteAuditLog
from tawar.infrastructure.repositories.session import (
    SqliteLoginAttemptRepository,
    SqliteSessionRepository,
)
from tawar.infrastructure.repositories.user import SqliteUserRepository
from tawar.infrastructure.security.hasher import hash_secret, verify_secret
from tawar.infrastructure.security.tokens import generate_session_token, hash_token


def test_parallel_failed_logins_apply_lockout_threshold(
    tmp_path: Path, fake_clock: FakeClock, monkeypatch: pytest.MonkeyPatch
) -> None:
    db_path = tmp_path / "concurrent_auth.db"
    with connection_scope(db_path) as conn:
        Migrator(conn).run_migrations()
        user = SqliteUserRepository(conn).create("cashier", Role.CASHIER, hash_secret("8492"))

    attempt_count = 5
    verify_barrier = threading.Barrier(attempt_count)
    original_verify = verify_secret

    def synchronized_verify(secret: str, stored_hash: str) -> bool:
        result = original_verify(secret, stored_hash)
        verify_barrier.wait(timeout=10)
        return result

    monkeypatch.setattr(auth_module, "verify_secret", synchronized_verify)

    def attempt_login(device_number: int) -> None:
        with connection_scope(db_path) as conn:
            service = AuthService(
                uow=SqliteUnitOfWork(conn),
                user_repo=SqliteUserRepository(conn),
                session_repo=SqliteSessionRepository(conn),
                attempt_repo=SqliteLoginAttemptRepository(conn),
                clock=fake_clock,
                audit=SqliteAuditLog(conn),
            )
            with pytest.raises(AuthenticationError, match="Credenciales inválidas"):
                service.authenticate_staff_by_pin(
                    user_id=user.id,
                    pin="0000",
                    device_id=f"device-{device_number}",
                    ip=f"192.168.1.{10 + device_number}",
                )

    with ThreadPoolExecutor(max_workers=attempt_count) as executor:
        futures = [executor.submit(attempt_login, number) for number in range(attempt_count)]
        for future in futures:
            future.result(timeout=15)

    with connection_scope(db_path) as conn:
        current_user = SqliteUserRepository(conn).get_by_id(user.id)
        assert current_user is not None
        assert current_user.failed_count == attempt_count
        assert current_user.locked_until_utc == fake_clock.now_utc() + timedelta(minutes=5)

        lock_events = SqliteAuditLog(conn).list_records(event_type="user_temporarily_locked")
        assert len(lock_events) == 1


def test_parallel_unknown_identifiers_share_atomic_ip_limit(
    tmp_path: Path, fake_clock: FakeClock, monkeypatch: pytest.MonkeyPatch
) -> None:
    db_path = tmp_path / "concurrent_unknown_auth.db"
    with connection_scope(db_path) as conn:
        Migrator(conn).run_migrations()

    attempt_count = 8
    max_ip_failures = 3
    verify_barrier = threading.Barrier(attempt_count)

    def synchronized_invalid_verify(secret: str, stored_hash: str) -> bool:
        verify_barrier.wait(timeout=10)
        return False

    monkeypatch.setattr(auth_module, "verify_secret", synchronized_invalid_verify)
    monkeypatch.setattr(auth_module, "MAX_IP_FAILED_ATTEMPTS", max_ip_failures)

    def attempt_unknown_login(user_number: int) -> None:
        with connection_scope(db_path) as conn:
            service = AuthService(
                uow=SqliteUnitOfWork(conn),
                user_repo=SqliteUserRepository(conn),
                session_repo=SqliteSessionRepository(conn),
                attempt_repo=SqliteLoginAttemptRepository(conn),
                clock=fake_clock,
                audit=SqliteAuditLog(conn),
            )
            with pytest.raises(AuthenticationError, match="Credenciales inválidas"):
                service.authenticate_staff_by_pin(
                    user_id=1000 + user_number,
                    pin="0000",
                    device_id=f"device-{user_number}",
                    ip="192.168.1.20",
                )

    with ThreadPoolExecutor(max_workers=attempt_count) as executor:
        futures = [
            executor.submit(attempt_unknown_login, number) for number in range(attempt_count)
        ]
        for future in futures:
            future.result(timeout=15)

    with connection_scope(db_path) as conn:
        attempts = conn.execute("SELECT COUNT(*) FROM login_attempt WHERE success = 0").fetchone()[
            0
        ]
        assert attempts == max_ip_failures
        assert (
            len(SqliteAuditLog(conn).list_records(event_type="user_login_failed"))
            == max_ip_failures
        )


def test_unlock_and_audit_rollback_together(
    tmp_path: Path, fake_clock: FakeClock, monkeypatch: pytest.MonkeyPatch
) -> None:
    db_path = tmp_path / "unlock_rollback.db"
    with connection_scope(db_path) as conn:
        Migrator(conn).run_migrations()
        user = SqliteUserRepository(conn).create("cashier", Role.CASHIER, hash_secret("8492"))
        now = fake_clock.now_utc()
        token = generate_session_token()
        token_hash = hash_token(token)
        session_repo = SqliteSessionRepository(conn)
        session_repo.create(token_hash, user.id, "device", now, now)
        session_repo.lock_session(token_hash, now)

        audit = SqliteAuditLog(conn)
        service = AuthService(
            uow=SqliteUnitOfWork(conn),
            user_repo=SqliteUserRepository(conn),
            session_repo=session_repo,
            attempt_repo=SqliteLoginAttemptRepository(conn),
            clock=fake_clock,
            audit=audit,
        )

        def fail_audit(*args: object, **kwargs: object) -> None:
            raise RuntimeError("audit failure")

        monkeypatch.setattr(audit, "record", fail_audit)
        with pytest.raises(RuntimeError, match="audit failure"):
            service.unlock_session(token, "8492")

        stored_session = session_repo.get_by_token_hash(token_hash)
        assert stored_session is not None
        assert stored_session.locked_at_utc == now
