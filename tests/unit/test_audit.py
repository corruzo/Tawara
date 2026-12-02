"""Pruebas unitarias y de integración para la cadena de auditoría (hashchain).

Cubre:
- Triggers UPDATE y DELETE que abortan con 'audit_log es solo-agregar'.
- Detección de alteración de campos con indicación del seq exacto.
- Detección de borrado intermedio de registros.
- Detección de truncamiento contra un ancla esperada.
- Verificación de que detail_json nunca almacena secretos en claro.
- Atomicidad: la operación de negocio y su registro hacen rollback juntos si falla.
- Concurrencia de 200 escrituras sin pérdidas ni duplicados y con seq consecutivos.
- Resiliencia: aborto abrupto de proceso en SQLite WAL.
"""

import shutil
import sqlite3
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier

import pytest

from tawar.domain.auth import Role
from tawar.infrastructure.db.connection import connection_scope, create_connection
from tawar.infrastructure.db.migrator import Migrator
from tawar.infrastructure.db.uow import SqliteUnitOfWork
from tawar.infrastructure.repositories.audit_log import SqliteAuditLog
from tawar.infrastructure.repositories.realtime_event import SqliteRealtimeEventRepository
from tawar.infrastructure.repositories.user import SqliteUserRepository
from tawar.infrastructure.security.hasher import hash_secret


def test_triggers_prevent_update_and_delete(db_connection: sqlite3.Connection) -> None:
    audit = SqliteAuditLog(db_connection)
    rec = audit.record("test_event", user_id=None, details={"key": "val"})

    # Intento de UPDATE directo
    with pytest.raises(sqlite3.DatabaseError, match="audit_log es solo-agregar"):
        db_connection.execute(
            "UPDATE audit_log SET event_type = 'hacked' WHERE seq = ?", (rec.seq,)
        )

    # Intento de DELETE directo
    with pytest.raises(sqlite3.DatabaseError, match="audit_log es solo-agregar"):
        db_connection.execute("DELETE FROM audit_log WHERE seq = ?", (rec.seq,))


def test_alteration_detected_with_exact_seq(tmp_path: Path) -> None:
    db_file = tmp_path / "tamper_test.db"
    conn = create_connection(db_file)
    Migrator(conn).run_migrations()
    audit = SqliteAuditLog(conn)

    audit.record("ev1", user_id=None)
    audit.record("ev2", user_id=None)
    audit.record("ev3", user_id=None)

    res_ok = audit.verify_integrity()
    assert res_ok.valid

    # Bypassear temporalmente el trigger para simular corrupción física en disco
    conn.execute("DROP TRIGGER trg_audit_log_no_update")
    conn.execute("UPDATE audit_log SET event_type = 'tampered' WHERE seq = 2")

    res_bad = audit.verify_integrity()
    assert not res_bad.valid
    assert res_bad.failing_seq == 2
    conn.close()


def test_intermediate_deletion_detected(tmp_path: Path) -> None:
    db_file = tmp_path / "delete_test.db"
    conn = create_connection(db_file)
    Migrator(conn).run_migrations()
    audit = SqliteAuditLog(conn)

    audit.record("ev1", None)
    audit.record("ev2", None)
    audit.record("ev3", None)

    # Eliminar registro intermedio
    conn.execute("DROP TRIGGER trg_audit_log_no_delete")
    conn.execute("DELETE FROM audit_log WHERE seq = 2")

    res_bad = audit.verify_integrity()
    assert not res_bad.valid
    assert res_bad.failing_seq in (2, 3)
    conn.close()


