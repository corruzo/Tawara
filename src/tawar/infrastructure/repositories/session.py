"""Repositorio SQLite para sesiones e intentos de login."""

import sqlite3
from datetime import UTC, datetime

from tawar.application.ports import LoginAttemptRepositoryPort, SessionRepositoryPort
from tawar.domain.auth import LoginFailureCounts, Session


class SqliteSessionRepository(SessionRepositoryPort):
    """Implementa SessionRepositoryPort sobre SQLite."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    def _row_to_session(self, row: sqlite3.Row) -> Session:
        locked_at = (
            datetime.fromisoformat(row["locked_at_utc"]).astimezone(UTC)
            if row["locked_at_utc"]
            else None
        )
        revoked_at = (
            datetime.fromisoformat(row["revoked_at_utc"]).astimezone(UTC)
            if row["revoked_at_utc"]
            else None
        )

        return Session(
            token_hash=str(row["token_hash"]),
            user_id=int(row["user_id"]),
            device_id=str(row["device_id"]),
            created_at_utc=datetime.fromisoformat(row["created_at_utc"]).astimezone(UTC),
            last_seen_at_utc=datetime.fromisoformat(row["last_seen_at_utc"]).astimezone(UTC),
            locked_at_utc=locked_at,
            revoked_at_utc=revoked_at,
        )

    def create(
        self,
        token_hash: str,
        user_id: int,
        device_id: str,
        created_at_utc: datetime,
        last_seen_at_utc: datetime,
    ) -> Session:
        cursor = self._conn.cursor()
        cursor.execute(
            """
            INSERT INTO session (
                token_hash, user_id, device_id,
                created_at_utc, last_seen_at_utc,
                locked_at_utc, revoked_at_utc
            )
            VALUES (?, ?, ?, ?, ?, NULL, NULL)
            """,
            (
                token_hash,
                user_id,
                device_id,
                created_at_utc.isoformat(),
                last_seen_at_utc.isoformat(),
            ),
        )
        cursor.close()
        return Session(
            token_hash=token_hash,
            user_id=user_id,
            device_id=device_id,
            created_at_utc=created_at_utc,
            last_seen_at_utc=last_seen_at_utc,
            locked_at_utc=None,
            revoked_at_utc=None,
        )

    def get_by_token_hash(self, token_hash: str) -> Session | None:
        cursor = self._conn.cursor()
        cursor.execute("SELECT * FROM session WHERE token_hash = ?", (token_hash,))
        row = cursor.fetchone()
        cursor.close()
        return self._row_to_session(row) if row else None

    def update_last_seen(self, token_hash: str, last_seen_at_utc: datetime) -> None:
        cursor = self._conn.cursor()
        cursor.execute(
            "UPDATE session SET last_seen_at_utc = ? WHERE token_hash = ?",
            (last_seen_at_utc.isoformat(), token_hash),
        )
        cursor.close()

    def lock_session(self, token_hash: str, locked_at_utc: datetime) -> None:
        cursor = self._conn.cursor()
        cursor.execute(
            "UPDATE session SET locked_at_utc = ? WHERE token_hash = ?",
            (locked_at_utc.isoformat(), token_hash),
        )
        cursor.close()

    def unlock_session(self, token_hash: str, last_seen_at_utc: datetime) -> None:
        cursor = self._conn.cursor()
        cursor.execute(
            "UPDATE session SET locked_at_utc = NULL, last_seen_at_utc = ? WHERE token_hash = ?",
            (last_seen_at_utc.isoformat(), token_hash),
        )
        cursor.close()

    def revoke_session(self, token_hash: str, revoked_at_utc: datetime) -> None:
        cursor = self._conn.cursor()
        cursor.execute(
            "UPDATE session SET revoked_at_utc = ? WHERE token_hash = ?",
            (revoked_at_utc.isoformat(), token_hash),
        )
        cursor.close()

    def revoke_all_for_user(self, user_id: int, revoked_at_utc: datetime) -> None:
        cursor = self._conn.cursor()
        cursor.execute(
            "UPDATE session SET revoked_at_utc = ? WHERE user_id = ? AND revoked_at_utc IS NULL",
            (revoked_at_utc.isoformat(), user_id),
        )
        cursor.close()


class SqliteLoginAttemptRepository(LoginAttemptRepositoryPort):
    """Implementa LoginAttemptRepositoryPort sobre SQLite."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    def record_attempt(
        self,
        device_id: str,
        ip: str,
        identifier_key: str,
        user_id: int | None,
        success: bool,
        at_utc: datetime,
    ) -> None:
        cursor = self._conn.cursor()
        cursor.execute(
            """
            INSERT INTO login_attempt (
                device_id, ip, identifier_key, user_id, success, at_utc
            )
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                device_id,
                ip,
                identifier_key,
                user_id,
                1 if success else 0,
                at_utc.isoformat(),
            ),
        )
        cursor.close()

    def count_recent_failures(
        self,
        device_id: str,
        ip: str,
        identifier_key: str,
        account_since_utc: datetime,
        source_since_utc: datetime,
    ) -> LoginFailureCounts:
        cursor = self._conn.cursor()
        cursor.execute(
            """
            SELECT
                (SELECT COUNT(*) FROM login_attempt
                 WHERE success = 0 AND identifier_key = ? AND at_utc >= ?) AS account_count,
                (SELECT COUNT(*) FROM login_attempt
                 WHERE success = 0 AND device_id = ? AND at_utc >= ?) AS device_count,
                (SELECT COUNT(*) FROM login_attempt
                 WHERE success = 0 AND ip = ? AND at_utc >= ?) AS ip_count
            """,
            (
                identifier_key,
                account_since_utc.isoformat(),
                device_id,
                source_since_utc.isoformat(),
                ip,
                source_since_utc.isoformat(),
            ),
        )
        row = cursor.fetchone()
        cursor.close()
        if row is None:
            return LoginFailureCounts(account=0, device=0, ip=0)
        return LoginFailureCounts(
            account=int(row["account_count"]),
            device=int(row["device_count"]),
            ip=int(row["ip_count"]),
        )
