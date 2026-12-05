"""Operaciones transaccionales del inventario multi-almacén.

El kardex es append-only. Los saldos son una proyección actualizada en la misma
transacción SQLite y el trigger de esquema mantiene el agregado legado del producto.
"""

import sqlite3
import uuid
from collections.abc import Sequence
from datetime import timedelta
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import cast

from tawar.application.ports import AuditLogPort, ClockPort, UnitOfWorkPort
from tawar.application.services.inventory import quantity_to_milli
from tawar.domain.auth import Permission, User
from tawar.domain.errors import AuthorizationError, ConflictError, NotFoundError, ValidationError

POSITIVE_MOVEMENTS = {
    "opening_balance",
    "purchase_in",
    "positive_adjustment",
    "customer_return",
    "transfer_in",
}
NEGATIVE_MOVEMENTS = {
    "sale_out",
    "consumption_out",
    "negative_adjustment",
    "loss",
    "supplier_return",
    "transfer_out",
}
MOVEMENT_PERMISSION = {
    "opening_balance": Permission.REGISTER_INVENTORY_ENTRY,
    "purchase_in": Permission.REGISTER_INVENTORY_ENTRY,
    "customer_return": Permission.REGISTER_INVENTORY_ENTRY,
    "sale_out": Permission.REGISTER_INVENTORY_EXIT,
    "consumption_out": Permission.REGISTER_INVENTORY_EXIT,
    "supplier_return": Permission.REGISTER_INVENTORY_EXIT,
    "positive_adjustment": Permission.ADJUST_INVENTORY,
    "negative_adjustment": Permission.ADJUST_INVENTORY,
    "loss": Permission.ADJUST_INVENTORY,
    "transfer_in": Permission.TRANSFER_INVENTORY,
    "transfer_out": Permission.TRANSFER_INVENTORY,
    "reversal": Permission.ADJUST_INVENTORY,
}


def _decimal(value: str, label: str, *, allow_zero: bool = False) -> Decimal:
    try:
        result = Decimal(value.strip().replace(",", "."))
    except (InvalidOperation, AttributeError) as exc:
        raise ValidationError(f"Indique {label} con un número válido.") from exc
    if not result.is_finite() or result < 0 or (result == 0 and not allow_zero):
        expectation = "no negativo" if allow_zero else "mayor que cero"
        raise ValidationError(f"{label.capitalize()} debe ser {expectation}.")
    if result > Decimal("999999999999"):
        raise ValidationError(f"{label.capitalize()} supera el máximo permitido.")
    return result


def _money_text(value: Decimal) -> str:
    return format(value.quantize(Decimal("0.000001"), rounding=ROUND_HALF_UP), "f")