def test_anchor_detects_truncation(tmp_path: Path) -> None:
    db_file = tmp_path / "anchor_test.db"
    conn = create_connection(db_file)
    Migrator(conn).run_migrations()
    audit = SqliteAuditLog(conn)

    audit.record("ev1", None)
    audit.record("ev2", None)
    r3 = audit.record("ev3", None)

    anchor = (r3.seq, r3.hash)

    # Truncar el último registro (borrando seq 3)
    conn.execute("DROP TRIGGER trg_audit_log_no_delete")
    conn.execute("DELETE FROM audit_log WHERE seq = 3")

    # Sin ancla, los 2 primeros parecen válidos
    res_no_anchor = audit.verify_integrity()
    assert res_no_anchor.valid

    # Con el ancla externa, detecta el truncamiento
    res_with_anchor = audit.verify_integrity(expected_anchor=anchor)
    assert not res_with_anchor.valid
    assert "Discrepancia con el ancla externa" in (res_with_anchor.reason or "")
    conn.close()


def test_detail_json_never_contains_raw_secrets(db_connection: sqlite3.Connection) -> None:
    user_repo = SqliteUserRepository(db_connection)
    user = user_repo.create("audit_actor", Role.OWNER, hash_secret("claveDueño12345"))

    audit = SqliteAuditLog(db_connection)
    rec = audit.record(
        "auth_event",
        user_id=user.id,
        details={
            "pin": "1234",
            "password": "SuperSecretPassword123!",
            "token": "secret_session_token",
            "cookie": "my_auth_cookie",
            "nested": {"user_pin": "5678"},
        },
    )

    cursor = db_connection.cursor()
    cursor.execute("SELECT detail_json FROM audit_log WHERE seq = ?", (rec.seq,))
    raw_json = cursor.fetchone()["detail_json"]
    cursor.close()

    assert "1234" not in raw_json
    assert "SuperSecretPassword123!" not in raw_json
    assert "secret_session_token" not in raw_json
    assert "5678" not in raw_json
    assert "[PROTEGIDO]" in raw_json


def test_business_op_and_audit_rollback_together(
    db_connection: sqlite3.Connection,
) -> None:
    user_repo = SqliteUserRepository(db_connection)
    audit = SqliteAuditLog(db_connection)
    uow = SqliteUnitOfWork(db_connection)

    with pytest.raises(RuntimeError):
        with uow.transaction():
            user = user_repo.create("rollback_user", Role.CASHIER, hash_secret("8192"))
            audit.record("user_created", user.id)
            raise RuntimeError("Fallo deliberado de operación")

    # Ni el usuario ni el registro de auditoría deben existir
    assert user_repo.get_by_username("rollback_user") is None
    cursor = db_connection.cursor()
    cursor.execute("SELECT COUNT(*) as cnt FROM audit_log WHERE event_type = 'user_created'")
    assert cursor.fetchone()["cnt"] == 0
    cursor.execute("SELECT COUNT(*) as cnt FROM realtime_event")
    assert cursor.fetchone()["cnt"] == 0
    cursor.close()


def test_audit_outbox_emits_only_minimal_authorized_topics(
    db_connection: sqlite3.Connection,
) -> None:
    user = SqliteUserRepository(db_connection).create(
        "audit_actor",
        Role.OWNER,
        hash_secret("strongOwnerPassword!"),
    )
    audit = SqliteAuditLog(db_connection)
    user_record = audit.record(
        "user_created",
        user.id,
        details={"display_name": "Nuevo usuario", "password": "do-not-publish"},
    )
    login_record = audit.record("user_login_success", user.id)
    events = SqliteRealtimeEventRepository(db_connection)

    audit_events = events.list_after(0, ("audit",))
    user_events = events.list_after(0, ("users",))

    assert [event.audit_seq for event in audit_events] == [user_record.seq, login_record.seq]
    assert len(user_events) == 1
    assert user_events[0].event_type == "users.changed"
    assert user_events[0].audit_seq == user_record.seq
    assert "do-not-publish" not in repr(audit_events + user_events)


