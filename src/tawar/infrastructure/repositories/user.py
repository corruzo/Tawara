"""Repositorio SQLite para usuarios."""

import sqlite3
from datetime import UTC, datetime

from tawar.application.ports import UserRepositoryPort
from tawar.domain.auth import Role, User


class SqliteUserRepository(UserRepositoryPort):
    """Implementa UserRepositoryPort sobre SQLite."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    def _row_to_user(self, row: sqlite3.Row) -> User:
        locked_until = None
        if row["locked_until_utc"]:
            locked_until = datetime.fromisoformat(row["locked_until_utc"]).astimezone(UTC)

        created_at = datetime.fromisoformat(row["created_at_utc"]).astimezone(UTC)

        return User(
            id=int(row["id"]),
            username=str(row["username"]),
            role=Role(str(row["role"])),
            secret_hash=str(row["secret_hash"]),
            active=bool(row["active"]),
            failed_count=int(row["failed_count"]),
            locked_until_utc=locked_until,
            created_at_utc=created_at,
            display_name=str(row['display_name']),
        )

    def count_active_owners(self) -> int:
        cursor = self._conn.cursor()
        cursor.execute(
            "SELECT COUNT(*) as cnt FROM user WHERE role = ? AND active = 1",
            (Role.OWNER.value,),
        )
        row = cursor.fetchone()
        cursor.close()
        return int(row["cnt"]) if row else 0

    def get_by_id(self, user_id: int) -> User | None:
        cursor = self._conn.cursor()
        cursor.execute("SELECT * FROM user WHERE id = ?", (user_id,))
        row = cursor.fetchone()
        cursor.close()
        return self._row_to_user(row) if row else None

    def get_by_username(self, username: str) -> User | None:
        cursor = self._conn.cursor()
        cursor.execute("SELECT * FROM user WHERE username = ? COLLATE NOCASE", (username.strip(),))
        row = cursor.fetchone()
        cursor.close()
        return self._row_to_user(row) if row else None

    def list_all(self) -> list[User]:
        cursor = self._conn.cursor()
        cursor.execute("SELECT * FROM user ORDER BY username COLLATE NOCASE ASC")
        rows = cursor.fetchall()
        cursor.close()
        return [self._row_to_user(r) for r in rows]

    def list_active_staff(self) -> list[User]:
        cursor = self._conn.cursor()
        cursor.execute(
            """
            SELECT * FROM user
            WHERE active = 1 AND role IN (?, ?)
            ORDER BY username COLLATE NOCASE ASC
            """,
            (Role.CASHIER.value, Role.SUPERVISOR.value),
        )
        rows = cursor.fetchall()
        cursor.close()
        return [self._row_to_user(r) for r in rows]

    def create(self, username: str, role: Role, secret_hash: str, display_name: str = '') -> User:
        now_iso = datetime.now(UTC).isoformat()
        cursor = self._conn.cursor()
        cursor.execute(
            """
            INSERT INTO user (
                username, display_name, role, secret_hash,
                active, failed_count, locked_until_utc, created_at_utc
            )
            VALUES (?, ?, ?, ?, 1, 0, NULL, ?)
            """,
            (\n                username.strip(),\n                display_name.strip() or username.strip(),\n                role.value,\n                secret_hash,\n                now_iso,\n            ),
        )
        new_id = cursor.lastrowid
        cursor.close()
        if new_id is None:
            raise RuntimeError("Fallo al insertar usuario en la base de datos.")
        user = self.get_by_id(new_id)
        if user is None:
            raise RuntimeError("Usuario creado no encontrado.")
        return user

    def update_display_name(self, user_id: int, display_name: str) -> None:
        cursor = self._conn.cursor()
        cursor.execute(\n            "UPDATE user SET display_name = ? WHERE id = ?",\n            (display_name.strip(), user_id),\n        )
        cursor.close()

    def update_role(self, user_id: int, new_role: Role) -> None:
        cursor = self._conn.cursor()
        cursor.execute("UPDATE user SET role = ? WHERE id = ?", (new_role.value, user_id))
        cursor.close()

    def update_secret(self, user_id: int, new_secret_hash: str) -> None:
        cursor = self._conn.cursor()
        cursor.execute("UPDATE user SET secret_hash = ? WHERE id = ?", (new_secret_hash, user_id))
        cursor.close()

    def set_active(self, user_id: int, active: bool) -> None:
        cursor = self._conn.cursor()
        cursor.execute("UPDATE user SET active = ? WHERE id = ?", (1 if active else 0, user_id))
        cursor.close()

    def increment_failed_count(self, user_id: int, lock_until: datetime | None) -> None:
        lock_str = lock_until.isoformat() if lock_until else None
        cursor = self._conn.cursor()
        cursor.execute(
            """
            UPDATE user
            SET failed_count = failed_count + 1,
                locked_until_utc = COALESCE(?, locked_until_utc)
            WHERE id = ?
            """,
            (lock_str, user_id),
        )
        cursor.close()

    def reset_failed_count(self, user_id: int) -> None:
        cursor = self._conn.cursor()
        cursor.execute(
            "UPDATE user SET failed_count = 0, locked_until_utc = NULL WHERE id = ?",
            (user_id,),
        )
        cursor.close()