class InventoryOperationsService:
    """Casos de uso de almacenes, kardex, costos, aprobaciones y conteos."""

    def __init__(
        self,
        connection: sqlite3.Connection,
        uow: UnitOfWorkPort,
        clock: ClockPort,
        audit: AuditLogPort,
    ) -> None:
        self._conn = connection
        self._uow = uow
        self._clock = clock
        self._audit = audit

    @staticmethod
    def _require(actor: User, permission: Permission) -> None:
        if not actor.has_permission(permission):
            raise AuthorizationError("No cuenta con permisos para esta operación.")

    def list_warehouses(self, actor: User) -> Sequence[sqlite3.Row]:
        self._require(actor, Permission.VIEW_INVENTORY)
        return self._conn.execute(
            "SELECT * FROM inventory_warehouse ORDER BY is_default DESC, name COLLATE NOCASE"
        ).fetchall()

    def create_warehouse(self, actor: User, code: str, name: str, address: str = "") -> int:
        self._require(actor, Permission.MANAGE_INVENTORY)
        clean_code = code.strip().upper()
        clean_name = " ".join(name.split())
        if not clean_code or len(clean_code) > 32 or not clean_name or len(clean_name) > 120:
            raise ValidationError("Indique un código y nombre de almacén válidos.")
        now = self._clock.now_utc().isoformat()
        try:
            with self._uow.transaction(immediate=True):
                cursor = self._conn.execute(
                    """INSERT INTO inventory_warehouse
                       (code, name, address, created_at_utc, created_by_user_id)
                       VALUES (?, ?, ?, ?, ?)""",
                    (clean_code, clean_name, address.strip()[:240], now, actor.id),
                )
                assert cursor.lastrowid is not None
                warehouse_id = int(cursor.lastrowid)
                products = self._conn.execute(
                    "SELECT id FROM inventory_product WHERE active = 1 ORDER BY id"
                ).fetchall()
                for product in products:
                    self._conn.execute(
                        """INSERT INTO inventory_stock
                           (product_id, warehouse_id, quantity_milli, updated_at_utc)
                           VALUES (?, ?, 0, ?)""",
                        (int(product["id"]), warehouse_id, now),
                    )
                self._audit.record(
                    "inventory_warehouse_created",
                    actor.id,
                    {
                        "warehouse_id": warehouse_id,
                        "before": None,
                        "after": {
                            "code": clean_code,
                            "name": clean_name,
                            "address": address.strip(),
                        },
                    },
                )
                return warehouse_id
        except sqlite3.IntegrityError as exc:
            raise ConflictError("Ya existe un almacén con ese código.") from exc

    def set_allow_negative_stock(self, actor: User, enabled: bool) -> None:
        self._require(actor, Permission.APPROVE_INVENTORY_ADJUSTMENTS)
        if enabled:
            raise ValidationError(
                "El esquema legado exige existencias no negativas. "
                "No se puede habilitar stock negativo sin una migración de reconstrucción."
            )
        with self._uow.transaction(immediate=True):
            self._conn.execute(
                """INSERT INTO app_meta(key, value)
                   VALUES ('inventory_allow_negative_stock', '0')
                   ON CONFLICT(key) DO UPDATE SET value = '0'"""
            )
            self._audit.record(
                "inventory_negative_stock_policy_changed",
                actor.id,
                {"before": "unknown", "after": "0"},
            )

    def _negative_stock_enabled(self) -> bool:
        # inventory_product.stock_milli has a legacy CHECK >= 0; fail closed.
        return False

    def _stock(self, product_id: int, warehouse_id: int) -> sqlite3.Row:
        row = self._conn.execute(
            """SELECT s.*, p.active AS product_active, p.track_lots, p.name AS product_name
               FROM inventory_stock s
               JOIN inventory_product p ON p.id = s.product_id
               WHERE s.product_id = ? AND s.warehouse_id = ?""",
            (product_id, warehouse_id),
        ).fetchone()
        if row is None:
            product = self._conn.execute(
                "SELECT id FROM inventory_product WHERE id = ?", (product_id,)
            ).fetchone()
            if product is None:
                raise NotFoundError("Producto no encontrado.")
            warehouse = self._conn.execute(
                "SELECT id FROM inventory_warehouse WHERE id = ? AND active = 1",
                (warehouse_id,),
            ).fetchone()
            if warehouse is None:
                raise NotFoundError("Almacén no encontrado o inactivo.")
            self._conn.execute(
                """INSERT INTO inventory_stock
                   (product_id, warehouse_id, quantity_milli, updated_at_utc)
                   VALUES (?, ?, 0, ?)""",
                (product_id, warehouse_id, self._clock.now_utc().isoformat()),
            )
            row = self._conn.execute(
                """SELECT s.*, p.active AS product_active, p.track_lots, p.name AS product_name
                   FROM inventory_stock s JOIN inventory_product p ON p.id = s.product_id
                   WHERE s.product_id = ? AND s.warehouse_id = ?""",
                (product_id, warehouse_id),
            ).fetchone()
        assert row is not None
        return cast(sqlite3.Row, row)

    def _lot_id(
        self,
        product_id: int,
        warehouse_id: int,
        lot_number: str | None,
        expiry_date: str | None,
    ) -> int | None:
        if not lot_number:
            return None
        clean_lot = lot_number.strip()
        if not clean_lot or len(clean_lot) > 80:
            raise ValidationError("El número de lote no es válido.")
        if expiry_date:
            try:
                from datetime import date

                date.fromisoformat(expiry_date)
            except ValueError as exc:
                raise ValidationError("La fecha de vencimiento debe usar AAAA-MM-DD.") from exc
        now = self._clock.now_utc().isoformat()
        self._conn.execute(
            """INSERT INTO inventory_lot
               (product_id, warehouse_id, lot_number, expiry_date, created_at_utc)
               VALUES (?, ?, ?, ?, ?)
               ON CONFLICT(product_id, warehouse_id, lot_number)
               DO UPDATE SET expiry_date = COALESCE(
                   excluded.expiry_date, inventory_lot.expiry_date
               )""",
            (product_id, warehouse_id, clean_lot, expiry_date or None, now),
        )
        row = self._conn.execute(
            """SELECT id FROM inventory_lot
               WHERE product_id = ? AND warehouse_id = ? AND lot_number = ? COLLATE NOCASE""",
            (product_id, warehouse_id, clean_lot),
        ).fetchone()
        assert row is not None
        return int(row["id"])

    def _cost_in_usd_micros(
        self, amount: str | None, currency: str, exchange_rate: str
    ) -> tuple[str | None, str, int | None]:
        clean_currency = currency.strip().upper()
        if clean_currency not in {"USD", "VES"}:
            raise ValidationError("La moneda del costo debe ser USD o VES.")
        rate = _decimal(exchange_rate, "tasa de cambio")
        if clean_currency == "USD" and rate != Decimal("1"):
            raise ValidationError("Para costos USD la tasa de cambio debe ser 1.")
        if amount is None or not amount.strip():
            return None, clean_currency, None
        source_amount = _decimal(amount, "costo unitario", allow_zero=True)
        usd_amount = source_amount if clean_currency == "USD" else source_amount / rate
        rounded_micros = (usd_amount * Decimal(1_000_000)).quantize(
            Decimal("1"), rounding=ROUND_HALF_UP
        )
        micros = int(rounded_micros)
        return _money_text(source_amount), clean_currency, micros

    def _post_in_transaction(
        self,
        actor: User | None,
        *,
        product_id: int,
        warehouse_id: int,
        movement_type: str,
        quantity_milli: int,
        reason: str,
        idempotency_key: str,
        currency: str = "USD",
        exchange_rate: str = "1",
        unit_cost_amount: str | None = None,
        reference_document: str = "",
        lot_id: int | None = None,
        reversal_of_id: int | None = None,
        transfer_id: int | None = None,
        unit_cost_usd_micros_override: int | None = None,
        entered_quantity_milli: int | None = None,
        unit_conversion_id: int | None = None,
        allow_inactive: bool = False,
    ) -> int:
        stock = self._stock(product_id, warehouse_id)
        if not allow_inactive and not bool(stock["product_active"]):
            raise ValidationError("No se pueden mover existencias de un producto inactivo.")
        if quantity_milli <= 0:
            raise ValidationError("La cantidad debe ser mayor que cero.")
        clean_reason = " ".join(reason.split())
        if not clean_reason or len(clean_reason) > 240:
            raise ValidationError("El motivo es obligatorio (máximo 240 caracteres).")
        before = int(stock["quantity_milli"])
        average_before = int(stock["average_cost_usd_micros"])
        source_amount, clean_currency, cost_micros = self._cost_in_usd_micros(
            unit_cost_amount, currency, exchange_rate
        )
        if unit_cost_usd_micros_override is not None:
            if unit_cost_usd_micros_override < 0:
                raise ValidationError("El costo transferido no es válido.")
            cost_micros = unit_cost_usd_micros_override
            source_amount = None
        if movement_type == "purchase_in" and cost_micros is None:
            raise ValidationError("La recepción por compra requiere costo unitario y tasa.")
        if cost_micros is None:
            cost_micros = average_before
            source_amount = None
        normalized_rate = _money_text(_decimal(exchange_rate, "tasa"))
        previous = self._conn.execute(
            """SELECT id, product_id, warehouse_id, movement_type, quantity_milli,
                      actor_user_id, reason, source_cost_amount, currency, exchange_rate,
                      reference_document, entered_quantity_milli, unit_conversion_id
               FROM inventory_ledger WHERE idempotency_key = ?""",
            (idempotency_key,),
        ).fetchone()
        if previous is not None:
            if (
                int(previous["product_id"]) == product_id
                and int(previous["warehouse_id"]) == warehouse_id
                and str(previous["movement_type"]) == movement_type
                and int(previous["quantity_milli"]) == quantity_milli
                and (actor is None or previous["actor_user_id"] == actor.id)
                and str(previous["reason"]) == clean_reason
                and previous["source_cost_amount"] == source_amount
                and previous["currency"] == clean_currency
                and previous["exchange_rate"] == normalized_rate
                and str(previous["reference_document"]) == reference_document.strip()[:120]
                and int(previous["entered_quantity_milli"])
                == (
                    entered_quantity_milli if entered_quantity_milli is not None else quantity_milli
                )
                and previous["unit_conversion_id"] == unit_conversion_id
            ):
                return int(previous["id"])
            raise ConflictError("La clave de idempotencia ya fue utilizada por otra operación.")

        if movement_type in POSITIVE_MOVEMENTS:
            delta = quantity_milli
        elif movement_type in NEGATIVE_MOVEMENTS:
            delta = -quantity_milli
        elif movement_type == "reversal":
            raise ValidationError("Los reversos deben generarse desde el movimiento original.")
        else:
            raise ValidationError("Tipo de movimiento no reconocido.")

        after = before + delta
        if after < 0 and not self._negative_stock_enabled():
            raise ValidationError("La operación supera las existencias disponibles.")
        if lot_id is not None:
            lot = self._conn.execute(
                "SELECT id FROM inventory_lot WHERE id = ? AND product_id = ? AND warehouse_id = ?",
                (lot_id, product_id, warehouse_id),
            ).fetchone()
            if lot is None:
                raise ValidationError("El lote no corresponde al producto y almacén seleccionados.")

            if delta < 0:
                lot_stock = self._conn.execute(
                    "SELECT quantity_milli FROM inventory_stock_lot WHERE lot_id = ?",
                    (lot_id,),
                ).fetchone()
                if lot_stock is None or int(lot_stock["quantity_milli"]) < quantity_milli:
                    raise ValidationError("El lote no tiene existencias suficientes.")

        if movement_type == "purchase_in" and cost_micros is None:
            raise ValidationError("La recepción por compra requiere costo unitario y tasa.")
        if movement_type in POSITIVE_MOVEMENTS and after > 0:
            if before <= 0 or average_before == 0:
                average_after = cost_micros
            else:
                total = before * average_before + quantity_milli * cost_micros
                average_after = int(
                    (Decimal(total) / Decimal(after)).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
                )
        else:
            average_after = average_before

        now = self._clock.now_utc().isoformat()
        cursor = self._conn.execute(
            """INSERT INTO inventory_ledger (
                product_id, warehouse_id, lot_id, movement_type, quantity_milli,
                entered_quantity_milli, unit_conversion_id, delta_milli,
                stock_before_milli, stock_after_milli, source_cost_amount, currency,
                exchange_rate, unit_cost_usd_micros, cost_method, reason, reference_document,
                idempotency_key, reversal_of_id, transfer_id, actor_user_id, created_at_utc
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'WAC', ?, ?, ?, ?, ?, ?, ?)""",
            (
                product_id,
                warehouse_id,
                lot_id,
                movement_type,
                quantity_milli,
                entered_quantity_milli if entered_quantity_milli is not None else quantity_milli,
                unit_conversion_id,
                delta,
                before,
                after,
                source_amount,
                clean_currency,
                normalized_rate,
                cost_micros,
                clean_reason,
                reference_document.strip()[:120],
                idempotency_key,
                reversal_of_id,
                transfer_id,
                actor.id if actor else None,
                now,
            ),
        )
        assert cursor.lastrowid is not None
        movement_id = int(cursor.lastrowid)
        self._conn.execute(
            """UPDATE inventory_stock
               SET quantity_milli = ?, average_cost_usd_micros = ?,
                   version = version + 1, updated_at_utc = ?
               WHERE product_id = ? AND warehouse_id = ?""",
            (after, average_after, now, product_id, warehouse_id),
        )
        if lot_id is not None:
            self._conn.execute(
                """INSERT INTO inventory_stock_lot
                   (lot_id, product_id, warehouse_id, quantity_milli, updated_at_utc)
                   VALUES (?, ?, ?, ?, ?)
                   ON CONFLICT(lot_id) DO UPDATE SET
                       quantity_milli = (
                           inventory_stock_lot.quantity_milli + excluded.quantity_milli
                       ),
                       updated_at_utc = excluded.updated_at_utc""",
                (lot_id, product_id, warehouse_id, delta, now),
            )
        self._audit.record(
            "inventory_ledger_posted",
            actor.id if actor else None,
            {
                "movement_id": movement_id,
                "product_id": product_id,
                "warehouse_id": warehouse_id,
                "type": movement_type,
                "before": {"quantity_milli": before, "average_cost_usd_micros": average_before},
                "after": {"quantity_milli": after, "average_cost_usd_micros": average_after},
                "reason": clean_reason,
                "reference_document": reference_document.strip()[:120],
            },
        )
        return movement_id

    def list_unit_conversions(self, actor: User, product_id: int) -> Sequence[sqlite3.Row]:
        self._require(actor, Permission.VIEW_INVENTORY)
        return self._conn.execute(
            """SELECT * FROM inventory_unit_conversion
               WHERE product_id = ? ORDER BY active DESC, unit_name COLLATE NOCASE""",
            (product_id,),
        ).fetchall()

    def create_unit_conversion(
        self,
        actor: User,
        product_id: int,
        unit_name: str,
        base_quantity: str,
        barcode: str = "",
    ) -> int:
        self._require(actor, Permission.EDIT_INVENTORY_PRODUCTS)
        clean_name = " ".join(unit_name.split())
        factor_milli = quantity_to_milli(base_quantity)
        clean_barcode = barcode.strip() or None
        if not clean_name or len(clean_name) > 40:
            raise ValidationError("El nombre de la unidad debe tener entre 1 y 40 caracteres.")
        with self._uow.transaction(immediate=True):
            if (
                self._conn.execute(
                    "SELECT 1 FROM inventory_product WHERE id = ?", (product_id,)
                ).fetchone()
                is None
            ):
                raise NotFoundError("Producto no encontrado.")
            try:
                cursor = self._conn.execute(
                    """INSERT INTO inventory_unit_conversion
                       (product_id, unit_name, base_quantity_milli, barcode)
                       VALUES (?, ?, ?, ?)""",
                    (product_id, clean_name, factor_milli, clean_barcode),
                )
            except sqlite3.IntegrityError as exc:
                raise ConflictError("Ya existe esa conversión o código de barras.") from exc
            assert cursor.lastrowid is not None
            conversion_id = int(cursor.lastrowid)
            self._audit.record(
                "inventory_unit_conversion_created",
                actor.id,
                {
                    "product_id": product_id,
                    "conversion_id": conversion_id,
                    "before": None,
                    "after": {
                        "unit_name": clean_name,
                        "base_quantity_milli": factor_milli,
                        "barcode": clean_barcode,
                    },
                },
            )
            return conversion_id

    def post_movement(
        self,
        actor: User,
        *,
        product_id: int,
        warehouse_id: int,
        movement_type: str,
        quantity: str,
        reason: str,
        idempotency_key: str,
        unit_conversion_id: int | None = None,
        currency: str = "USD",
        exchange_rate: str = "1",
        unit_cost_amount: str | None = None,
        reference_document: str = "",
        lot_number: str | None = None,
        expiry_date: str | None = None,
    ) -> int:
        permission = MOVEMENT_PERMISSION.get(movement_type)
        if permission is None:
            raise ValidationError("Tipo de movimiento no reconocido.")
        self._require(actor, permission)
        entered_quantity = quantity_to_milli(quantity)
        qty = entered_quantity
        if unit_conversion_id is not None:
            conversion = self._conn.execute(
                """SELECT base_quantity_milli FROM inventory_unit_conversion
                   WHERE id = ? AND product_id = ? AND active = 1""",
                (unit_conversion_id, product_id),
            ).fetchone()
            if conversion is None:
                raise ValidationError("La conversión no corresponde al producto o está inactiva.")
            factor_milli = int(conversion["base_quantity_milli"])
            converted_numerator = entered_quantity * factor_milli
            if converted_numerator % 1000:
                raise ValidationError(
                    "La conversión produce una fracción menor que la unidad base."
                )
            qty = converted_numerator // 1000
            if unit_cost_amount is not None and unit_cost_amount.strip():
                factor = Decimal(factor_milli) / Decimal(1000)
                entered_unit_cost = _decimal(unit_cost_amount, "costo unitario", allow_zero=True)
                unit_cost_amount = _money_text(entered_unit_cost / factor)
        key = idempotency_key.strip()
        if not key or len(key) > 64:
            raise ValidationError("Clave de idempotencia inválida.")
        with self._uow.transaction(immediate=True):
            stock = self._stock(product_id, warehouse_id)
            lot_id = self._lot_id(product_id, warehouse_id, lot_number, expiry_date)
            if bool(stock["track_lots"]) and lot_id is None:
                raise ValidationError("Este producto requiere número de lote.")
            return self._post_in_transaction(
                actor,
                product_id=product_id,
                warehouse_id=warehouse_id,
                movement_type=movement_type,
                quantity_milli=qty,
                reason=reason,
                idempotency_key=key,
                currency=currency,
                exchange_rate=exchange_rate,
                unit_cost_amount=unit_cost_amount,
                reference_document=reference_document,
                lot_id=lot_id,
                entered_quantity_milli=entered_quantity,
                unit_conversion_id=unit_conversion_id,
            )

    def reverse_movement(
        self, actor: User, movement_id: int, reason: str, idempotency_key: str
    ) -> int:
        self._require(actor, Permission.ADJUST_INVENTORY)
        clean_reason = " ".join(reason.split())
        if not clean_reason:
            raise ValidationError("Indique el motivo del reverso.")
        key = idempotency_key.strip() or str(uuid.uuid4())
        if len(key) > 64:
            raise ValidationError("Clave de idempotencia del reverso inválida.")
        with self._uow.transaction(immediate=True):
            previous = self._conn.execute(
                """SELECT id, reversal_of_id, actor_user_id
                   FROM inventory_ledger WHERE idempotency_key = ?""",
                (key,),
            ).fetchone()
            if previous is not None:
                if (
                    int(previous["reversal_of_id"] or 0) == movement_id
                    and int(previous["actor_user_id"] or 0) == actor.id
                ):
                    return int(previous["id"])
                raise ConflictError("La clave de idempotencia ya fue utilizada.")
            original = self._conn.execute(
                "SELECT * FROM inventory_ledger WHERE id = ?", (movement_id,)
            ).fetchone()
            if original is None:
                raise NotFoundError("Movimiento no encontrado.")
            if (
                original["reversal_of_id"] is not None
                or str(original["movement_type"]) == "reversal"
            ):
                raise ValidationError("No se puede revertir un movimiento de reverso.")
            if original["transfer_id"] is not None:
                raise ValidationError(
                    "Corrija una transferencia mediante el flujo de transferencia."
                )
            if self._conn.execute(
                "SELECT 1 FROM inventory_ledger WHERE reversal_of_id = ?", (movement_id,)
            ).fetchone():
                raise ConflictError("Este movimiento ya tiene un reverso.")
            original_delta = int(original["delta_milli"])
            stock = self._stock(int(original["product_id"]), int(original["warehouse_id"]))
            before = int(stock["quantity_milli"])
            after = before - original_delta
            if after < 0 and not self._negative_stock_enabled():
                raise ValidationError("El reverso dejaría existencias negativas.")
            original_cost = int(original["unit_cost_usd_micros"] or 0)
            current_avg = int(stock["average_cost_usd_micros"])
            if str(original["cost_method"]) == "LEGACY":
                average_after = current_avg
            elif original_delta > 0 and after > 0:
                adjusted_total = (
                    before * current_avg - int(original["quantity_milli"]) * original_cost
                )
                average_after = max(
                    0,
                    int(
                        (Decimal(adjusted_total) / Decimal(after)).quantize(
                            Decimal("1"), rounding=ROUND_HALF_UP
                        )
                    ),
                )
            elif original_delta < 0 and after > 0:
                adjusted_total = (
                    before * current_avg + int(original["quantity_milli"]) * original_cost
                )
                average_after = int(
                    (Decimal(adjusted_total) / Decimal(after)).quantize(
                        Decimal("1"), rounding=ROUND_HALF_UP
                    )
                )
            else:
                average_after = current_avg
            now = self._clock.now_utc().isoformat()
            if original["lot_id"] is not None and original_delta > 0:
                lot_stock = self._conn.execute(
                    "SELECT quantity_milli FROM inventory_stock_lot WHERE lot_id = ?",
                    (int(original["lot_id"]),),
                ).fetchone()
                if lot_stock is None or int(lot_stock["quantity_milli"]) < int(
                    original["quantity_milli"]
                ):
                    raise ValidationError(
                        "No se puede revertir: el lote ya no tiene unidades suficientes."
                    )
            cursor = self._conn.execute(
                """INSERT INTO inventory_ledger (
                    product_id, warehouse_id, lot_id, movement_type, quantity_milli,
                    entered_quantity_milli, unit_conversion_id, delta_milli,
                    stock_before_milli, stock_after_milli, source_cost_amount, currency,
                    exchange_rate, unit_cost_usd_micros, cost_method, reason, reference_document,
                    idempotency_key, reversal_of_id, actor_user_id, created_at_utc
                ) VALUES (
                    ?, ?, ?, 'reversal', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'WAC', ?, ?, ?, ?, ?, ?
                )""",
                (
                    int(original["product_id"]),
                    int(original["warehouse_id"]),
                    original["lot_id"],
                    int(original["quantity_milli"]),
                    int(original["entered_quantity_milli"] or original["quantity_milli"]),
                    original["unit_conversion_id"],
                    -original_delta,
                    before,
                    after,
                    original["source_cost_amount"],
                    original["currency"],
                    original["exchange_rate"],
                    original_cost,
                    clean_reason,
                    f"Reverso de #{movement_id}",
                    key,
                    movement_id,
                    actor.id,
                    now,
                ),
            )
            assert cursor.lastrowid is not None
            self._conn.execute(
                """UPDATE inventory_stock
                   SET quantity_milli = ?, average_cost_usd_micros = ?,
                       version = version + 1, updated_at_utc = ?
                   WHERE product_id = ? AND warehouse_id = ?""",
                (
                    after,
                    average_after,
                    now,
                    int(original["product_id"]),
                    int(original["warehouse_id"]),
                ),
            )
            if original["lot_id"] is not None:
                self._conn.execute(
                    """UPDATE inventory_stock_lot
                       SET quantity_milli = quantity_milli - ?, updated_at_utc = ?
                       WHERE lot_id = ?""",
                    (original_delta, now, int(original["lot_id"])),
                )
            self._audit.record(
                "inventory_movement_reversed",
                actor.id,
                {
                    "original_movement_id": movement_id,
                    "reversal_movement_id": int(cursor.lastrowid),
                    "before": before,
                    "after": after,
                    "reason": clean_reason,
                },
            )
            return int(cursor.lastrowid)

    def request_adjustment(
        self,
        actor: User,
        product_id: int,
        warehouse_id: int,
        counted_quantity: str,
        reason: str,
        idempotency_key: str,
    ) -> int:
        self._require(actor, Permission.ADJUST_INVENTORY)
        requested = quantity_to_milli(counted_quantity, allow_zero=True)
        clean_reason = " ".join(reason.split())
        if not clean_reason:
            raise ValidationError("El motivo del ajuste es obligatorio.")
        key = idempotency_key.strip() or str(uuid.uuid4())
        with self._uow.transaction(immediate=True):
            existing = self._conn.execute(
                """SELECT id, product_id, warehouse_id, requested_quantity_milli,
                          reason, requested_by_user_id
                   FROM inventory_adjustment_request WHERE idempotency_key = ?""",
                (key,),
            ).fetchone()
            if existing is not None:
                if (
                    int(existing["product_id"]) == product_id
                    and int(existing["warehouse_id"]) == warehouse_id
                    and int(existing["requested_quantity_milli"]) == requested
                    and str(existing["reason"]) == clean_reason
                    and int(existing["requested_by_user_id"]) == actor.id
                ):
                    return int(existing["id"])
                raise ConflictError("La clave de idempotencia ya corresponde a otro ajuste.")
            stock = self._stock(product_id, warehouse_id)
            current = int(stock["quantity_milli"])
            now = self._clock.now_utc().isoformat()
            cursor = self._conn.execute(
                """INSERT INTO inventory_adjustment_request (
                    product_id, warehouse_id, current_quantity_milli, requested_quantity_milli,
                    difference_milli, reason, status, idempotency_key,
                    requested_by_user_id, created_at_utc
                ) VALUES (?, ?, ?, ?, ?, ?, 'pending', ?, ?, ?)""",
                (
                    product_id,
                    warehouse_id,
                    current,
                    requested,
                    requested - current,
                    clean_reason,
                    key,
                    actor.id,
                    now,
                ),
            )
            assert cursor.lastrowid is not None
            request_id = int(cursor.lastrowid)
            self._audit.record(
                "inventory_adjustment_requested",
                actor.id,
                {
                    "request_id": request_id,
                    "product_id": product_id,
                    "warehouse_id": warehouse_id,
                    "before": current,
                    "after": requested,
                    "reason": clean_reason,
                },
            )
            return request_id

    def review_adjustment(self, actor: User, request_id: int, approve: bool) -> int | None:
        self._require(actor, Permission.APPROVE_INVENTORY_ADJUSTMENTS)
        with self._uow.transaction(immediate=True):
            request = self._conn.execute(
                "SELECT * FROM inventory_adjustment_request WHERE id = ?", (request_id,)
            ).fetchone()
            if request is None:
                raise NotFoundError("Solicitud de ajuste no encontrada.")
            if str(request["status"]) != "pending":
                raise ConflictError("La solicitud ya fue revisada.")
            now = self._clock.now_utc().isoformat()
            if not approve:
                self._conn.execute(
                    """UPDATE inventory_adjustment_request
                       SET status = 'rejected', reviewed_by_user_id = ?, reviewed_at_utc = ?
                       WHERE id = ?""",
                    (actor.id, now, request_id),
                )
                self._audit.record(
                    "inventory_adjustment_rejected",
                    actor.id,
                    {"request_id": request_id, "before": "pending", "after": "rejected"},
                )
                return None
            stock = self._stock(int(request["product_id"]), int(request["warehouse_id"]))
            current = int(stock["quantity_milli"])
            if current != int(request["current_quantity_milli"]):
                raise ConflictError("El stock cambió desde el conteo. Solicite un nuevo ajuste.")
            target = int(request["requested_quantity_milli"])
            difference = target - current
            if difference == 0:
                raise ValidationError("El ajuste ya no produce diferencias.")
            movement_id = self._post_in_transaction(
                actor,
                product_id=int(request["product_id"]),
                warehouse_id=int(request["warehouse_id"]),
                movement_type="positive_adjustment" if difference > 0 else "negative_adjustment",
                quantity_milli=abs(difference),
                reason=str(request["reason"]),
                idempotency_key=f"adjustment-approved-{request_id}",
            )
            self._conn.execute(
                """UPDATE inventory_adjustment_request
                   SET status = 'approved', reviewed_by_user_id = ?, reviewed_at_utc = ?
                   WHERE id = ?""",
                (actor.id, now, request_id),
            )
            self._audit.record(
                "inventory_adjustment_approved",
                actor.id,
                {
                    "request_id": request_id,
                    "movement_id": movement_id,
                    "before": current,
                    "after": target,
                },
            )
            return movement_id

    def list_suppliers(self, actor: User) -> Sequence[sqlite3.Row]:
        self._require(actor, Permission.VIEW_INVENTORY)
        return self._conn.execute(
            "SELECT * FROM inventory_supplier WHERE active = 1 ORDER BY name COLLATE NOCASE"
        ).fetchall()

    def create_supplier(
        self,
        actor: User,
        name: str,
        *,
        code: str = "",
        tax_id: str = "",
        phone: str = "",
        email: str = "",
        address: str = "",
        notes: str = "",
    ) -> int:
        self._require(actor, Permission.MANAGE_INVENTORY)
        clean_name = " ".join(name.split())
        clean_code = code.strip().upper() or None
        clean_email = email.strip().lower()
        if not clean_name or len(clean_name) > 160:
            raise ValidationError("El nombre del proveedor es obligatorio (máximo 160 caracteres).")
        if clean_code and len(clean_code) > 32:
            raise ValidationError("El código del proveedor no puede superar 32 caracteres.")
        if clean_email and ("@" not in clean_email or len(clean_email) > 160):
            raise ValidationError("El correo del proveedor no es válido.")
        now = self._clock.now_utc().isoformat()
        try:
            with self._uow.transaction(immediate=True):
                cursor = self._conn.execute(
                    """INSERT INTO inventory_supplier
                       (code, name, tax_id, phone, email, address, notes,
                        created_at_utc, updated_at_utc)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (
                        clean_code,
                        clean_name,
                        tax_id.strip()[:40],
                        phone.strip()[:40],
                        clean_email,
                        address.strip()[:240],
                        notes.strip()[:500],
                        now,
                        now,
                    ),
                )
                assert cursor.lastrowid is not None
                supplier_id = int(cursor.lastrowid)
                self._audit.record(
                    "inventory_supplier_created",
                    actor.id,
                    {
                        "supplier_id": supplier_id,
                        "before": None,
                        "after": {"code": clean_code, "name": clean_name, "tax_id": tax_id.strip()},
                    },
                )
                return supplier_id
        except sqlite3.IntegrityError as exc:
            raise ConflictError("Ya existe un proveedor con ese código.") from exc

    def link_product_supplier(
        self,
        actor: User,
        product_id: int,
        supplier_id: int,
        *,
        supplier_sku: str = "",
        lead_time_days: int = 0,
        preferred: bool = False,
    ) -> None:
        self._require(actor, Permission.EDIT_INVENTORY_PRODUCTS)
        if lead_time_days < 0 or lead_time_days > 365:
            raise ValidationError("El tiempo de entrega debe estar entre 0 y 365 días.")
        with self._uow.transaction(immediate=True):
            if (
                self._conn.execute(
                    "SELECT 1 FROM inventory_product WHERE id = ?", (product_id,)
                ).fetchone()
                is None
            ):
                raise NotFoundError("Producto no encontrado.")
            if (
                self._conn.execute(
                    "SELECT 1 FROM inventory_supplier WHERE id = ? AND active = 1", (supplier_id,)
                ).fetchone()
                is None
            ):
                raise NotFoundError("Proveedor no encontrado o inactivo.")
            previous = self._conn.execute(
                """SELECT supplier_sku, lead_time_days, is_preferred
                   FROM inventory_product_supplier WHERE product_id = ? AND supplier_id = ?""",
                (product_id, supplier_id),
            ).fetchone()
            self._conn.execute(
                """INSERT INTO inventory_product_supplier
                   (product_id, supplier_id, supplier_sku, lead_time_days, is_preferred)
                   VALUES (?, ?, ?, ?, ?)
                   ON CONFLICT(product_id, supplier_id) DO UPDATE SET
                       supplier_sku = excluded.supplier_sku,
                       lead_time_days = excluded.lead_time_days,
                       is_preferred = excluded.is_preferred""",
                (
                    product_id,
                    supplier_id,
                    supplier_sku.strip()[:64],
                    lead_time_days,
                    int(preferred),
                ),
            )
            self._audit.record(
                "inventory_product_supplier_changed",
                actor.id,
                {
                    "product_id": product_id,
                    "supplier_id": supplier_id,
                    "before": dict(previous) if previous is not None else None,
                    "after": {
                        "supplier_sku": supplier_sku.strip()[:64],
                        "lead_time_days": lead_time_days,
                        "is_preferred": preferred,
                    },
                },
            )

    def list_purchase_orders(self, actor: User) -> Sequence[sqlite3.Row]:
        self._require(actor, Permission.VIEW_INVENTORY)
        return self._conn.execute(
            """SELECT o.*, s.name AS supplier_name, w.name AS warehouse_name,
                      COUNT(l.id) AS line_count,
                      SUM(
                          l.ordered_quantity_milli - l.received_quantity_milli
                      ) AS pending_quantity_milli
               FROM inventory_purchase_order o
               JOIN inventory_supplier s ON s.id = o.supplier_id
               JOIN inventory_warehouse w ON w.id = o.warehouse_id
               LEFT JOIN inventory_purchase_order_line l ON l.purchase_order_id = o.id
               WHERE o.status NOT IN ('closed', 'cancelled')
               GROUP BY o.id ORDER BY o.created_at_utc DESC LIMIT 100"""
        ).fetchall()

    def create_purchase_order(
        self,
        actor: User,
        supplier_id: int,
        warehouse_id: int,
        currency: str,
        exchange_rate: str,
        items: Sequence[tuple[int, str, str]],
        *,
        document_reference: str = "",
        notes: str = "",
        idempotency_key: str,
    ) -> int:
        self._require(actor, Permission.REGISTER_INVENTORY_ENTRY)
        clean_currency = currency.strip().upper()
        rate = _decimal(exchange_rate, "tasa de cambio")
        if clean_currency not in {"USD", "VES"}:
            raise ValidationError("Seleccione USD o Bs como moneda de compra.")
        if clean_currency == "USD" and rate != Decimal("1"):
            raise ValidationError("Para compras en USD la tasa debe ser 1.")
        key = idempotency_key.strip()
        if not key or len(key) > 64:
            raise ValidationError("Clave de idempotencia de orden inválida.")
        if not items or len({item[0] for item in items}) != len(items):
            raise ValidationError("La orden requiere productos únicos.")
        parsed: list[tuple[int, int, str]] = []
        for product_id, quantity, unit_cost in items:
            qty = quantity_to_milli(quantity)
            cost = _decimal(unit_cost, "costo unitario", allow_zero=True)
            parsed.append((product_id, qty, _money_text(cost)))
        now = self._clock.now_utc().isoformat()
        order_number = f"OC-{now[:10].replace('-', '')}-{uuid.uuid4().hex[:6].upper()}"
        with self._uow.transaction(immediate=True):
            previous = self._conn.execute(
                """SELECT id, supplier_id, warehouse_id, currency, exchange_rate,
                          created_by_user_id FROM inventory_purchase_order
                   WHERE idempotency_key = ?""",
                (key,),
            ).fetchone()
            if previous is not None:
                previous_lines = self._conn.execute(
                    """SELECT product_id, ordered_quantity_milli, unit_cost_amount
                       FROM inventory_purchase_order_line
                       WHERE purchase_order_id = ? ORDER BY product_id""",
                    (int(previous["id"]),),
                ).fetchall()
                if (
                    int(previous["supplier_id"]) == supplier_id
                    and int(previous["warehouse_id"]) == warehouse_id
                    and str(previous["currency"]) == clean_currency
                    and str(previous["exchange_rate"]) == _money_text(rate)
                    and int(previous["created_by_user_id"]) == actor.id
                    and [
                        (
                            int(line["product_id"]),
                            int(line["ordered_quantity_milli"]),
                            str(line["unit_cost_amount"]),
                        )
                        for line in previous_lines
                    ]
                    == sorted(parsed)
                ):
                    return int(previous["id"])
                raise ConflictError("La clave de idempotencia ya corresponde a otra orden.")
            if (
                self._conn.execute(
                    "SELECT 1 FROM inventory_supplier WHERE id = ? AND active = 1", (supplier_id,)
                ).fetchone()
                is None
            ):
                raise NotFoundError("Proveedor no encontrado o inactivo.")
            if (
                self._conn.execute(
                    "SELECT 1 FROM inventory_warehouse WHERE id = ? AND active = 1", (warehouse_id,)
                ).fetchone()
                is None
            ):
                raise NotFoundError("Almacén no encontrado o inactivo.")
            cursor = self._conn.execute(
                """INSERT INTO inventory_purchase_order (
                    order_number, supplier_id, warehouse_id, idempotency_key, status,
                    currency, exchange_rate, document_reference, notes,
                    created_by_user_id, created_at_utc, updated_at_utc
                ) VALUES (?, ?, ?, ?, 'draft', ?, ?, ?, ?, ?, ?, ?)""",
                (
                    order_number,
                    supplier_id,
                    warehouse_id,
                    key,
                    clean_currency,
                    _money_text(rate),
                    document_reference.strip()[:120],
                    notes.strip()[:500],
                    actor.id,
                    now,
                    now,
                ),
            )
            assert cursor.lastrowid is not None
            order_id = int(cursor.lastrowid)
            for product_id, quantity, unit_cost in parsed:
                self._conn.execute(
                    """INSERT INTO inventory_purchase_order_line
                       (purchase_order_id, product_id, ordered_quantity_milli, unit_cost_amount)
                       VALUES (?, ?, ?, ?)""",
                    (order_id, product_id, quantity, unit_cost),
                )
            self._audit.record(
                "inventory_purchase_order_created",
                actor.id,
                {
                    "order_id": order_id,
                    "before": None,
                    "after": {
                        "number": order_number,
                        "supplier_id": supplier_id,
                        "warehouse_id": warehouse_id,
                        "currency": clean_currency,
                        "exchange_rate": _money_text(rate),
                        "lines": len(parsed),
                        "status": "draft",
                    },
                },
            )
            return order_id

    def send_purchase_order(self, actor: User, order_id: int) -> None:
        self._require(actor, Permission.REGISTER_INVENTORY_ENTRY)
        with self._uow.transaction(immediate=True):
            order = self._conn.execute(
                "SELECT status FROM inventory_purchase_order WHERE id = ?", (order_id,)
            ).fetchone()
            if order is None:
                raise NotFoundError("Orden de compra no encontrada.")
            if str(order["status"]) in {"sent", "partially_received", "received"}:
                return
            if str(order["status"]) != "draft":
                raise ConflictError("La orden no se puede enviar en su estado actual.")
            line_count = int(
                self._conn.execute(
                    """SELECT COUNT(*) AS total FROM inventory_purchase_order_line
                       WHERE purchase_order_id = ?""",
                    (order_id,),
                ).fetchone()["total"]
            )
            if line_count == 0:
                raise ValidationError("Agregue productos antes de enviar la orden.")
            now = self._clock.now_utc().isoformat()
            self._conn.execute(
                """UPDATE inventory_purchase_order
                   SET status = 'sent', updated_at_utc = ? WHERE id = ?""",
                (now, order_id),
            )
            self._audit.record(
                "inventory_purchase_order_sent",
                actor.id,
                {"order_id": order_id, "before": "draft", "after": "sent"},
            )

    def receive_purchase_order(
        self,
        actor: User,
        order_id: int,
        received_lines: Sequence[tuple[int, str, str, str]],
        idempotency_key: str,
    ) -> int:
        self._require(actor, Permission.REGISTER_INVENTORY_ENTRY)
        key = idempotency_key.strip()
        if not key or len(key) > 64:
            raise ValidationError("Clave de idempotencia de recepción inválida.")
        if len({line[0] for line in received_lines}) != len(received_lines) or not received_lines:
            raise ValidationError("Seleccione al menos una línea y no repita productos.")
        parsed = [
            (line_id, quantity_to_milli(quantity), lot.strip(), expiry.strip())
            for line_id, quantity, lot, expiry in received_lines
        ]
        now = self._clock.now_utc().isoformat()
        with self._uow.transaction(immediate=True):
            previous = self._conn.execute(
                """SELECT id, purchase_order_id, received_by_user_id
                   FROM inventory_purchase_receipt WHERE idempotency_key = ?""",
                (key,),
            ).fetchone()
            if previous is not None:
                previous_lines = self._conn.execute(
                    """SELECT purchase_order_line_id, received_quantity_milli,
                              lot_number, expiry_date
                       FROM inventory_purchase_receipt_line WHERE receipt_id = ?
                       ORDER BY purchase_order_line_id""",
                    (int(previous["id"]),),
                ).fetchall()
                if (
                    int(previous["purchase_order_id"]) == order_id
                    and int(previous["received_by_user_id"]) == actor.id
                    and [
                        (
                            int(line["purchase_order_line_id"]),
                            int(line["received_quantity_milli"]),
                            str(line["lot_number"]),
                            str(line["expiry_date"] or ""),
                        )
                        for line in previous_lines
                    ]
                    == sorted(parsed)
                ):
                    return int(previous["id"])
                raise ConflictError("La clave de idempotencia ya corresponde a otra recepción.")
            order = self._conn.execute(
                "SELECT * FROM inventory_purchase_order WHERE id = ?", (order_id,)
            ).fetchone()
            if order is None:
                raise NotFoundError("Orden de compra no encontrada.")
            if str(order["status"]) not in {"sent", "partially_received"}:
                raise ConflictError("La orden no está disponible para recepción.")
            line_ids = {line[0] for line in parsed}
            placeholders = ",".join("?" for _ in line_ids)
            lines = self._conn.execute(
                f"""SELECT l.*, p.track_lots FROM inventory_purchase_order_line l
                    JOIN inventory_product p ON p.id = l.product_id
                    WHERE l.purchase_order_id = ? AND l.id IN ({placeholders})""",
                (order_id, *sorted(line_ids)),
            ).fetchall()
            if len(lines) != len(parsed):
                raise ValidationError("La recepción incluye líneas ajenas a la orden.")
            receipt_number = f"REC-{now[:10].replace('-', '')}-{uuid.uuid4().hex[:6].upper()}"
            cursor = self._conn.execute(
                """INSERT INTO inventory_purchase_receipt
                   (receipt_number, purchase_order_id, warehouse_id, document_reference,
                    idempotency_key, received_by_user_id, created_at_utc)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (
                    receipt_number,
                    order_id,
                    int(order["warehouse_id"]),
                    str(order["document_reference"]),
                    key,
                    actor.id,
                    now,
                ),
            )
            assert cursor.lastrowid is not None
            receipt_id = int(cursor.lastrowid)
            line_by_id = {int(line["id"]): line for line in lines}
            for line_id, quantity, lot_number, expiry_date in parsed:
                line = line_by_id[line_id]
                remaining = int(line["ordered_quantity_milli"]) - int(
                    line["received_quantity_milli"]
                )
                if quantity <= 0 or quantity > remaining:
                    raise ValidationError("La cantidad recibida supera lo pendiente de la orden.")
                product_id = int(line["product_id"])
                lot_id = self._lot_id(
                    product_id, int(order["warehouse_id"]), lot_number or None, expiry_date or None
                )
                if bool(line["track_lots"]) and lot_id is None:
                    raise ValidationError("Este producto requiere lote y vencimiento.")
                movement_id = self._post_in_transaction(
                    actor,
                    product_id=product_id,
                    warehouse_id=int(order["warehouse_id"]),
                    movement_type="purchase_in",
                    quantity_milli=quantity,
                    reason=f"Recepción {receipt_number}",
                    idempotency_key=f"purchase-receipt-{receipt_id}-{line_id}",
                    currency=str(order["currency"]),
                    exchange_rate=str(order["exchange_rate"]),
                    unit_cost_amount=str(line["unit_cost_amount"]),
                    reference_document=str(order["document_reference"]),
                    lot_id=lot_id,
                )
                self._conn.execute(
                    """UPDATE inventory_purchase_order_line
                       SET received_quantity_milli = received_quantity_milli + ?
                       WHERE id = ?""",
                    (quantity, line_id),
                )
                self._conn.execute(
                    """INSERT INTO inventory_purchase_receipt_line
                       (receipt_id, purchase_order_line_id, received_quantity_milli,
                        movement_id, lot_number, expiry_date)
                       VALUES (?, ?, ?, ?, ?, ?)""",
                    (receipt_id, line_id, quantity, movement_id, lot_number, expiry_date or None),
                )
            pending = int(
                self._conn.execute(
                    """SELECT COUNT(*) AS total FROM inventory_purchase_order_line
                       WHERE purchase_order_id = ?
                         AND received_quantity_milli < ordered_quantity_milli""",
                    (order_id,),
                ).fetchone()["total"]
            )
            new_status = "partially_received" if pending else "received"
            self._conn.execute(
                "UPDATE inventory_purchase_order SET status = ?, updated_at_utc = ? WHERE id = ?",
                (new_status, now, order_id),
            )
            self._audit.record(
                "inventory_purchase_order_received",
                actor.id,
                {
                    "order_id": order_id,
                    "receipt_id": receipt_id,
                    "before": str(order["status"]),
                    "after": new_status,
                    "lines": len(parsed),
                },
            )
            return receipt_id

    def close_purchase_order(self, actor: User, order_id: int) -> None:
        self._require(actor, Permission.REGISTER_INVENTORY_ENTRY)
        with self._uow.transaction(immediate=True):
            order = self._conn.execute(
                "SELECT status FROM inventory_purchase_order WHERE id = ?", (order_id,)
            ).fetchone()
            if order is None:
                raise NotFoundError("Orden de compra no encontrada.")
            if str(order["status"]) == "closed":
                return
            if str(order["status"]) != "received":
                raise ConflictError("Solo se pueden cerrar órdenes recibidas por completo.")
            now = self._clock.now_utc().isoformat()
            self._conn.execute(
                """UPDATE inventory_purchase_order
                   SET status = 'closed', updated_at_utc = ? WHERE id = ?""",
                (now, order_id),
            )
            self._audit.record(
                "inventory_purchase_order_closed",
                actor.id,
                {"order_id": order_id, "before": "received", "after": "closed"},
            )

    def create_transfer(
        self,
        actor: User,
        from_warehouse_id: int,
        to_warehouse_id: int,
        items: Sequence[tuple[int, str]],
        notes: str = "",
        idempotency_key: str | None = None,
    ) -> int:
        self._require(actor, Permission.TRANSFER_INVENTORY)
        if from_warehouse_id == to_warehouse_id or not items:
            raise ValidationError("Seleccione dos almacenes distintos y al menos un producto.")
        parsed = [(product_id, quantity_to_milli(quantity)) for product_id, quantity in items]
        if len({item[0] for item in parsed}) != len(parsed):
            raise ValidationError("No repita productos en una misma transferencia.")
        key = idempotency_key.strip() if idempotency_key else str(uuid.uuid4())
        if not key or len(key) > 64:
            raise ValidationError("Clave de idempotencia de transferencia inválida.")
        now = self._clock.now_utc().isoformat()
        transfer_number = f"TR-{now[:10].replace('-', '')}-{uuid.uuid4().hex[:6].upper()}"
        with self._uow.transaction(immediate=True):
            previous = self._conn.execute(
                """SELECT id, from_warehouse_id, to_warehouse_id, notes, requested_by_user_id
                   FROM inventory_transfer WHERE idempotency_key = ?""",
                (key,),
            ).fetchone()
            if previous is not None:
                same_lines = self._conn.execute(
                    """SELECT product_id, requested_quantity_milli
                       FROM inventory_transfer_line WHERE transfer_id = ? ORDER BY product_id""",
                    (int(previous["id"]),),
                ).fetchall()
                if (
                    int(previous["from_warehouse_id"]) == from_warehouse_id
                    and int(previous["to_warehouse_id"]) == to_warehouse_id
                    and str(previous["notes"]) == notes.strip()[:500]
                    and int(previous["requested_by_user_id"]) == actor.id
                    and [
                        (int(row["product_id"]), int(row["requested_quantity_milli"]))
                        for row in same_lines
                    ]
                    == sorted(parsed)
                ):
                    return int(previous["id"])
                raise ConflictError("La clave de idempotencia ya corresponde a otra transferencia.")
            for warehouse_id in (from_warehouse_id, to_warehouse_id):
                if (
                    self._conn.execute(
                        "SELECT 1 FROM inventory_warehouse WHERE id = ? AND active = 1",
                        (warehouse_id,),
                    ).fetchone()
                    is None
                ):
                    raise NotFoundError("Uno de los almacenes no existe o está inactivo.")
            cursor = self._conn.execute(
                """INSERT INTO inventory_transfer (
                    transfer_number, from_warehouse_id, to_warehouse_id, status, idempotency_key,
                    notes, requested_by_user_id, created_at_utc
                ) VALUES (?, ?, ?, 'requested', ?, ?, ?, ?)""",
                (
                    transfer_number,
                    from_warehouse_id,
                    to_warehouse_id,
                    key,
                    notes.strip()[:500],
                    actor.id,
                    now,
                ),
            )
            assert cursor.lastrowid is not None
            transfer_id = int(cursor.lastrowid)
            for product_id, quantity in parsed:
                self._stock(product_id, from_warehouse_id)
                self._conn.execute(
                    """INSERT INTO inventory_transfer_line
                       (transfer_id, product_id, requested_quantity_milli)
                       VALUES (?, ?, ?)""",
                    (transfer_id, product_id, quantity),
                )
            self._audit.record(
                "inventory_transfer_requested",
                actor.id,
                {
                    "transfer_id": transfer_id,
                    "number": transfer_number,
                    "from": from_warehouse_id,
                    "to": to_warehouse_id,
                    "lines": len(parsed),
                    "status": "requested",
                },
            )
            return transfer_id

    def ship_transfer(self, actor: User, transfer_id: int) -> None:
        self._require(actor, Permission.TRANSFER_INVENTORY)
        with self._uow.transaction(immediate=True):
            transfer = self._conn.execute(
                "SELECT * FROM inventory_transfer WHERE id = ?", (transfer_id,)
            ).fetchone()
            if transfer is None:
                raise NotFoundError("Transferencia no encontrada.")
            if str(transfer["status"]) in {"in_transit", "received"}:
                return
            if str(transfer["status"]) != "requested":
                raise ConflictError("La transferencia no está pendiente de despacho.")
            lines = self._conn.execute(
                "SELECT * FROM inventory_transfer_line WHERE transfer_id = ? ORDER BY id",
                (transfer_id,),
            ).fetchall()
            now = self._clock.now_utc().isoformat()
            for line in lines:
                qty = int(line["requested_quantity_milli"])
                source_stock = self._stock(
                    int(line["product_id"]), int(transfer["from_warehouse_id"])
                )
                carried_cost = int(source_stock["average_cost_usd_micros"])
                self._post_in_transaction(
                    actor,
                    product_id=int(line["product_id"]),
                    warehouse_id=int(transfer["from_warehouse_id"]),
                    movement_type="transfer_out",
                    quantity_milli=qty,
                    reason=f"Transferencia {transfer['transfer_number']}",
                    idempotency_key=f"transfer-out-{transfer_id}-{line['id']}",
                    transfer_id=transfer_id,
                )
                self._conn.execute(
                    """UPDATE inventory_transfer_line
                       SET shipped_quantity_milli = ?, unit_cost_usd_micros = ? WHERE id = ?""",
                    (qty, carried_cost, int(line["id"])),
                )
            self._conn.execute(
                """UPDATE inventory_transfer
                   SET status = 'in_transit', shipped_at_utc = ? WHERE id = ?""",
                (now, transfer_id),
            )
            self._audit.record(
                "inventory_transfer_shipped",
                actor.id,
                {"transfer_id": transfer_id, "before": "requested", "after": "in_transit"},
            )

    def receive_transfer(
        self, actor: User, transfer_id: int, received_quantities: Sequence[tuple[int, str]]
    ) -> None:
        self._require(actor, Permission.TRANSFER_INVENTORY)
        if len({line_id for line_id, _ in received_quantities}) != len(received_quantities):
            raise ValidationError("No repita líneas en la recepción.")
        quantities = {
            line_id: quantity_to_milli(value, allow_zero=True)
            for line_id, value in received_quantities
        }
        with self._uow.transaction(immediate=True):
            transfer = self._conn.execute(
                "SELECT * FROM inventory_transfer WHERE id = ?", (transfer_id,)
            ).fetchone()
            if transfer is None:
                raise NotFoundError("Transferencia no encontrada.")
            if str(transfer["status"]) == "received":
                completed = self._conn.execute(
                    """SELECT id, received_quantity_milli FROM inventory_transfer_line
                       WHERE transfer_id = ?""",
                    (transfer_id,),
                ).fetchall()
                if all(
                    quantities.get(int(line["id"]), int(line["received_quantity_milli"]))
                    == int(line["received_quantity_milli"])
                    for line in completed
                ):
                    return
                raise ConflictError("La transferencia ya fue recibida con cantidades diferentes.")
            if str(transfer["status"]) != "in_transit":
                raise ConflictError("La transferencia no está en tránsito.")
            lines = self._conn.execute(
                "SELECT * FROM inventory_transfer_line WHERE transfer_id = ? ORDER BY id",
                (transfer_id,),
            ).fetchall()
            now = self._clock.now_utc().isoformat()
            line_ids = {int(line["id"]) for line in lines}
            if set(quantities) - line_ids:
                raise ValidationError(
                    "La recepción contiene líneas que no pertenecen a la transferencia."
                )
            for line in lines:
                line_id = int(line["id"])
                shipped = int(line["shipped_quantity_milli"])
                received = quantities.get(line_id, shipped)
                if received > shipped:
                    raise ValidationError("La cantidad recibida no puede superar la despachada.")
                if received > 0:
                    self._post_in_transaction(
                        actor,
                        product_id=int(line["product_id"]),
                        warehouse_id=int(transfer["to_warehouse_id"]),
                        movement_type="transfer_in",
                        quantity_milli=received,
                        reason=f"Recepción de transferencia {transfer['transfer_number']}",
                        idempotency_key=f"transfer-in-{transfer_id}-{line_id}",
                        transfer_id=transfer_id,
                        unit_cost_usd_micros_override=int(line["unit_cost_usd_micros"]),
                    )
                self._conn.execute(
                    "UPDATE inventory_transfer_line SET received_quantity_milli = ? WHERE id = ?",
                    (received, line_id),
                )
            self._conn.execute(
                """UPDATE inventory_transfer
                   SET status = 'received', received_by_user_id = ?, received_at_utc = ?
                   WHERE id = ?""",
                (actor.id, now, transfer_id),
            )
            self._audit.record(
                "inventory_transfer_received",
                actor.id,
                {
                    "transfer_id": transfer_id,
                    "before": "in_transit",
                    "after": "received",
                    "differences": sum(
                        int(line["shipped_quantity_milli"])
                        - quantities.get(int(line["id"]), int(line["shipped_quantity_milli"]))
                        for line in lines
                    ),
                },
            )

    def create_count_session(
        self, actor: User, warehouse_id: int, notes: str = "", idempotency_key: str | None = None
    ) -> int:
        self._require(actor, Permission.ADJUST_INVENTORY)
        key = idempotency_key.strip() if idempotency_key else str(uuid.uuid4())
        if not key or len(key) > 64:
            raise ValidationError("Clave de idempotencia del conteo inválida.")
        now = self._clock.now_utc().isoformat()
        count_number = f"CT-{now[:10].replace('-', '')}-{uuid.uuid4().hex[:6].upper()}"
        with self._uow.transaction(immediate=True):
            previous = self._conn.execute(
                """SELECT id, warehouse_id, notes, created_by_user_id
                   FROM inventory_count_session WHERE idempotency_key = ?""",
                (key,),
            ).fetchone()
            if previous is not None:
                if (
                    int(previous["warehouse_id"]) == warehouse_id
                    and str(previous["notes"]) == notes.strip()[:500]
                    and int(previous["created_by_user_id"]) == actor.id
                ):
                    return int(previous["id"])
                raise ConflictError("La clave de idempotencia ya corresponde a otro conteo.")
            warehouse = self._conn.execute(
                "SELECT id FROM inventory_warehouse WHERE id = ? AND active = 1",
                (warehouse_id,),
            ).fetchone()
            if warehouse is None:
                raise NotFoundError("Almacén no encontrado o inactivo.")
            cursor = self._conn.execute(
                """INSERT INTO inventory_count_session
                   (count_number, warehouse_id, status, idempotency_key, notes,
                    created_by_user_id, created_at_utc)
                   VALUES (?, ?, 'counting', ?, ?, ?, ?)""",
                (count_number, warehouse_id, key, notes.strip()[:500], actor.id, now),
            )
            assert cursor.lastrowid is not None
            session_id = int(cursor.lastrowid)
            products = self._conn.execute(
                """SELECT p.id, s.quantity_milli
                   FROM inventory_product p
                   JOIN inventory_stock s ON s.product_id = p.id
                   WHERE p.active = 1 AND s.warehouse_id = ?
                   ORDER BY p.name COLLATE NOCASE""",
                (warehouse_id,),
            ).fetchall()
            for product in products:
                self._conn.execute(
                    """INSERT INTO inventory_count_line
                       (count_session_id, product_id, system_quantity_milli)
                       VALUES (?, ?, ?)""",
                    (session_id, int(product["id"]), int(product["quantity_milli"])),
                )
            self._audit.record(
                "inventory_count_created",
                actor.id,
                {
                    "count_session_id": session_id,
                    "warehouse_id": warehouse_id,
                    "products": len(products),
                    "status": "counting",
                },
            )
            return session_id

    def record_count_line(
        self, actor: User, session_id: int, product_id: int, counted_quantity: str, notes: str = ""
    ) -> None:
        self._require(actor, Permission.ADJUST_INVENTORY)
        quantity = quantity_to_milli(counted_quantity, allow_zero=True)
        with self._uow.transaction(immediate=True):
            session = self._conn.execute(
                "SELECT status FROM inventory_count_session WHERE id = ?", (session_id,)
            ).fetchone()
            if session is None:
                raise NotFoundError("Sesión de conteo no encontrada.")
            if str(session["status"]) != "counting":
                raise ConflictError("El conteo ya no admite modificaciones.")
            line = self._conn.execute(
                """SELECT id, counted_quantity_milli FROM inventory_count_line
                   WHERE count_session_id = ? AND product_id = ?""",
                (session_id, product_id),
            ).fetchone()
            if line is None:
                raise NotFoundError("El producto no pertenece a esta sesión de conteo.")
            before = line["counted_quantity_milli"]
            self._conn.execute(
                """UPDATE inventory_count_line
                   SET counted_quantity_milli = ?, notes = ?
                   WHERE id = ?""",
                (quantity, notes.strip()[:240], int(line["id"])),
            )
            self._audit.record(
                "inventory_count_line_recorded",
                actor.id,
                {
                    "count_session_id": session_id,
                    "product_id": product_id,
                    "before": before,
                    "after": quantity,
                },
            )

    def submit_count(self, actor: User, session_id: int) -> None:
        self._require(actor, Permission.ADJUST_INVENTORY)
        with self._uow.transaction(immediate=True):
            session = self._conn.execute(
                "SELECT status FROM inventory_count_session WHERE id = ?", (session_id,)
            ).fetchone()
            if session is None:
                raise NotFoundError("Sesión de conteo no encontrada.")
            if str(session["status"]) != "counting":
                raise ConflictError("La sesión no está abierta para conteo.")
            missing = self._conn.execute(
                """SELECT COUNT(*) AS total FROM inventory_count_line
                   WHERE count_session_id = ? AND counted_quantity_milli IS NULL""",
                (session_id,),
            ).fetchone()
            assert missing is not None
            if int(missing["total"]) > 0:
                raise ValidationError(
                    "Registre el conteo de todos los productos antes de enviarlo."
                )
            self._conn.execute(
                """UPDATE inventory_count_line
                   SET difference_milli = counted_quantity_milli - system_quantity_milli
                   WHERE count_session_id = ?""",
                (session_id,),
            )
            now = self._clock.now_utc().isoformat()
            self._conn.execute(
                """UPDATE inventory_count_session
                   SET status = 'pending_approval', submitted_at_utc = ?
                   WHERE id = ?""",
                (now, session_id),
            )
            self._audit.record(
                "inventory_count_submitted",
                actor.id,
                {"count_session_id": session_id, "before": "counting", "after": "pending_approval"},
            )

    def approve_count(self, actor: User, session_id: int, approve: bool) -> None:
        self._require(actor, Permission.APPROVE_INVENTORY_ADJUSTMENTS)
        with self._uow.transaction(immediate=True):
            session = self._conn.execute(
                "SELECT * FROM inventory_count_session WHERE id = ?", (session_id,)
            ).fetchone()
            if session is None:
                raise NotFoundError("Sesión de conteo no encontrada.")
            if str(session["status"]) != "pending_approval":
                raise ConflictError("La sesión no está pendiente de aprobación.")
            lines = self._conn.execute(
                "SELECT * FROM inventory_count_line WHERE count_session_id = ? ORDER BY id",
                (session_id,),
            ).fetchall()
            now = self._clock.now_utc().isoformat()
            if approve:
                for line in lines:
                    difference = int(line["difference_milli"] or 0)
                    if difference == 0:
                        continue
                    current = self._stock(int(line["product_id"]), int(session["warehouse_id"]))
                    if int(current["quantity_milli"]) != int(line["system_quantity_milli"]):
                        raise ConflictError(
                            "El stock cambió durante el conteo; inicie una nueva sesión."
                        )
                    self._post_in_transaction(
                        actor,
                        product_id=int(line["product_id"]),
                        warehouse_id=int(session["warehouse_id"]),
                        movement_type=(
                            "positive_adjustment" if difference > 0 else "negative_adjustment"
                        ),
                        quantity_milli=abs(difference),
                        reason=f"Conteo físico {session['count_number']}",
                        idempotency_key=f"count-{session_id}-{line['id']}",
                    )
                status_value = "approved"
            else:
                status_value = "rejected"
            self._conn.execute(
                """UPDATE inventory_count_session
                   SET status = ?, approved_by_user_id = ?, approved_at_utc = ?
                   WHERE id = ?""",
                (status_value, actor.id, now, session_id),
            )
            self._audit.record(
                "inventory_count_reviewed",
                actor.id,
                {
                    "count_session_id": session_id,
                    "before": "pending_approval",
                    "after": status_value,
                    "lines": len(lines),
                },
            )

    def list_ledger(
        self,
        actor: User,
        *,
        product_id: int | None = None,
        warehouse_id: int | None = None,
        movement_type: str | None = None,
        start_date: str | None = None,
        end_date: str | None = None,
        limit: int = 200,
    ) -> Sequence[sqlite3.Row]:
        self._require(actor, Permission.VIEW_INVENTORY)
        if not 1 <= limit <= 1000:
            raise ValidationError("El límite de consulta no es válido.")
        clauses = ["1 = 1"]
        params: list[object] = []
        for column, value in (
            ("l.product_id", product_id),
            ("l.warehouse_id", warehouse_id),
            ("l.movement_type", movement_type),
        ):
            if value is not None:
                clauses.append(f"{column} = ?")
                params.append(value)
        if start_date:
            clauses.append("l.created_at_utc >= ?")
            params.append(start_date)
        if end_date:
            clauses.append("l.created_at_utc < ?")
            params.append(end_date)
        params.append(limit)
        return self._conn.execute(
            f"""SELECT l.*, p.name AS product_name, p.sku, w.name AS warehouse_name,
                       u.username, u.display_name
                FROM inventory_ledger l
                JOIN inventory_product p ON p.id = l.product_id
                JOIN inventory_warehouse w ON w.id = l.warehouse_id
                LEFT JOIN user u ON u.id = l.actor_user_id
                WHERE {" AND ".join(clauses)}
                ORDER BY l.id DESC LIMIT ?""",
            params,
        ).fetchall()

    def alerts(self, actor: User, *, expiry_days: int = 30) -> dict[str, Sequence[sqlite3.Row]]:
        self._require(actor, Permission.VIEW_INVENTORY)
        if not 1 <= expiry_days <= 365:
            raise ValidationError("El horizonte de vencimiento debe estar entre 1 y 365 días.")
        today = self._clock.now_utc().date().isoformat()
        cutoff = (self._clock.now_utc().date() + timedelta(days=expiry_days)).isoformat()
        return {
            "out_of_stock": self._conn.execute(
                """SELECT p.id, p.name, p.sku, w.name AS warehouse, s.quantity_milli, p.unit
                   FROM inventory_stock s JOIN inventory_product p ON p.id = s.product_id
                   JOIN inventory_warehouse w ON w.id = s.warehouse_id
                   WHERE p.active = 1 AND w.active = 1 AND s.quantity_milli <= 0
                   ORDER BY p.name COLLATE NOCASE"""
            ).fetchall(),
            "low_stock": self._conn.execute(
                """SELECT p.id, p.name, p.sku, w.name AS warehouse, s.quantity_milli,
                          p.minimum_stock_milli, p.reorder_point_milli, p.unit
                   FROM inventory_stock s JOIN inventory_product p ON p.id = s.product_id
                   JOIN inventory_warehouse w ON w.id = s.warehouse_id
                   WHERE p.active = 1 AND w.active = 1
                     AND s.quantity_milli > 0 AND s.quantity_milli <= p.minimum_stock_milli
                   ORDER BY p.name COLLATE NOCASE"""
            ).fetchall(),
            "overstock": self._conn.execute(
                """SELECT p.id, p.name, p.sku, w.name AS warehouse, s.quantity_milli,
                          p.maximum_stock_milli, p.unit
                   FROM inventory_stock s JOIN inventory_product p ON p.id = s.product_id
                   JOIN inventory_warehouse w ON w.id = s.warehouse_id
                   WHERE p.active = 1 AND w.active = 1
                     AND p.maximum_stock_milli IS NOT NULL
                     AND s.quantity_milli > p.maximum_stock_milli
                   ORDER BY p.name COLLATE NOCASE"""
            ).fetchall(),
            "expired": self._conn.execute(
                """SELECT l.id, l.lot_number, l.expiry_date, p.name AS product_name,
                          w.name AS warehouse, sl.quantity_milli, p.unit
                   FROM inventory_lot l JOIN inventory_stock_lot sl ON sl.lot_id = l.id
                   JOIN inventory_product p ON p.id = l.product_id
                   JOIN inventory_warehouse w ON w.id = l.warehouse_id
                   WHERE sl.quantity_milli > 0 AND l.expiry_date < ?
                   ORDER BY l.expiry_date, p.name COLLATE NOCASE""",
                (today,),
            ).fetchall(),
            "expiring": self._conn.execute(
                """SELECT l.id, l.lot_number, l.expiry_date, p.name AS product_name,
                          w.name AS warehouse, sl.quantity_milli, p.unit
                   FROM inventory_lot l JOIN inventory_stock_lot sl ON sl.lot_id = l.id
                   JOIN inventory_product p ON p.id = l.product_id
                   JOIN inventory_warehouse w ON w.id = l.warehouse_id
                   WHERE sl.quantity_milli > 0 AND l.expiry_date >= ? AND l.expiry_date <= ?
                   ORDER BY l.expiry_date, p.name COLLATE NOCASE""",
                (today, cutoff),
            ).fetchall(),
        }

    def rotation_analysis(
        self, actor: User, *, consumption_days: int = 90, reorder_days: int = 14
    ) -> dict[str, list[dict[str, str | int]] | Sequence[sqlite3.Row]]:
        self._require(actor, Permission.VIEW_INVENTORY_REPORTS)
        if not 7 <= consumption_days <= 365 or not 1 <= reorder_days <= 90:
            raise ValidationError("El período de rotación o reposición no es válido.")
        today = self._clock.now_utc().date()
        consumption_start = (today - timedelta(days=consumption_days)).isoformat()
        reorder_start = (today - timedelta(days=30)).isoformat()
        movements = self._conn.execute(
            """SELECT p.id, p.name, p.sku, p.unit,
                      SUM(l.quantity_milli * COALESCE(l.unit_cost_usd_micros, 0)) AS value_micros,
                      SUM(l.quantity_milli) AS quantity_milli,
                      MAX(l.created_at_utc) AS last_movement
               FROM inventory_ledger l
               JOIN inventory_product p ON p.id = l.product_id
               WHERE l.movement_type IN ('sale_out', 'consumption_out')
                 AND l.created_at_utc >= ?
               GROUP BY p.id, p.name, p.sku, p.unit
               ORDER BY value_micros DESC, p.name COLLATE NOCASE""",
            (consumption_start,),
        ).fetchall()
        total_value = sum(int(row["value_micros"] or 0) for row in movements)
        cumulative = 0
        abc: list[dict[str, str | int]] = []
        for row in movements:
            value = int(row["value_micros"] or 0)
            cumulative += value
            cumulative_percent = (
                Decimal(cumulative * 100) / Decimal(total_value)
                if total_value > 0
                else Decimal(100)
            )
            classification = (
                "A" if cumulative_percent <= 80 else ("B" if cumulative_percent <= 95 else "C")
            )
            value_usd = Decimal(value) / Decimal(1_000_000_000)
            abc.append(
                {
                    "product_id": int(row["id"]),
                    "product": str(row["name"]),
                    "sku": str(row["sku"] or ""),
                    "quantity_milli": int(row["quantity_milli"] or 0),
                    "consumption_value_usd": _money_text(value_usd),
                    "classification": classification,
                    "last_movement": str(row["last_movement"] or ""),
                }
            )
        no_rotation = self._conn.execute(
            """SELECT p.id AS product_id, p.name, p.sku, p.unit, s.quantity_milli
               FROM inventory_product p
               JOIN inventory_stock s ON s.product_id = p.id
               WHERE p.active = 1 AND s.quantity_milli > 0
                 AND NOT EXISTS (
                     SELECT 1 FROM inventory_ledger l
                     WHERE l.product_id = p.id
                       AND l.movement_type IN ('sale_out', 'consumption_out')
                       AND l.created_at_utc >= ?
                 )
               ORDER BY p.name COLLATE NOCASE""",
            (consumption_start,),
        ).fetchall()
        consumption = self._conn.execute(
            """SELECT p.id, SUM(l.quantity_milli) AS consumed_milli
               FROM inventory_ledger l
               JOIN inventory_product p ON p.id = l.product_id
               WHERE l.movement_type IN ('sale_out', 'consumption_out')
                 AND l.created_at_utc >= ?
               GROUP BY p.id""",
            (reorder_start,),
        ).fetchall()
        consumed_by_product = {
            int(row["id"]): int(row["consumed_milli"] or 0) for row in consumption
        }
        suggestions: list[dict[str, str | int]] = []
        stock_rows = self._conn.execute(
            """SELECT p.id, p.name, p.sku, p.unit, p.reorder_point_milli,
                      s.quantity_milli, w.name AS warehouse
               FROM inventory_stock s
               JOIN inventory_product p ON p.id = s.product_id
               JOIN inventory_warehouse w ON w.id = s.warehouse_id
               WHERE p.active = 1 AND w.active = 1
                 AND p.reorder_point_milli > 0
                 AND s.quantity_milli <= p.reorder_point_milli
               ORDER BY p.name COLLATE NOCASE""",
        ).fetchall()
        for row in stock_rows:
            product_id = int(row["id"])
            stock_qty = int(row["quantity_milli"])
            reorder_point = int(row["reorder_point_milli"])
            daily_consumption = Decimal(consumed_by_product.get(product_id, 0)) / Decimal(30)
            demand_target = int(
                (daily_consumption * Decimal(reorder_days)).quantize(
                    Decimal("1"), rounding=ROUND_HALF_UP
                )
            )
            target = max(reorder_point, demand_target)
            suggested = max(0, target - stock_qty)
            if suggested:
                suggestions.append(
                    {
                        "product_id": product_id,
                        "product": str(row["name"]),
                        "sku": str(row["sku"] or ""),
                        "warehouse": str(row["warehouse"]),
                        "stock_milli": stock_qty,
                        "suggested_milli": suggested,
                        "unit": str(row["unit"]),
                    }
                )
        return {
            "abc": abc,
            "no_rotation": no_rotation,
            "reorder_suggestions": suggestions,
        }

    def valuation(
        self,
        actor: User,
        *,
        warehouse_id: int | None = None,
        category_id: int | None = None,
        ves_per_usd: str = "1",
    ) -> list[dict[str, str | int]]:
        self._require(actor, Permission.VIEW_INVENTORY_COSTS)
        rate = _decimal(ves_per_usd, "tasa de cambio")
        if rate <= 0:
            raise ValidationError("La tasa de cambio debe ser mayor que cero.")
        clauses = ["p.active = 1"]
        params: list[object] = []
        if warehouse_id is not None:
            clauses.append("s.warehouse_id = ?")
            params.append(warehouse_id)
        if category_id is not None:
            clauses.append("p.category_id = ?")
            params.append(category_id)
        rows = self._conn.execute(
            f"""SELECT p.id, p.name, p.sku, p.unit, c.name AS category_name,
                       w.name AS warehouse_name, s.quantity_milli, s.average_cost_usd_micros
                FROM inventory_stock s JOIN inventory_product p ON p.id = s.product_id
                JOIN inventory_warehouse w ON w.id = s.warehouse_id
                LEFT JOIN inventory_category c ON c.id = p.category_id
                WHERE {" AND ".join(clauses)}
                ORDER BY p.name COLLATE NOCASE, w.name COLLATE NOCASE""",
            params,
        ).fetchall()
        result: list[dict[str, str | int]] = []
        for row in rows:
            quantity = Decimal(int(row["quantity_milli"])) / Decimal(1000)
            unit_usd = Decimal(int(row["average_cost_usd_micros"])) / Decimal(1_000_000)
            total_usd = quantity * unit_usd
            result.append(
                {
                    "product_id": int(row["id"]),
                    "product": str(row["name"]),
                    "sku": str(row["sku"] or ""),
                    "category": str(row["category_name"] or ""),
                    "warehouse": str(row["warehouse_name"]),
                    "quantity": _money_text(quantity),
                    "unit": str(row["unit"]),
                    "unit_cost_usd": _money_text(unit_usd),
                    "total_usd": _money_text(total_usd),
                    "total_ves": _money_text(total_usd * rate),
                }
            )
        return result