def test_inventory_event_migration_preserves_existing_outbox_entries(tmp_path: Path) -> None:
    migration_source = (
        Path(__file__).resolve().parents[2] / "src/tawar/infrastructure/db/migrations"
    )
    previous_migrations = tmp_path / "previous_migrations"
    previous_migrations.mkdir()
    for migration in migration_source.glob("*.sql"):
        version = int(migration.name.split("_", 1)[0])
        if version <= 7:
            shutil.copy2(migration, previous_migrations / migration.name)

    conn = create_connection(tmp_path / "upgrade_test.db")
    Migrator(conn, migrations_dir=previous_migrations).run_migrations()
    user = SqliteUserRepository(conn).create(
        "migration_actor",
        Role.OWNER,
        hash_secret("strongOwnerPassword!"),
    )
    audit = SqliteAuditLog(conn)
    audit.record("user_created", user.id)
    outbox = SqliteRealtimeEventRepository(conn)
    events_before = outbox.list_after(0, ("audit", "users"))
    assert [event.topic for event in events_before] == ["audit", "users"]

    Migrator(conn).run_migrations()
    events_after = outbox.list_after(0, ("audit", "users", "inventory"))
    assert events_after == events_before

    inventory_record = audit.record("inventory_product_created", user.id)
    inventory_events = outbox.list_after(0, ("inventory",))
    assert len(inventory_events) == 1
    assert inventory_events[0].event_type == "inventory.changed"
    assert inventory_events[0].audit_seq == inventory_record.seq
    conn.close()


def test_200_concurrent_writes(tmp_path: Path) -> None:
    db_file = tmp_path / "concurrent_audit.db"
    conn_init = create_connection(db_file)
    Migrator(conn_init).run_migrations()
    conn_init.close()

    total_writes = 200
    ready_writers = Barrier(8)

    def write_worker(idx: int) -> None:
        with connection_scope(db_file) as conn:
            audit = SqliteAuditLog(conn)
            ready_writers.wait(timeout=10)
            audit.record(f"worker_event_{idx}", user_id=None, details={"idx": idx})

    with ThreadPoolExecutor(max_workers=8) as executor:
        futures = [executor.submit(write_worker, i) for i in range(total_writes)]
        for f in futures:
            f.result()

    conn_check = create_connection(db_file)
    audit_check = SqliteAuditLog(conn_check)

    cursor = conn_check.cursor()
    cursor.execute("SELECT COUNT(*) as cnt FROM audit_log")
    count = cursor.fetchone()["cnt"]
    cursor.close()

    assert count == total_writes

    res = audit_check.verify_integrity()
    assert res.valid
    conn_check.close()


def test_resilience_process_killed_mid_write(tmp_path: Path) -> None:
    db_file = tmp_path / "kill_test.db"
    conn = create_connection(db_file)
    Migrator(conn).run_migrations()
    audit = SqliteAuditLog(conn)
    audit.record("initial_event", None)
    conn.close()

    # Script hijo que inicia BEGIN IMMEDIATE, inserta y se aborta con sys.exit(-1) sin commit
    child_code = f"""
import sys
from tawar.infrastructure.db.connection import create_connection
from tawar.infrastructure.repositories.audit_log import SqliteAuditLog

conn = create_connection(r"{db_file}")
audit = SqliteAuditLog(conn)
conn.execute("BEGIN IMMEDIATE")
audit.record("aborted_event", None)
# Aborto inmediato sin COMMIT
sys.exit(-1)
"""
    cmd = [sys.executable, "-c", child_code]
    proc = subprocess.run(cmd, capture_output=True)
    assert proc.returncode != 0

    # Reconectar: SQLite WAL debe recuperarse automáticamente sin corrupción
    conn_after = create_connection(db_file)
    audit_after = SqliteAuditLog(conn_after)
    verify_res = audit_after.verify_integrity()
    assert verify_res.valid

    # El registro abortado no fue confirmado
    cursor = conn_after.cursor()
    cursor.execute("SELECT COUNT(*) as cnt FROM audit_log WHERE event_type = 'aborted_event'")
    assert cursor.fetchone()["cnt"] == 0
    cursor.close()
    conn_after.close()
