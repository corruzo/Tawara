"""Servicios del catálogo y libro de movimientos de inventario."""

import csv
import io
import sqlite3
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import cast

from tawar.application.ports import AuditLogPort, ClockPort, UnitOfWorkPort
from tawar.domain.auth import Permission, User
from tawar.domain.errors import AuthorizationError, ConflictError, NotFoundError, ValidationError

UNITS = ("unidad", "botella", "caja", "paquete", "litro", "mililitro", "kilogramo", "gramo")


def quantity_to_milli(value: str, *, allow_zero: bool = False) -> int:
    try:
        quantity = Decimal(value.strip().replace(",", "."))
    except (InvalidOperation, AttributeError) as exc:
        raise ValidationError("Indique una cantidad válida.") from exc
    if not quantity.is_finite():
        raise ValidationError("La cantidad debe ser un número válido.")
    if quantity < 0:
        raise ValidationError("La cantidad no puede ser negativa.")
    if quantity == 0 and not allow_zero:
        raise ValidationError("La cantidad debe ser mayor que cero.")
    if quantity > Decimal("999999999"):
        raise ValidationError("La cantidad supera el máximo permitido (999.999.999).")
    scaled = (quantity * 1000).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
    if quantity != scaled / 1000:
        raise ValidationError("La cantidad admite hasta tres decimales.")
    return int(scaled)


def format_quantity_milli(value: int) -> str:
    """Formatea existencias sin decimales ficticios y con separadores españoles."""
    quantity = Decimal(int(value)) / Decimal(1000)
    rendered = f"{quantity:,.3f}".rstrip("0").rstrip(".")
    return rendered.replace(",", "\u0000").replace(".", ",").replace("\u0000", ".")


@dataclass(frozen=True)
class ProductImportRow:
    line: int
    name: str
    sku: str | None
    barcode: str | None
    category: str
    unit: str
    initial_stock_milli: int
    minimum_stock_milli: int


