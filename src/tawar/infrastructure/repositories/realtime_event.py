"""Outbox SQLite duradero para notificaciones en vivo."""

import sqlite3
from dataclasses import dataclass

USER_EVENT_TYPES = frozenset(
    {
        "user_created",
        "user_display_name_updated",
        "user_profile_updated",
        "user_role_updated",
        "user_active_status_changed",
        "user_secret_reset_by_admin",
        "user_unlocked_by_admin",
    }
)


INVENTORY_EVENT_TYPES = frozenset(
    {
        "inventory_products_imported",
        "inventory_product_created",
        "inventory_product_updated",
        "inventory_product_status_changed",
        "inventory_stock_movement",
        "inventory_category_created",
        "inventory_category_renamed",
        "inventory_category_status_changed",
    }
)


@dataclass(frozen=True)
class RealtimeEvent:
    id: int
    topic: str
    event_type: str
    audit_seq: int


class SqliteRealtimeEventRepository:
    """Escribe y consulta eventos mínimos vinculados al registro de auditoría."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    def record_audit_change(self, audit_seq: int, event_type: str, created_at_utc: str) -> None:
        cursor = self._conn.cursor()
        cursor.execute(
            """
            INSERT INTO realtime_event (topic, event_type, audit_seq, created_at_utc)
            VALUES ('audit', 'audit.changed', ?, ?)
            """,
            (audit_seq, created_at_utc),
        )
        if event_type in USER_EVENT_TYPES:
            cursor.execute(
                """
                INSERT INTO realtime_event (topic, event_type, audit_seq, created_at_utc)
                VALUES ('users', 'users.changed', ?, ?)
                """,
                (audit_seq, created_at_utc),
            )
        if event_type in INVENTORY_EVENT_TYPES:
            cursor.execute(
                """
                INSERT INTO realtime_event (topic, event_type, audit_seq, created_at_utc)
                VALUES ('inventory', 'inventory.changed', ?, ?)
                """,
                (audit_seq, created_at_utc),
            )
        cursor.close()

    def latest_id(self) -> int:
        cursor = self._conn.cursor()
        cursor.execute("SELECT COALESCE(MAX(id), 0) AS latest_id FROM realtime_event")
        row = cursor.fetchone()
        cursor.close()
        return int(row["latest_id"]) if row else 0

    def list_after(
        self,
        last_id: int,
        topics: tuple[str, ...],
        limit: int = 100,
    ) -> list[RealtimeEvent]:
        safe_topics = tuple(topic for topic in topics if topic in {"audit", "users", "inventory"})
        if not safe_topics:
            return []

        placeholders = ", ".join("?" for _ in safe_topics)
        cursor = self._conn.cursor()
        cursor.execute(
            f"""
            SELECT id, topic, event_type, audit_seq
            FROM realtime_event
            WHERE id > ? AND topic IN ({placeholders})
            ORDER BY id ASC
            LIMIT ?
            """,
            (last_id, *safe_topics, limit),
        )
        rows = cursor.fetchall()
        cursor.close()
        return [
            RealtimeEvent(
                id=int(row["id"]),
                topic=str(row["topic"]),
                event_type=str(row["event_type"]),
                audit_seq=int(row["audit_seq"]),
            )
            for row in rows
        ]
