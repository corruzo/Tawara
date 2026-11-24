"""Módulo criptográfico de cadena de hashes (hashchain) para auditoría.

Garantiza integridad append-only mediante:
- Serialización canónica: claves ordenadas, sin espacios superfluos, codificación UTF-8.
- hash = SHA-256(prev_hash + JSON canónico del registro).
- Hash génesis: 64 ceros ("0" * 64).
- Verificación exhaustiva: consecutividad de seq, coincidencia de prev_hash y validez de hash.
"""

import hashlib
import json
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

GENESIS_HASH = "0" * 64


@dataclass(frozen=True)
class AuditRecord:
    """Representación de un registro en la cadena de auditoría."""

    seq: int
    id: str
    event_type: str
    actor_user_id: int | None
    target_user_id: int | None
    device_id: str
    ip: str
    detail_json: str
    created_at_utc: str
    prev_hash: str
    hash: str


@dataclass(frozen=True)
class VerificationResult:
    """Resultado de la verificación de integridad de la cadena."""

    valid: bool
    failing_seq: int | None = None
    reason: str | None = None


def canonical_json(data: dict[str, Any]) -> str:
    """Serializa un diccionario a JSON canónico determinista."""
    return json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def compute_record_hash(prev_hash: str, canonical_body: str) -> str:
    """Calcula SHA-256 de prev_hash concatenado con el JSON canónico del registro."""
    payload = prev_hash + canonical_body
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def build_record_canonical_body(
    seq: int,
    record_id: str,
    event_type: str,
    actor_user_id: int | None,
    target_user_id: int | None,
    device_id: str,
    ip: str,
    detail_json: str,
    created_at_utc: str,
) -> str:
    """Construye la representación canónica de los campos del registro."""
    body_dict = {
        "actor_user_id": actor_user_id,
        "created_at_utc": created_at_utc,
        "detail_json": detail_json,
        "device_id": device_id,
        "event_type": event_type,
        "id": record_id,
        "ip": ip,
        "seq": seq,
        "target_user_id": target_user_id,
    }
    return canonical_json(body_dict)


def verify_chain(
    records: Sequence[AuditRecord],
    expected_anchor: tuple[int, str] | None = None,
) -> VerificationResult:
    """Verifica la integridad de la cadena de auditoría.

    Comprueba:
    1. Que los números seq sean consecutivos comenzando en 1 (o si la cadena está vacía).
    2. Que el primer registro tenga prev_hash == GENESIS_HASH.
    3. Que para todo i > 0: record[i].prev_hash == record[i-1].hash.
    4. Que para cada registro se cumpla: record.hash == SHA256(prev_hash + canonical_body).
    5. Si se proporciona expected_anchor (seq, hash), verifica que el registro final coincida
       exactamente (detectando truncamiento de registros finales).
    """
    if not records:
        if expected_anchor is not None:
            return VerificationResult(
                valid=False,
                failing_seq=expected_anchor[0],
                reason=f"Cadena vacía pero se esperaba ancla en seq {expected_anchor[0]}",
            )
        return VerificationResult(valid=True)

    expected_prev = GENESIS_HASH

    for idx, rec in enumerate(records):
        expected_seq = idx + 1
        if rec.seq != expected_seq:
            return VerificationResult(
                valid=False,
                failing_seq=rec.seq if rec.seq > 0 else expected_seq,
                reason=(
                    f"Hueco o discontinuidad en seq: esperado {expected_seq}, encontrado {rec.seq}"
                ),
            )

        if rec.prev_hash != expected_prev:
            return VerificationResult(
                valid=False,
                failing_seq=rec.seq,
                reason=(
                    f"prev_hash incorrecto en seq {rec.seq}: "
                    f"esperado {expected_prev}, encontrado {rec.prev_hash}"
                ),
            )

        canonical_body = build_record_canonical_body(
            seq=rec.seq,
            record_id=rec.id,
            event_type=rec.event_type,
            actor_user_id=rec.actor_user_id,
            target_user_id=rec.target_user_id,
            device_id=rec.device_id,
            ip=rec.ip,
            detail_json=rec.detail_json,
            created_at_utc=rec.created_at_utc,
        )

        expected_hash = compute_record_hash(rec.prev_hash, canonical_body)
        if rec.hash != expected_hash:
            return VerificationResult(
                valid=False,
                failing_seq=rec.seq,
                reason=(
                    f"Hash corrupto en seq {rec.seq}: "
                    f"esperado {expected_hash}, encontrado {rec.hash}"
                ),
            )

        expected_prev = rec.hash

    if expected_anchor is not None:
        anchor_seq, anchor_hash = expected_anchor
        last_rec = records[-1]
        if last_rec.seq != anchor_seq or last_rec.hash != anchor_hash:
            return VerificationResult(
                valid=False,
                failing_seq=last_rec.seq,
                reason=(
                    f"Discrepancia con el ancla externa: ancla ({anchor_seq}, {anchor_hash}) vs "
                    f"último registro ({last_rec.seq}, {last_rec.hash})"
                ),
            )

    return VerificationResult(valid=True)