class InventoryService:
    """Opera catálogo y existencias dentro de transacciones SQLite."""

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

    def list_products(
        self,
        actor: User,
        search: str = "",
        status_filter: str = "active",
        stock_filter: str = "all",
        category_id: int | None = None,
    ) -> Sequence[sqlite3.Row]:
        self._require(actor, Permission.VIEW_INVENTORY)
        clauses: list[str] = []
        params: list[object] = []
        if status_filter == "active":
            clauses.append("p.active = 1")
        elif status_filter == "inactive":
            clauses.append("p.active = 0")
        if stock_filter == "low":
            clauses.append("p.stock_milli <= p.minimum_stock_milli")
        if category_id is not None:
            clauses.append("p.category_id = ?")
            params.append(category_id)
        if search.strip():
            clauses.append(
                "(p.name LIKE ? OR COALESCE(p.sku, '') LIKE ? OR COALESCE(p.barcode, '') LIKE ?)"
            )
            term = f"%{search.strip()}%"
            params.extend((term, term, term))
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        return self._conn.execute(
            f"""
            SELECT p.*, c.name AS category_name
            FROM inventory_product p
            LEFT JOIN inventory_category c ON c.id = p.category_id
            {where}
            ORDER BY p.name COLLATE NOCASE, p.id
            """,
            params,
        ).fetchall()

    def inventory_summary(self, actor: User) -> dict[str, int]:
        """Devuelve indicadores operativos sin mezclar unidades de medida."""
        self._require(actor, Permission.VIEW_INVENTORY)
        row = self._conn.execute(
            """
            SELECT
                COUNT(*) AS active_products,
                COALESCE(SUM(CASE WHEN stock_milli = 0 THEN 1 ELSE 0 END), 0)
                    AS out_of_stock,
                COALESCE(SUM(CASE WHEN stock_milli > 0
                    AND stock_milli <= minimum_stock_milli THEN 1 ELSE 0 END), 0)
                    AS low_stock,
                COALESCE(SUM(CASE WHEN minimum_stock_milli = 0 THEN 1 ELSE 0 END), 0)
                    AS without_minimum
            FROM inventory_product
            WHERE active = 1
            """
        ).fetchone()
        assert row is not None
        return {
            "active_products": int(row["active_products"]),
            "out_of_stock": int(row["out_of_stock"]),
            "low_stock": int(row["low_stock"]),
            "without_minimum": int(row["without_minimum"]),
        }

    def _parse_product_import(
        self, actor: User, content: str
    ) -> tuple[list[ProductImportRow], list[str]]:
        self._require(actor, Permission.MANAGE_INVENTORY)
        if not content.strip():
            raise ValidationError("El archivo CSV está vacío.")
        if len(content.encode("utf-8")) > 100_000:
            raise ValidationError("El archivo supera el límite de 100 KB.")
        try:
            sample = content[:4096]
            try:
                dialect = csv.Sniffer().sniff(sample, delimiters=",;\t")
            except csv.Error:
                dialect = csv.excel
            reader = csv.DictReader(io.StringIO(content), dialect=dialect)
            headers: dict[str, str] = {}
            fieldnames = reader.fieldnames or []
            for header in fieldnames:
                if header is not None:
                    normalized = header.strip().lower()
                    if normalized in headers:
                        raise ValidationError("El CSV contiene columnas repetidas.")
                    headers[normalized] = header
            required = {"name", "unit"}
            if not required.issubset(headers):
                raise ValidationError("El CSV debe incluir las columnas obligatorias: name y unit.")
            allowed = {"name", "sku", "barcode", "category", "unit", "stock", "minimum_stock"}
            unknown = set(headers) - allowed
            if unknown:
                raise ValidationError("Hay columnas no reconocidas: " + ", ".join(sorted(unknown)))
            rows: list[ProductImportRow] = []
            errors: list[str] = []
            seen_skus: set[str] = set()
            seen_barcodes: set[str] = set()
            for line, raw in enumerate(reader, start=2):
                if line > 502:
                    errors.append("El archivo supera el máximo de 500 productos.")
                    break
                if raw.get(None):
                    errors.append(
                        f"Fila {line}: contiene más columnas de las indicadas en el encabezado."
                    )
                    continue
                values: dict[str, str] = {}
                for key, source in headers.items():
                    raw_value = raw.get(source)
                    values[key] = raw_value.strip() if isinstance(raw_value, str) else ""
                if not any(values.values()):
                    continue
                name = " ".join(values.get("name", "").split())
                sku = values.get("sku", "").strip() or None
                barcode = values.get("barcode", "").strip() or None
                category = " ".join(values.get("category", "").split())
                unit = values.get("unit", "").strip().lower()
                try:
                    if not name or len(name) > 160:
                        raise ValidationError("nombre vacío o supera 160 caracteres")
                    if unit not in UNITS:
                        raise ValidationError("unidad de medida no reconocida")
                    if sku and len(sku) > 64:
                        raise ValidationError("código interno supera 64 caracteres")
                    if barcode and len(barcode) > 64:
                        raise ValidationError("código de barras supera 64 caracteres")
                    stock = quantity_to_milli(values.get("stock", "0") or "0", allow_zero=True)
                    minimum = quantity_to_milli(
                        values.get("minimum_stock", "0") or "0", allow_zero=True
                    )
                    if sku:
                        key = sku.casefold()
                        if (
                            key in seen_skus
                            or self._conn.execute(
                                "SELECT 1 FROM inventory_product WHERE sku = ? COLLATE NOCASE",
                                (sku,),
                            ).fetchone()
                        ):
                            raise ValidationError("código interno duplicado")
                        seen_skus.add(key)
                    if barcode:
                        key = barcode.casefold()
                        if (
                            key in seen_barcodes
                            or self._conn.execute(
                                "SELECT 1 FROM inventory_product WHERE barcode = ? COLLATE NOCASE",
                                (barcode,),
                            ).fetchone()
                        ):
                            raise ValidationError("código de barras duplicado")
                        seen_barcodes.add(key)
                    rows.append(
                        ProductImportRow(line, name, sku, barcode, category, unit, stock, minimum)
                    )
                except ValidationError as exc:
                    errors.append(f"Fila {line}: {exc.message}.")
            if not rows and not errors:
                errors.append("El archivo no contiene productos para importar.")
            return rows, errors
        except csv.Error as exc:
            raise ValidationError("No se pudo leer el formato CSV.") from exc

    def preview_product_import(
        self, actor: User, content: str
    ) -> tuple[list[ProductImportRow], list[str]]:
        return self._parse_product_import(actor, content)

    def import_products_from_csv(self, actor: User, content: str) -> int:
        rows, errors = self._parse_product_import(actor, content)
        if errors:
            raise ValidationError("Corrige los errores antes de importar. " + " ".join(errors[:5]))
        now = self._clock.now_utc().isoformat()
        try:
            with self._uow.transaction(immediate=True):
                for row in rows:
                    category_id = None
                    if row.category:
                        self._conn.execute(
                            "INSERT INTO inventory_category(name, created_at_utc) VALUES (?, ?) "
                            "ON CONFLICT(name) DO UPDATE SET active = 1",
                            (row.category, now),
                        )
                        category = self._conn.execute(
                            "SELECT id FROM inventory_category WHERE name = ? COLLATE NOCASE",
                            (row.category,),
                        ).fetchone()
                        if category is not None:
                            category_id = int(cast(sqlite3.Row, category)["id"])
                    cursor = self._conn.execute(
                        """
                        INSERT INTO inventory_product
                        (sku, barcode, name, category_id, unit, stock_milli,
                         minimum_stock_milli, created_at_utc, updated_at_utc)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            row.sku,
                            row.barcode,
                            row.name,
                            category_id,
                            row.unit,
                            row.initial_stock_milli,
                            row.minimum_stock_milli,
                            now,
                            now,
                        ),
                    )
                    assert cursor.lastrowid is not None
                    product_id = int(cursor.lastrowid)
                    if row.initial_stock_milli:
                        self._conn.execute(
                            """
                            INSERT INTO inventory_movement
                            (product_id, movement_type, quantity_milli, delta_milli,
                             stock_before_milli, stock_after_milli, reason,
                             idempotency_key, actor_user_id, created_at_utc)
                            VALUES (?, 'opening', ?, ?, 0, ?, 'Existencia inicial por importación',
                                    ?, ?, ?)
                            """,
                            (
                                product_id,
                                row.initial_stock_milli,
                                row.initial_stock_milli,
                                row.initial_stock_milli,
                                str(uuid.uuid4()),
                                actor.id,
                                now,
                            ),
                        )
                self._audit.record(
                    "inventory_products_imported",
                    actor.id,
                    {"count": len(rows)},
                )
                return len(rows)
        except sqlite3.IntegrityError as exc:
            raise ConflictError(
                "La importación encontró un código duplicado. No se guardó ningún producto."
            ) from exc

    def create_product(
        self,
        actor: User,
        *,
        name: str,
        sku: str,
        barcode: str,
        category: str,
        unit: str,
        initial_stock: str,
        minimum_stock: str,
        description: str = "",
        maximum_stock: str = "",
        reorder_point: str = "",
        track_lots: bool = False,
    ) -> int:
        self._require(actor, Permission.CREATE_INVENTORY_PRODUCTS)
        clean_name = " ".join(name.split())
        clean_sku = sku.strip() or None
        clean_barcode = barcode.strip() or None
        clean_category = " ".join(category.split())
        if not clean_name or len(clean_name) > 160:
            raise ValidationError("El nombre del producto es obligatorio (máximo 160 caracteres).")
        if unit not in UNITS:
            raise ValidationError("Seleccione una unidad de medida válida.")
        opening = quantity_to_milli(initial_stock, allow_zero=True) if initial_stock.strip() else 0
        minimum = quantity_to_milli(minimum_stock, allow_zero=True) if minimum_stock.strip() else 0
        maximum = (
            quantity_to_milli(maximum_stock, allow_zero=True) if maximum_stock.strip() else None
        )
        reorder = (
            quantity_to_milli(reorder_point, allow_zero=True) if reorder_point.strip() else minimum
        )
        clean_description = description.strip()
        if len(clean_description) > 2000:
            raise ValidationError("La descripción no puede superar 2.000 caracteres.")
        if maximum is not None and maximum < minimum:
            raise ValidationError("La existencia máxima no puede ser inferior al mínimo.")
        if maximum is not None and reorder > maximum:
            raise ValidationError("El punto de reorden no puede superar la existencia máxima.")
        if clean_sku and len(clean_sku) > 64:
            raise ValidationError("El código interno no puede superar 64 caracteres.")
        if clean_barcode and len(clean_barcode) > 64:
            raise ValidationError("El código de barras no puede superar 64 caracteres.")
        now = self._clock.now_utc().isoformat()
        try:
            with self._uow.transaction(immediate=True):
                category_id = None
                if clean_category:
                    self._conn.execute(
                        "INSERT INTO inventory_category(name, created_at_utc) VALUES (?, ?) "
                        "ON CONFLICT(name) DO UPDATE SET active = 1",
                        (clean_category, now),
                    )
                    row = self._conn.execute(
                        "SELECT id FROM inventory_category WHERE name = ? COLLATE NOCASE",
                        (clean_category,),
                    ).fetchone()
                    category_id = int(row["id"])
                cursor = self._conn.execute(
                    """
                    INSERT INTO inventory_product
                    (sku, barcode, name, category_id, unit, stock_milli,
                     minimum_stock_milli, description, maximum_stock_milli,
                     reorder_point_milli, track_lots, created_at_utc, updated_at_utc)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        clean_sku,
                        clean_barcode,
                        clean_name,
                        category_id,
                        unit,
                        opening,
                        minimum,
                        clean_description,
                        maximum,
                        reorder,
                        int(track_lots),
                        now,
                        now,
                    ),
                )
                assert cursor.lastrowid is not None
                product_id = int(cursor.lastrowid)
                if opening:
                    self._conn.execute(
                        """
                        INSERT INTO inventory_movement
                        (product_id, movement_type, quantity_milli, delta_milli,
                         stock_before_milli, stock_after_milli, reason,
                         idempotency_key, actor_user_id, created_at_utc)
                        VALUES (?, 'opening', ?, ?, 0, ?, 'Existencia inicial',
                                ?, ?, ?)
                        """,
                        (product_id, opening, opening, opening, str(uuid.uuid4()), actor.id, now),
                    )
                self._audit.record(
                    "inventory_product_created",
                    actor.id,
                    {
                        "product_id": product_id,
                        "before": None,
                        "after": {
                            "name": clean_name,
                            "sku": clean_sku,
                            "barcode": clean_barcode,
                            "category_id": category_id,
                            "unit": unit,
                            "stock_milli": opening,
                            "minimum_stock_milli": minimum,
                            "maximum_stock_milli": maximum,
                            "reorder_point_milli": reorder,
                            "track_lots": track_lots,
                        },
                    },
                )
                return product_id
        except sqlite3.IntegrityError as exc:
            if "sku" in str(exc).lower():
                raise ConflictError("Ya existe un producto con ese código interno.") from exc
            if "barcode" in str(exc).lower():
                raise ConflictError("Ya existe un producto con ese código de barras.") from exc
            raise ConflictError(
                "No se pudo guardar el producto por un dato duplicado o inválido."
            ) from exc

    def list_categories(self, actor: User) -> Sequence[sqlite3.Row]:
        self._require(actor, Permission.VIEW_INVENTORY)
        return self._conn.execute(
            """
            SELECT c.id, c.name, c.active, c.parent_id,
                   parent.name AS parent_name, COUNT(p.id) AS product_count
            FROM inventory_category c
            LEFT JOIN inventory_category parent ON parent.id = c.parent_id
            LEFT JOIN inventory_product p ON p.category_id = c.id
            GROUP BY c.id
            ORDER BY COALESCE(parent.name, c.name) COLLATE NOCASE, c.name COLLATE NOCASE
            """
        ).fetchall()

    def create_category(self, actor: User, name: str, parent_id: int | None = None) -> int:
        self._require(actor, Permission.MANAGE_INVENTORY)
        clean_name = " ".join(name.split())
        if not clean_name or len(clean_name) > 100:
            raise ValidationError(
                "El nombre de la categoría es obligatorio (máximo 100 caracteres)."
            )
        now = self._clock.now_utc().isoformat()
        try:
            with self._uow.transaction(immediate=True):
                if parent_id is not None:
                    parent = self._conn.execute(
                        "SELECT id FROM inventory_category WHERE id = ? AND active = 1",
                        (parent_id,),
                    ).fetchone()
                    if parent is None:
                        raise NotFoundError("La categoría superior no existe o está inactiva.")
                cursor = self._conn.execute(
                    """INSERT INTO inventory_category(name, parent_id, created_at_utc)
                       VALUES (?, ?, ?)""",
                    (clean_name, parent_id, now),
                )
                assert cursor.lastrowid is not None
                category_id = int(cursor.lastrowid)
                self._audit.record(
                    "inventory_category_created",
                    actor.id,
                    {
                        "category_id": category_id,
                        "before": None,
                        "after": {"name": clean_name, "active": True, "parent_id": parent_id},
                    },
                )
                return category_id
        except sqlite3.IntegrityError as exc:
            raise ConflictError("Ya existe una categoría con ese nombre.") from exc

    def set_category_parent(self, actor: User, category_id: int, parent_id: int | None) -> None:
        self._require(actor, Permission.MANAGE_INVENTORY)
        with self._uow.transaction(immediate=True):
            category = self._conn.execute(
                "SELECT id, name, parent_id FROM inventory_category WHERE id = ?",
                (category_id,),
            ).fetchone()
            if category is None:
                raise NotFoundError("Categoría no encontrada.")
            if parent_id == category_id:
                raise ValidationError("Una categoría no puede ser su propia superior.")
            if parent_id is not None:
                parent = self._conn.execute(
                    "SELECT id FROM inventory_category WHERE id = ? AND active = 1",
                    (parent_id,),
                ).fetchone()
                if parent is None:
                    raise NotFoundError("La categoría superior no existe o está inactiva.")
                descendant = self._conn.execute(
                    """WITH RECURSIVE descendants(id) AS (
                           SELECT id FROM inventory_category WHERE parent_id = ?
                           UNION ALL
                           SELECT c.id FROM inventory_category c
                           JOIN descendants d ON c.parent_id = d.id
                       )
                       SELECT 1 FROM descendants WHERE id = ? LIMIT 1""",
                    (category_id, parent_id),
                ).fetchone()
                if descendant is not None:
                    raise ValidationError("La operación crearía un ciclo en las categorías.")
            before = category["parent_id"]
            self._conn.execute(
                "UPDATE inventory_category SET parent_id = ? WHERE id = ?",
                (parent_id, category_id),
            )
            self._audit.record(
                "inventory_category_parent_changed",
                actor.id,
                {
                    "category_id": category_id,
                    "before": {"parent_id": before},
                    "after": {"parent_id": parent_id},
                },
            )

    def rename_category(self, actor: User, category_id: int, name: str) -> None:
        self._require(actor, Permission.MANAGE_INVENTORY)
        clean_name = " ".join(name.split())
        if not clean_name or len(clean_name) > 100:
            raise ValidationError(
                "El nombre de la categoría es obligatorio (máximo 100 caracteres)."
            )
        with self._uow.transaction(immediate=True):
            row = self._conn.execute(
                "SELECT id, name, active, parent_id FROM inventory_category WHERE id = ?",
                (category_id,),
            ).fetchone()
            if row is None:
                raise NotFoundError("Categoría no encontrada.")
            before = {
                "name": str(row["name"]),
                "active": bool(row["active"]),
                "parent_id": row["parent_id"],
            }
            try:
                self._conn.execute(
                    "UPDATE inventory_category SET name = ? WHERE id = ?",
                    (clean_name, category_id),
                )
            except sqlite3.IntegrityError as exc:
                raise ConflictError("Ya existe una categoría con ese nombre.") from exc
            self._audit.record(
                "inventory_category_renamed",
                actor.id,
                {
                    "category_id": category_id,
                    "before": before,
                    "after": {
                        "name": clean_name,
                        "active": before["active"],
                        "parent_id": before["parent_id"],
                    },
                },
            )

    def set_category_active(self, actor: User, category_id: int, active: bool) -> None:
        self._require(actor, Permission.MANAGE_INVENTORY)
        with self._uow.transaction(immediate=True):
            row = self._conn.execute(
                "SELECT id, name, active FROM inventory_category WHERE id = ?", (category_id,)
            ).fetchone()
            if row is None:
                raise NotFoundError("Categoría no encontrada.")
            before = {"name": str(row["name"]), "active": bool(row["active"])}
            self._conn.execute(
                "UPDATE inventory_category SET active = ? WHERE id = ?",
                (int(active), category_id),
            )
            self._audit.record(
                "inventory_category_status_changed",
                actor.id,
                {
                    "category_id": category_id,
                    "before": before,
                    "after": {"name": before["name"], "active": active},
                },
            )

    def update_product(
        self,
        actor: User,
        product_id: int,
        *,
        name: str,
        sku: str,
        barcode: str,
        category: str,
        unit: str,
        minimum_stock: str,
        description: str = "",
        maximum_stock: str = "",
        reorder_point: str = "",
        track_lots: bool = False,
    ) -> None:
        self._require(actor, Permission.EDIT_INVENTORY_PRODUCTS)
        clean_name = " ".join(name.split())
        clean_sku = sku.strip() or None
        clean_barcode = barcode.strip() or None
        clean_category = " ".join(category.split())
        clean_description = description.strip()
        if not clean_name or len(clean_name) > 160:
            raise ValidationError("El nombre del producto es obligatorio (máximo 160 caracteres).")
        if len(clean_description) > 2000:
            raise ValidationError("La descripción no puede superar 2.000 caracteres.")
        if unit not in UNITS:
            raise ValidationError("Seleccione una unidad de medida válida.")
        minimum = quantity_to_milli(minimum_stock, allow_zero=True) if minimum_stock.strip() else 0
        maximum = (
            quantity_to_milli(maximum_stock, allow_zero=True) if maximum_stock.strip() else None
        )
        reorder = (
            quantity_to_milli(reorder_point, allow_zero=True) if reorder_point.strip() else minimum
        )
        if maximum is not None and maximum < minimum:
            raise ValidationError("La existencia máxima no puede ser inferior al mínimo.")
        if maximum is not None and reorder > maximum:
            raise ValidationError("El punto de reorden no puede superar la existencia máxima.")
        if clean_sku and len(clean_sku) > 64:
            raise ValidationError("El código interno no puede superar 64 caracteres.")
        if clean_barcode and len(clean_barcode) > 64:
            raise ValidationError("El código de barras no puede superar 64 caracteres.")
        now = self._clock.now_utc().isoformat()
        try:
            with self._uow.transaction(immediate=True):
                product = self._conn.execute(
                    "SELECT * FROM inventory_product WHERE id = ?", (product_id,)
                ).fetchone()
                if product is None:
                    raise NotFoundError("Producto no encontrado.")
                before = {
                    "name": str(product["name"]),
                    "sku": product["sku"],
                    "barcode": product["barcode"],
                    "category_id": product["category_id"],
                    "unit": str(product["unit"]),
                    "description": str(product["description"]),
                    "minimum_stock_milli": int(product["minimum_stock_milli"]),
                    "maximum_stock_milli": product["maximum_stock_milli"],
                    "reorder_point_milli": int(product["reorder_point_milli"]),
                    "track_lots": bool(product["track_lots"]),
                }
                category_id = None
                if clean_category:
                    self._conn.execute(
                        "INSERT INTO inventory_category(name, created_at_utc) VALUES (?, ?) "
                        "ON CONFLICT(name) DO UPDATE SET active = 1",
                        (clean_category, now),
                    )
                    category = self._conn.execute(
                        "SELECT id FROM inventory_category WHERE name = ? COLLATE NOCASE",
                        (clean_category,),
                    ).fetchone()
                    if category is not None:
                        category_id = int(cast(sqlite3.Row, category)["id"])
                self._conn.execute(
                    """
                    UPDATE inventory_product
                    SET name = ?, sku = ?, barcode = ?, category_id = ?, unit = ?,
                        minimum_stock_milli = ?, description = ?, maximum_stock_milli = ?,
                        reorder_point_milli = ?, track_lots = ?, updated_at_utc = ?
                    WHERE id = ?
                    """,
                    (
                        clean_name,
                        clean_sku,
                        clean_barcode,
                        category_id,
                        unit,
                        minimum,
                        clean_description,
                        maximum,
                        reorder,
                        int(track_lots),
                        now,
                        product_id,
                    ),
                )
                self._audit.record(
                    "inventory_product_updated",
                    actor.id,
                    {
                        "product_id": product_id,
                        "before": before,
                        "after": {
                            "name": clean_name,
                            "sku": clean_sku,
                            "barcode": clean_barcode,
                            "category_id": category_id,
                            "unit": unit,
                            "description": clean_description,
                            "minimum_stock_milli": minimum,
                            "maximum_stock_milli": maximum,
                            "reorder_point_milli": reorder,
                            "track_lots": track_lots,
                        },
                    },
                )
        except sqlite3.IntegrityError as exc:
            if "sku" in str(exc).lower():
                raise ConflictError("Ya existe un producto con ese código interno.") from exc
            if "barcode" in str(exc).lower():
                raise ConflictError("Ya existe un producto con ese código de barras.") from exc
            raise ConflictError(
                "No se pudo actualizar el producto por un dato duplicado o inválido."
            ) from exc

    def set_product_active(self, actor: User, product_id: int, active: bool) -> None:
        self._require(actor, Permission.MANAGE_INVENTORY)
        with self._uow.transaction(immediate=True):
            row = self._conn.execute(
                "SELECT id, active, stock_milli FROM inventory_product WHERE id = ?",
                (product_id,),
            ).fetchone()
            if row is None:
                raise NotFoundError("Producto no encontrado.")
            before = {"active": bool(row["active"]), "stock_milli": int(row["stock_milli"])}
            self._conn.execute(
                "UPDATE inventory_product SET active = ?, updated_at_utc = ? WHERE id = ?",
                (int(active), self._clock.now_utc().isoformat(), product_id),
            )
            self._audit.record(
                "inventory_product_status_changed",
                actor.id,
                {
                    "product_id": product_id,
                    "before": before,
                    "after": {"active": active, "stock_milli": before["stock_milli"]},
                },
            )

    def record_movement(
        self,
        actor: User,
        product_id: int,
        movement_type: str,
        quantity: str,
        reason: str,
        idempotency_key: str | None = None,
    ) -> None:
        """Compatibilidad con el formulario clásico, siempre en el almacén principal."""
        self._require(actor, Permission.MANAGE_INVENTORY)
        movement_key = idempotency_key.strip() if idempotency_key else str(uuid.uuid4())
        if not movement_key or len(movement_key) > 64:
            raise ValidationError("Identificador de movimiento inválido.")
        if movement_type not in {"in", "out", "adjustment"}:
            raise ValidationError("Seleccione un tipo de movimiento válido.")
        quantity_milli = quantity_to_milli(quantity, allow_zero=movement_type == "adjustment")
        clean_reason = " ".join(reason.split())
        if not clean_reason or len(clean_reason) > 240:
            raise ValidationError("Indique un motivo (máximo 240 caracteres).")
        now = self._clock.now_utc().isoformat()
        with self._uow.transaction(immediate=True):
            previous = self._conn.execute(
                """SELECT product_id, movement_type, quantity_milli, reason, actor_user_id
                   FROM inventory_movement WHERE idempotency_key = ?""",
                (movement_key,),
            ).fetchone()
            if previous is not None:
                if (
                    int(previous["product_id"]) == product_id
                    and str(previous["movement_type"]) == movement_type
                    and int(previous["quantity_milli"]) == quantity_milli
                    and str(previous["reason"]) == clean_reason
                    and int(previous["actor_user_id"]) == actor.id
                ):
                    return
                raise ConflictError("El identificador de movimiento ya fue utilizado.")
            product = self._conn.execute(
                "SELECT active FROM inventory_product WHERE id = ?", (product_id,)
            ).fetchone()
            if product is None:
                raise NotFoundError("Producto no encontrado.")
            if not product["active"]:
                raise ValidationError("No se pueden registrar movimientos en un producto inactivo.")
            warehouse = self._conn.execute(
                "SELECT id FROM inventory_warehouse WHERE is_default = 1"
            ).fetchone()
            if warehouse is None:
                raise ConflictError("No existe un almacén principal configurado.")
            warehouse_id = int(warehouse["id"])
            stock = self._conn.execute(
                """SELECT quantity_milli FROM inventory_stock
                   WHERE product_id = ? AND warehouse_id = ?""",
                (product_id, warehouse_id),
            ).fetchone()
            if stock is None:
                raise NotFoundError("No existe un saldo inicial para el producto y almacén.")
            before = int(stock["quantity_milli"])
            if movement_type == "in":
                delta = quantity_milli
            elif movement_type == "out":
                delta = -quantity_milli
            else:
                if quantity_milli == before:
                    raise ValidationError("La nueva existencia debe ser distinta a la actual.")
                delta = quantity_milli - before
            after = before + delta
            if after < 0:
                raise ValidationError("La salida supera las existencias disponibles.")
            self._conn.execute(
                """
                INSERT INTO inventory_movement
                (product_id, movement_type, quantity_milli, delta_milli,
                 stock_before_milli, stock_after_milli, reason,
                 idempotency_key, actor_user_id, created_at_utc)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    product_id,
                    movement_type,
                    abs(delta),
                    delta,
                    before,
                    after,
                    clean_reason,
                    movement_key,
                    actor.id,
                    now,
                ),
            )
            self._audit.record(
                "inventory_stock_movement",
                actor.id,
                {
                    "product_id": product_id,
                    "warehouse_id": warehouse_id,
                    "movement_type": movement_type,
                    "quantity_milli": quantity_milli,
                    "before": {"quantity_milli": before},
                    "after": {"quantity_milli": after},
                    "reason": clean_reason,
                },
            )

    def get_product(self, actor: User, product_id: int) -> sqlite3.Row:
        self._require(actor, Permission.VIEW_INVENTORY)
        product = self._conn.execute(
            """
            SELECT p.*, c.name AS category_name
            FROM inventory_product p
            LEFT JOIN inventory_category c ON c.id = p.category_id
            WHERE p.id = ?
            """,
            (product_id,),
        ).fetchone()
        if product is None:
            raise NotFoundError("Producto no encontrado.")
        return cast(sqlite3.Row, product)

    def movements(self, actor: User, product_id: int) -> Sequence[sqlite3.Row]:
        self._require(actor, Permission.VIEW_INVENTORY)
        return self._conn.execute(
            """
            SELECT m.*, u.username, u.display_name, w.name AS warehouse_name
            FROM inventory_ledger m
            LEFT JOIN user u ON u.id = m.actor_user_id
            JOIN inventory_warehouse w ON w.id = m.warehouse_id
            WHERE m.product_id = ?
            ORDER BY m.id DESC LIMIT 50
            """,
            (product_id,),
        ).fetchall()
