"""Repositorio SQLite para el registro de auditoría encadenado."""

import sqlite3
import uuid
from datetime import UTC, datetime

from tawar.application.ports import AuditLogPort
from tawar.infrastructure.db.uow import SqliteUnitOfWork
from tawar.infrastructure.repositories.realtime_event import SqliteRealtimeEventRepository
from tawar.infrastructure.security.hashchain import (
    GENESIS_HASH,
    AuditRecord,
    VerificationResult,
    build_record_canonical_body,
    canonical_json,
    compute_record_hash,
    verify_chain,
)

FORBIDDEN_DETAIL_KEYS = {"pin", "password", "token", "cookie", "secret", "authorization"}


def sanitize_details(details: dict[str, object] | None) -> dict[str, object]:
    """Filtra claves de secretos o las enmascara para que nunca entren al registro."""
    if not details:
        return {}
    clean: dict[str, object] = {}
    for k, v in details.items():
        if any(fk in k.lower() for fk in FORBIDDEN_DETAIL_KEYS):
            clean[k] = "[PROTEGIDO]"
        elif isinstance(v, dict):
            clean[k] = sanitize_details(v)
        else:
            clean[k] = v
    return clean


class SqliteAuditLog(AuditLogPort):
    """Implementa AuditLogPort con encadenamiento SHA-256 e inmutabilidad append-only."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    def record(
        self,
        event_type: str,
        user_id: int | None,
        details: dict[str, object] | None = None,
        device_id: str | None = None,
        ip: str | None = None,
        target_user_id: int | None = None,
    ) -> AuditRecord:
        """Agrega un registro atómicamente, dentro de la transacción activa o una propia."""
        if self._conn.in_transaction:
            return self._record(event_type, user_id, details, device_id, ip, target_user_id)

        with SqliteUnitOfWork(self._conn).transaction(immediate=True):
            return self._record(event_type, user_id, details, device_id, ip, target_user_id)

    def _record(
        self,
        event_type: str,
        user_id: int | None,
        details: dict[str, object] | None = None,
        device_id: str | None = None,
        ip: str | None = None,
        target_user_id: int | None = None,
    ) -> AuditRecord:
        """Escribe el registro dentro de una transacción activa."""
        clean_details = sanitize_details(details)
        detail_str = canonical_json(clean_details)

        dev_id = device_id or "system"
        ip_addr = ip or "127.0.0.1"
        rec_id = str(uuid.uuid4())
        now_iso = datetime.now(UTC).isoformat()

        cursor = self._conn.cursor()
        cursor.execute("SELECT seq, hash FROM audit_log ORDER BY seq DESC LIMIT 1")
        last_row = cursor.fetchone()

        if last_row:
            next_seq = int(last_row["seq"]) + 1
            prev_hash = str(last_row["hash"])
        else:
            next_seq = 1
            prev_hash = GENESIS_HASH

        canonical_body = build_record_canonical_body(
            seq=next_seq,
            record_id=rec_id,
            event_type=event_type,
            actor_user_id=user_id,
            target_user_id=target_user_id,
            device_id=dev_id,
            ip=ip_addr,
            detail_json=detail_str,
            created_at_utc=now_iso,
        )

        rec_hash = compute_record_hash(prev_hash, canonical_body)

        cursor.execute(
            """
            INSERT INTO audit_log (
                seq, id, event_type, actor_user_id, target_user_id,
                device_id, ip, detail_json, created_at_utc, prev_hash, hash
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                next_seq,
                rec_id,
                event_type,
                user_id,
                target_user_id,
                dev_id,
                ip_addr,
                detail_str,
                now_iso,
                prev_hash,
                rec_hash,
            ),
        )
        SqliteRealtimeEventRepository(self._conn).record_audit_change(
            next_seq,
            event_type,
            now_iso,
        )
        cursor.close()

        return AuditRecord(
            seq=next_seq,
            id=rec_id,
            event_type=event_type,
            actor_user_id=user_id,
            target_user_id=target_user_id,
            device_id=dev_id,
            ip=ip_addr,
            detail_json=detail_str,
            created_at_utc=now_iso,
            prev_hash=prev_hash,
            hash=rec_hash,
        )

    def get_latest_anchor(self) -> tuple[int, str] | None:
        """Retorna (seq, hash) del registro más reciente, o None si no hay registros."""
        cursor = self._conn.cursor()
        cursor.execute("SELECT seq, hash FROM audit_log ORDER BY seq DESC LIMIT 1")
        row = cursor.fetchone()
        cursor.close()
        if row:
            return (int(row["seq"]), str(row["hash"]))
        return None

    def count_records(self, event_type: str | None = None, user_id: int | None = None) -> int:
        """Cuenta los registros que coinciden con los filtros para paginación."""
        query = "SELECT COUNT(*) AS total FROM audit_log WHERE 1=1"
        params: list[object] = []
        if event_type:
            query += " AND event_type = ?"
            params.append(event_type)
        if user_id is not None:
            query += " AND (actor_user_id = ? OR target_user_id = ?)"
            params.extend([user_id, user_id])
        cursor = self._conn.cursor()
        cursor.execute(query, params)
        row = cursor.fetchone()
        cursor.close()
        return int(row["total"]) if row else 0

    def list_records(
        self,
        event_type: str | None = None,
        user_id: int | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[AuditRecord]:
        """Consulta registros paginados con filtros opcionales."""
        query = "SELECT * FROM audit_log WHERE 1=1"
        params: list[object] = []

        if event_type:
            query += " AND event_type = ?"
            params.append(event_type)

        if user_id is not None:
            query += " AND (actor_user_id = ? OR target_user_id = ?)"
            params.extend([user_id, user_id])

        query += " ORDER BY seq DESC LIMIT ? OFFSET ?"
        params.extend([limit, offset])

        cursor = self._conn.cursor()
        cursor.execute(query, params)
        rows = cursor.fetchall()
        cursor.close()

        return [
            AuditRecord(
                seq=int(r["seq"]),
                id=str(r["id"]),
                event_type=str(r["event_type"]),
                actor_user_id=int(r["actor_user_id"]) if r["actor_user_id"] is not None else None,
                target_user_id=int(r["target_user_id"])
                if r["target_user_id"] is not None
                else None,
                device_id=str(r["device_id"]),
                ip=str(r["ip"]),
                detail_json=str(r["detail_json"]),
                created_at_utc=str(r["created_at_utc"]),
                prev_hash=str(r["prev_hash"]),
                hash=str(r["hash"]),
            )
            for r in rows
        ]

    def verify_integrity(
        self, expected_anchor: tuple[int, str] | None = None
    ) -> VerificationResult:
        """Carga toda la cadena en orden ascendente y verifica su validez criptográfica."""
        cursor = self._conn.cursor()
        cursor.execute("SELECT * FROM audit_log ORDER BY seq ASC")
        rows = cursor.fetchall()
        cursor.close()

        records = [
            AuditRecord(
                seq=int(r["seq"]),
                id=str(r["id"]),
                event_type=str(r["event_type"]),
                actor_user_id=int(r["actor_user_id"]) if r["actor_user_id"] is not None else None,
                target_user_id=int(r["target_user_id"])
                if r["target_user_id"] is not None
                else None,
                device_id=str(r["device_id"]),
                ip=str(r["ip"]),
                detail_json=str(r["detail_json"]),
                created_at_utc=str(r["created_at_utc"]),
                prev_hash=str(r["prev_hash"]),
                hash=str(r["hash"]),
            )
            for r in rows
        ]
        return verify_chain(records, expected_anchor=expected_anchor)
