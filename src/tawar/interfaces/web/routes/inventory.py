"""Rutas del catálogo y control de existencias."""

import csv
import io
import uuid
from decimal import Decimal
from typing import Any
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Form, Query, Request, UploadFile, status
from fastapi.responses import (
    HTMLResponse,
    JSONResponse,
    RedirectResponse,
    Response,
    StreamingResponse,
)

from tawar.application.services.inventory import UNITS, InventoryService, format_quantity_milli
from tawar.application.services.inventory_operations import InventoryOperationsService
from tawar.application.services.xlsx_export import build_xlsx
from tawar.domain.auth import Permission, User
from tawar.domain.errors import DomainError
from tawar.interfaces.web.deps import (
    get_inventory_operations_service,
    get_inventory_service,
    require_permission,
)

router = APIRouter(prefix="/inventory")


def _safe_csv_cell(value: object) -> str:
    text = str(value)
    if text.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + text
    return text


@router.get("/catalog", response_class=HTMLResponse)
def catalog_page(
    request: Request,
    actor: User = Depends(require_permission(Permission.VIEW_INVENTORY)),
    service: InventoryService = Depends(get_inventory_service),
    search: str = Query("", max_length=100),
    state: str = Query("active", pattern="^(active|inactive|all)$"),
    stock: str = Query("all", pattern="^(all|low)$"),
    category_id: int = Query(0, ge=0),
) -> Any:
    products = service.list_products(actor, search, state, stock, category_id or None)
    return request.app.state.templates.TemplateResponse(
        request=request,
        name=(
            "partials/inventory_catalog_region.html"
            if request.headers.get("X-Tawar-Live") == "true"
            else "inventory_catalog.html"
        ),
        context={
            "actor": actor,
            "products": products,
            "search": search,
            "state": state,
            "stock": stock,
            "category_id": category_id,
            "summary": service.inventory_summary(actor),
            "categories": service.list_categories(actor),
            "format_quantity": format_quantity_milli,
            "units": UNITS,
            "can_manage": actor.has_permission(Permission.MANAGE_INVENTORY),
            "error": request.query_params.get("error", ""),
            "toast": request.query_params.get("toast", ""),
            "movement_idempotency_key": uuid.uuid4().hex,
        },
    )


@router.get("/catalog/export")
def export_catalog_csv(
    actor: User = Depends(require_permission(Permission.MANAGE_INVENTORY)),
    service: InventoryService = Depends(get_inventory_service),
    search: str = Query("", max_length=100),
    state: str = Query("active", pattern="^(active|inactive|all)$"),
    stock: str = Query("all", pattern="^(all|low)$"),
    category_id: int = Query(0, ge=0),
) -> StreamingResponse:
    """Exporta el catálogo filtrado; neutraliza fórmulas de hojas de cálculo."""
    products = service.list_products(actor, search, state, stock, category_id or None)
    output = io.StringIO(newline="")
    output.write("\ufeff")
    writer = csv.writer(output, lineterminator="\r\n")
    writer.writerow(
        ["name", "sku", "barcode", "category", "unit", "stock", "minimum_stock", "status"]
    )
    for product in products:
        values = [
            product["name"],
            product["sku"] or "",
            product["barcode"] or "",
            product["category_name"] or "",
            product["unit"],
            f"{Decimal(int(product['stock_milli'])) / Decimal(1000):.3f}",
            f"{Decimal(int(product['minimum_stock_milli'])) / Decimal(1000):.3f}",
            "Activo" if product["active"] else "Inactivo",
        ]
        safe_values = [
            f"'{value}"
            if isinstance(value, str) and value.startswith(("=", "+", "-", "@"))
            else value
            for value in values
        ]
        writer.writerow(safe_values)
    return StreamingResponse(
        iter([output.getvalue()]),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="tawara-catalogo.csv"'},
    )


@router.post("/catalog/import/preview", response_class=HTMLResponse)
async def preview_product_import(
    request: Request,
    file: UploadFile = File(...),
    actor: User = Depends(require_permission(Permission.MANAGE_INVENTORY)),
    service: InventoryService = Depends(get_inventory_service),
) -> Any:
    filename = (file.filename or "").lower()
    if not filename.endswith(".csv"):
        return RedirectResponse(
            url="/inventory/catalog?error=Selecciona%20un%20archivo%20CSV.",
            status_code=status.HTTP_303_SEE_OTHER,
        )
    raw = await file.read(100_001)
    if len(raw) > 100_000:
        return RedirectResponse(
            url=(
                "/inventory/catalog?error=El%20archivo%20supera%20el%20l%C3%ADmite%20de%20100%20KB."
            ),
            status_code=status.HTTP_303_SEE_OTHER,
        )
    try:
        content = raw.decode("utf-8-sig")
        rows, errors = service.preview_product_import(actor, content)
    except UnicodeDecodeError:
        return RedirectResponse(
            url="/inventory/catalog?error=El%20CSV%20debe%20estar%20guardado%20en%20UTF-8.",
            status_code=status.HTTP_303_SEE_OTHER,
        )
    except DomainError as exc:
        return RedirectResponse(
            url=f"/inventory/catalog?error={quote(exc.message, safe='')}",
            status_code=status.HTTP_303_SEE_OTHER,
        )
    return request.app.state.templates.TemplateResponse(
        request=request,
        name="inventory_import_preview.html",
        context={
            "actor": actor,
            "rows": rows,
            "errors": errors,
            "csv_content": content,
            "can_import": bool(rows) and not errors,
        },
    )


@router.post("/catalog/import")
def import_products_csv(
    csv_content: str = Form(...),
    actor: User = Depends(require_permission(Permission.MANAGE_INVENTORY)),
    service: InventoryService = Depends(get_inventory_service),
) -> RedirectResponse:
    try:
        count = service.import_products_from_csv(actor, csv_content)
    except DomainError as exc:
        return RedirectResponse(
            url=f"/inventory/catalog?error={quote(exc.message, safe='')}",
            status_code=status.HTTP_303_SEE_OTHER,
        )
    return RedirectResponse(
        url=f"/inventory/catalog?toast=imported-{count}",
        status_code=status.HTTP_303_SEE_OTHER,
    )


@router.get("/catalog/{product_id}", response_class=HTMLResponse)
def product_detail(
    request: Request,
    product_id: int,
    actor: User = Depends(require_permission(Permission.VIEW_INVENTORY)),
    service: InventoryService = Depends(get_inventory_service),
    operations: InventoryOperationsService = Depends(get_inventory_operations_service),
) -> Any:
    product = service.get_product(actor, product_id)
    movements = service.movements(actor, product_id)
    stock_rows = request.state.db_connection.execute(
        """SELECT w.id, w.name, s.quantity_milli, s.average_cost_usd_micros
           FROM inventory_stock s JOIN inventory_warehouse w ON w.id = s.warehouse_id
           WHERE s.product_id = ? ORDER BY w.is_default DESC, w.name COLLATE NOCASE""",
        (product_id,),
    ).fetchall()
    stock_by_warehouse = []
    for stock_row in stock_rows:
        average_cost = Decimal(int(stock_row["average_cost_usd_micros"])) / Decimal(1_000_000)
        quantity = Decimal(int(stock_row["quantity_milli"])) / Decimal(1000)
        stock_by_warehouse.append(
            {
                "id": int(stock_row["id"]),
                "name": str(stock_row["name"]),
                "quantity_milli": int(stock_row["quantity_milli"]),
                "average_cost_usd_display": f"{average_cost:.6f}",
                "total_value_usd_display": f"{quantity * average_cost:.2f}",
            }
        )
    return request.app.state.templates.TemplateResponse(
        request=request,
        name="inventory_product.html",
        context={
            "actor": actor,
            "product": product,
            "movements": movements,
            "stock_by_warehouse": stock_by_warehouse,
            "unit_conversions": operations.list_unit_conversions(actor, product_id),
            "categories": service.list_categories(actor),
            "units": UNITS,
            "format_quantity": format_quantity_milli,
            "error": request.query_params.get("error", ""),
            "toast": request.query_params.get("toast", ""),
            "can_manage": actor.has_permission(Permission.MANAGE_INVENTORY),
            "can_view_costs": actor.has_permission(Permission.VIEW_INVENTORY_COSTS),
        },
    )


@router.get("/categories/{category_id}/products")
def category_products(
    category_id: int,
    actor: User = Depends(require_permission(Permission.VIEW_INVENTORY)),
    service: InventoryService = Depends(get_inventory_service),
) -> JSONResponse:
    """Return one category product list on demand for the shared browser."""
    categories = service.list_categories(actor)
    category = next((item for item in categories if int(item["id"]) == category_id), None)
    if category is None:
        return JSONResponse({"error": "La categoría ya no está disponible."}, status_code=404)

    products = service.list_products(actor, status_filter="all", category_id=category_id)
    return JSONResponse(
        {
            "category": str(category["name"]),
            "count": len(products),
            "products": [
                {
                    "id": int(product["id"]),
                    "name": str(product["name"]),
                    "code": str(product["sku"] or product["barcode"] or "Sin código"),
                    "stock": format_quantity_milli(int(product["stock_milli"])),
                    "unit": str(product["unit"]),
                    "active": bool(product["active"]),
                }
                for product in products
            ],
        },
        headers={"Cache-Control": "no-store"},
    )


@router.post("/catalog/create")
def create_product(
    request: Request,
    name: str = Form(...),
    sku: str = Form(""),
    barcode: str = Form(""),
    category: str = Form(""),
    unit: str = Form(...),
    initial_stock: str = Form(""),
    minimum_stock: str = Form(""),
    description: str = Form(""),
    maximum_stock: str = Form(""),
    reorder_point: str = Form(""),
    track_lots: bool = Form(False),
    actor: User = Depends(require_permission(Permission.MANAGE_INVENTORY)),
    service: InventoryService = Depends(get_inventory_service),
) -> Any:
    try:
        service.create_product(
            actor,
            name=name,
            sku=sku,
            barcode=barcode,
            category=category,
            unit=unit,
            initial_stock=initial_stock,
            minimum_stock=minimum_stock,
            description=description,
            maximum_stock=maximum_stock,
            reorder_point=reorder_point,
            track_lots=track_lots,
        )
    except DomainError as exc:
        return RedirectResponse(
            url=f"/inventory/catalog?error={quote(exc.message, safe='')}",
            status_code=status.HTTP_303_SEE_OTHER,
        )
    return RedirectResponse(
        url="/inventory/catalog?toast=product-created",
        status_code=status.HTTP_303_SEE_OTHER,
    )


@router.post("/catalog/{product_id}/edit")
def edit_product(
    product_id: int,
    name: str = Form(...),
    sku: str = Form(""),
    barcode: str = Form(""),
    category: str = Form(""),
    unit: str = Form(...),
    minimum_stock: str = Form(""),
    description: str = Form(""),
    maximum_stock: str = Form(""),
    reorder_point: str = Form(""),
    track_lots: bool = Form(False),
    return_to: str = Form("/inventory/catalog"),
    actor: User = Depends(require_permission(Permission.MANAGE_INVENTORY)),
    service: InventoryService = Depends(get_inventory_service),
) -> RedirectResponse:
    redirect_path = (
        f"/inventory/catalog/{product_id}"
        if return_to == f"/inventory/catalog/{product_id}"
        else "/inventory/catalog"
    )
    try:
        service.update_product(
            actor,
            product_id,
            name=name,
            sku=sku,
            barcode=barcode,
            category=category,
            unit=unit,
            minimum_stock=minimum_stock,
            description=description,
            maximum_stock=maximum_stock,
            reorder_point=reorder_point,
            track_lots=track_lots,
        )
    except DomainError as exc:
        return RedirectResponse(
            url=f"{redirect_path}?error={quote(exc.message, safe='')}&edit_product={product_id}",
            status_code=status.HTTP_303_SEE_OTHER,
        )
    return RedirectResponse(
        url=f"{redirect_path}?toast=product-updated",
        status_code=status.HTTP_303_SEE_OTHER,
    )


@router.post("/catalog/{product_id}/status")
def update_product_status(
    product_id: int,
    active: bool = Form(...),
    actor: User = Depends(require_permission(Permission.MANAGE_INVENTORY)),
    service: InventoryService = Depends(get_inventory_service),
) -> RedirectResponse:
    try:
        service.set_product_active(actor, product_id, active)
    except DomainError as exc:
        return RedirectResponse(
            url=f"/inventory/catalog?error={quote(exc.message, safe='')}",
            status_code=status.HTTP_303_SEE_OTHER,
        )
    return RedirectResponse(
        url="/inventory/catalog?toast=product-status-updated",
        status_code=status.HTTP_303_SEE_OTHER,
    )


@router.post("/catalog/{product_id}/movement")
def create_stock_movement(
    product_id: int,
    movement_type: str = Form(...),
    quantity: str = Form(...),
    reason: str = Form(...),
    idempotency_key: str = Form(""),
    actor: User = Depends(require_permission(Permission.MANAGE_INVENTORY)),
    service: InventoryService = Depends(get_inventory_service),
) -> RedirectResponse:
    try:
        service.record_movement(actor, product_id, movement_type, quantity, reason, idempotency_key)
    except DomainError as exc:
        return RedirectResponse(
            url=f"/inventory/catalog?error={quote(exc.message, safe='')}",
            status_code=status.HTTP_303_SEE_OTHER,
        )
    return RedirectResponse(
        url="/inventory/catalog?toast=stock-updated",
        status_code=status.HTTP_303_SEE_OTHER,
    )


@router.post("/categories/create")
def create_category(
    name: str = Form(...),
    parent_id: int | None = Form(None),
    actor: User = Depends(require_permission(Permission.MANAGE_INVENTORY)),
    service: InventoryService = Depends(get_inventory_service),
) -> RedirectResponse:
    try:
        service.create_category(actor, name, parent_id)
    except DomainError as exc:
        return RedirectResponse(
            url=f"/inventory/catalog?error={quote(exc.message, safe='')}",
            status_code=status.HTTP_303_SEE_OTHER,
        )
    return RedirectResponse(
        url="/inventory/catalog?toast=category-created",
        status_code=status.HTTP_303_SEE_OTHER,
    )


@router.post("/categories/{category_id}/rename")
def rename_category(
    category_id: int,
    name: str = Form(...),
    actor: User = Depends(require_permission(Permission.MANAGE_INVENTORY)),
    service: InventoryService = Depends(get_inventory_service),
) -> RedirectResponse:
    try:
        service.rename_category(actor, category_id, name)
    except DomainError as exc:
        return RedirectResponse(
            url=f"/inventory/catalog?error={quote(exc.message, safe='')}",
            status_code=status.HTTP_303_SEE_OTHER,
        )
    return RedirectResponse(
        url="/inventory/catalog?toast=category-updated",
        status_code=status.HTTP_303_SEE_OTHER,
    )



@router.post("/categories/{category_id}/parent")
def update_category_parent(
    category_id: int,
    parent_id: int | None = Form(None),
    actor: User = Depends(require_permission(Permission.MANAGE_INVENTORY)),
    service: InventoryService = Depends(get_inventory_service),
) -> RedirectResponse:
    try:
        service.set_category_parent(actor, category_id, parent_id)
    except DomainError as exc:
        return RedirectResponse(
            url=f"/inventory/catalog?error={quote(exc.message, safe='')}",
            status_code=status.HTTP_303_SEE_OTHER,
        )
    return RedirectResponse(
        url="/inventory/catalog?toast=category-parent-updated",
        status_code=status.HTTP_303_SEE_OTHER,
    )

@router.post("/categories/{category_id}/status")
def update_category_status(
    category_id: int,
    active: bool = Form(...),
    actor: User = Depends(require_permission(Permission.MANAGE_INVENTORY)),
    service: InventoryService = Depends(get_inventory_service),
) -> RedirectResponse:
    try:
        service.set_category_active(actor, category_id, active)
    except DomainError as exc:
        return RedirectResponse(
            url=f"/inventory/catalog?error={quote(exc.message, safe='')}",
            status_code=status.HTTP_303_SEE_OTHER,
        )
    return RedirectResponse(
        url="/inventory/catalog?toast=category-status-updated",
        status_code=status.HTTP_303_SEE_OTHER,
    )


@router.get("/workspace", response_class=HTMLResponse)
def inventory_workspace(
    request: Request,
    actor: User = Depends(require_permission(Permission.VIEW_INVENTORY)),
    service: InventoryOperationsService = Depends(get_inventory_operations_service),
    catalog: InventoryService = Depends(get_inventory_service),
) -> Any:
    """Panel operativo: almacenes, alertas y libro de movimientos."""
    conn = request.state.db_connection
    pending_adjustments = (
        conn.execute(
            """SELECT a.*, p.name AS product_name, w.name AS warehouse_name
               FROM inventory_adjustment_request a
               JOIN inventory_product p ON p.id = a.product_id
               JOIN inventory_warehouse w ON w.id = a.warehouse_id
               WHERE a.status = 'pending' ORDER BY a.created_at_utc"""
        ).fetchall()
        if actor.has_permission(Permission.APPROVE_INVENTORY_ADJUSTMENTS)
        else []
    )
    unit_conversions = conn.execute(
        """SELECT c.id, c.product_id, c.unit_name, c.base_quantity_milli, p.name AS product_name
           FROM inventory_unit_conversion c
           JOIN inventory_product p ON p.id = c.product_id
           WHERE c.active = 1 ORDER BY p.name COLLATE NOCASE, c.unit_name COLLATE NOCASE"""
    ).fetchall()
    suppliers = service.list_suppliers(actor)
    purchase_orders = service.list_purchase_orders(actor)
    purchase_order_lines = conn.execute(
        """SELECT l.*, p.name AS product_name, p.unit, p.track_lots
           FROM inventory_purchase_order_line l
           JOIN inventory_product p ON p.id = l.product_id
           JOIN inventory_purchase_order o ON o.id = l.purchase_order_id
           WHERE o.status NOT IN ('closed', 'cancelled')
           ORDER BY l.purchase_order_id, p.name COLLATE NOCASE"""
    ).fetchall()
    transfers = conn.execute(
        """SELECT t.*, source.name AS from_name, target.name AS to_name
           FROM inventory_transfer t
           JOIN inventory_warehouse source ON source.id = t.from_warehouse_id
           JOIN inventory_warehouse target ON target.id = t.to_warehouse_id
           WHERE t.status IN ('requested', 'in_transit') ORDER BY t.created_at_utc DESC"""
    ).fetchall()
    transfer_lines = conn.execute(
        """SELECT l.*, p.name AS product_name, p.unit
           FROM inventory_transfer_line l
           JOIN inventory_product p ON p.id = l.product_id
           JOIN inventory_transfer t ON t.id = l.transfer_id
           WHERE t.status IN ('requested', 'in_transit')
           ORDER BY l.transfer_id, p.name COLLATE NOCASE"""
    ).fetchall()
    can_view_reports = actor.has_permission(Permission.VIEW_INVENTORY_REPORTS)
    rotation = (
        service.rotation_analysis(actor)
        if can_view_reports
        else {"abc": [], "no_rotation": [], "reorder_suggestions": []}
    )
    return request.app.state.templates.TemplateResponse(
        request=request,
        name="inventory_workspace.html",
        context={
            "actor": actor,
            "warehouses": service.list_warehouses(actor),
            "products": catalog.list_products(actor, status_filter="active"),
            "alerts": service.alerts(actor),
            "rotation": rotation,
            "movements": service.list_ledger(actor, limit=40),
            "pending_adjustments": pending_adjustments,
            "transfers": transfers,
            "transfer_lines": transfer_lines,
            "suppliers": suppliers,
            "unit_conversions": unit_conversions,
            "purchase_orders": purchase_orders,
            "purchase_order_lines": purchase_order_lines,
            "can_manage": actor.has_permission(Permission.MANAGE_INVENTORY),
            "can_operate": any(
                actor.has_permission(permission)
                for permission in (
                    Permission.REGISTER_INVENTORY_ENTRY,
                    Permission.REGISTER_INVENTORY_EXIT,
                    Permission.ADJUST_INVENTORY,
                )
            ),
            "can_adjust": actor.has_permission(Permission.ADJUST_INVENTORY),
            "can_approve": actor.has_permission(Permission.APPROVE_INVENTORY_ADJUSTMENTS),
            "can_transfer": actor.has_permission(Permission.TRANSFER_INVENTORY),
            "can_receive": actor.has_permission(Permission.REGISTER_INVENTORY_ENTRY),
            "can_view_costs": actor.has_permission(Permission.VIEW_INVENTORY_COSTS),
            "can_view_reports": can_view_reports,
            "movement_key": uuid.uuid4().hex,
            "format_quantity": format_quantity_milli,
        },
    )


@router.post("/operations/movement")
def post_inventory_movement(
    product_id: int = Form(...),
    warehouse_id: int = Form(...),
    movement_type: str = Form(...),
    quantity: str = Form(...),
    reason: str = Form(...),
    idempotency_key: str = Form(...),
    unit_conversion_id: int | None = Form(None),
    currency: str = Form("USD"),
    exchange_rate: str = Form("1"),
    unit_cost_amount: str = Form(""),
    reference_document: str = Form(""),
    lot_number: str = Form(""),
    expiry_date: str = Form(""),
    actor: User = Depends(require_permission(Permission.VIEW_INVENTORY)),
    service: InventoryOperationsService = Depends(get_inventory_operations_service),
) -> RedirectResponse:
    try:
        service.post_movement(
            actor,
            product_id=product_id,
            warehouse_id=warehouse_id,
            movement_type=movement_type,
            quantity=quantity,
            reason=reason,
            idempotency_key=idempotency_key,
            unit_conversion_id=unit_conversion_id,
            currency=currency,
            exchange_rate=exchange_rate,
            unit_cost_amount=unit_cost_amount or None,
            reference_document=reference_document,
            lot_number=lot_number or None,
            expiry_date=expiry_date or None,
        )
    except DomainError as exc:
        return RedirectResponse(
            url=f"/inventory/workspace?error={quote(exc.message, safe='')}",
            status_code=status.HTTP_303_SEE_OTHER,
        )
    return RedirectResponse(
        url="/inventory/workspace?toast=movement-recorded",
        status_code=status.HTTP_303_SEE_OTHER,
    )


@router.post("/operations/movements/{movement_id}/reverse")
def reverse_inventory_movement(
    movement_id: int,
    reason: str = Form(...),
    idempotency_key: str = Form(...),
    actor: User = Depends(require_permission(Permission.VIEW_INVENTORY)),
    service: InventoryOperationsService = Depends(get_inventory_operations_service),
) -> RedirectResponse:
    try:
        service.reverse_movement(actor, movement_id, reason, idempotency_key)
    except DomainError as exc:
        return RedirectResponse(
            url=f"/inventory/workspace?error={quote(exc.message, safe='')}",
            status_code=status.HTTP_303_SEE_OTHER,
        )
    return RedirectResponse(
        url="/inventory/workspace?toast=movement-reversed",
        status_code=status.HTTP_303_SEE_OTHER,
    )


@router.post("/operations/adjustments")
def request_inventory_adjustment(
    product_id: int = Form(...),
    warehouse_id: int = Form(...),
    counted_quantity: str = Form(...),
    reason: str = Form(...),
    idempotency_key: str = Form(...),
    actor: User = Depends(require_permission(Permission.VIEW_INVENTORY)),
    service: InventoryOperationsService = Depends(get_inventory_operations_service),
) -> RedirectResponse:
    try:
        service.request_adjustment(
            actor, product_id, warehouse_id, counted_quantity, reason, idempotency_key
        )
    except DomainError as exc:
        return RedirectResponse(
            url=f"/inventory/workspace?error={quote(exc.message, safe='')}",
            status_code=status.HTTP_303_SEE_OTHER,
        )
    return RedirectResponse(
        url="/inventory/workspace?toast=adjustment-requested",
        status_code=status.HTTP_303_SEE_OTHER,
    )


@router.post("/operations/adjustments/{request_id}/review")
def review_inventory_adjustment(
    request_id: int,
    approve: bool = Form(...),
    actor: User = Depends(require_permission(Permission.VIEW_INVENTORY)),
    service: InventoryOperationsService = Depends(get_inventory_operations_service),
) -> RedirectResponse:
    try:
        service.review_adjustment(actor, request_id, approve)
    except DomainError as exc:
        return RedirectResponse(
            url=f"/inventory/workspace?error={quote(exc.message, safe='')}",
            status_code=status.HTTP_303_SEE_OTHER,
        )
    return RedirectResponse(
        url="/inventory/workspace?toast=adjustment-reviewed",
        status_code=status.HTTP_303_SEE_OTHER,
    )


@router.post("/transfers")
def create_inventory_transfer(
    from_warehouse_id: int = Form(...),
    to_warehouse_id: int = Form(...),
    product_ids: list[int] = Form(...),
    quantities: list[str] = Form(...),
    notes: str = Form(""),
    idempotency_key: str = Form(...),
    actor: User = Depends(require_permission(Permission.VIEW_INVENTORY)),
    service: InventoryOperationsService = Depends(get_inventory_operations_service),
) -> RedirectResponse:
    if len(product_ids) != len(quantities):
        return RedirectResponse(
            url="/inventory/workspace?error=La%20lista%20de%20productos%20est%C3%A1%20incompleta",
            status_code=status.HTTP_303_SEE_OTHER,
        )
    try:
        service.create_transfer(
            actor,
            from_warehouse_id,
            to_warehouse_id,
            list(zip(product_ids, quantities, strict=True)),
            notes,
            idempotency_key,
        )
    except DomainError as exc:
        return RedirectResponse(
            url=f"/inventory/workspace?error={quote(exc.message, safe='')}",
            status_code=status.HTTP_303_SEE_OTHER,
        )
    return RedirectResponse(
        url="/inventory/workspace?toast=transfer-created",
        status_code=status.HTTP_303_SEE_OTHER,
    )


@router.post("/transfers/{transfer_id}/ship")
def ship_inventory_transfer(
    transfer_id: int,
    actor: User = Depends(require_permission(Permission.VIEW_INVENTORY)),
    service: InventoryOperationsService = Depends(get_inventory_operations_service),
) -> RedirectResponse:
    try:
        service.ship_transfer(actor, transfer_id)
    except DomainError as exc:
        return RedirectResponse(
            url=f"/inventory/workspace?error={quote(exc.message, safe='')}",
            status_code=status.HTTP_303_SEE_OTHER,
        )
    return RedirectResponse(
        url="/inventory/workspace?toast=transfer-shipped",
        status_code=status.HTTP_303_SEE_OTHER,
    )


@router.post("/transfers/{transfer_id}/receive")
def receive_inventory_transfer(
    transfer_id: int,
    line_ids: list[int] = Form(...),
    quantities: list[str] = Form(...),
    actor: User = Depends(require_permission(Permission.VIEW_INVENTORY)),
    service: InventoryOperationsService = Depends(get_inventory_operations_service),
) -> RedirectResponse:
    if len(line_ids) != len(quantities):
        return RedirectResponse(
            url="/inventory/workspace?error=La%20recepci%C3%B3n%20est%C3%A1%20incompleta",
            status_code=status.HTTP_303_SEE_OTHER,
        )
    try:
        service.receive_transfer(actor, transfer_id, list(zip(line_ids, quantities, strict=True)))
    except DomainError as exc:
        return RedirectResponse(
            url=f"/inventory/workspace?error={quote(exc.message, safe='')}",
            status_code=status.HTTP_303_SEE_OTHER,
        )
    return RedirectResponse(
        url="/inventory/workspace?toast=transfer-received",
        status_code=status.HTTP_303_SEE_OTHER,
    )


@router.post("/counts")
def create_inventory_count(
    warehouse_id: int = Form(...),
    notes: str = Form(""),
    idempotency_key: str = Form(...),
    actor: User = Depends(require_permission(Permission.VIEW_INVENTORY)),
    service: InventoryOperationsService = Depends(get_inventory_operations_service),
) -> RedirectResponse:
    try:
        session_id = service.create_count_session(actor, warehouse_id, notes, idempotency_key)
    except DomainError as exc:
        return RedirectResponse(
            url=f"/inventory/workspace?error={quote(exc.message, safe='')}",
            status_code=status.HTTP_303_SEE_OTHER,
        )
    return RedirectResponse(
        url=f"/inventory/counts/{session_id}?toast=count-created",
        status_code=status.HTTP_303_SEE_OTHER,
    )


@router.post("/counts/{session_id}/lines")
def record_inventory_count_line(
    session_id: int,
    product_id: int = Form(...),
    counted_quantity: str = Form(...),
    notes: str = Form(""),
    actor: User = Depends(require_permission(Permission.VIEW_INVENTORY)),
    service: InventoryOperationsService = Depends(get_inventory_operations_service),
) -> RedirectResponse:
    try:
        service.record_count_line(actor, session_id, product_id, counted_quantity, notes)
    except DomainError as exc:
        return RedirectResponse(
            url=f"/inventory/counts/{session_id}?error={quote(exc.message, safe='')}",
            status_code=status.HTTP_303_SEE_OTHER,
        )
    return RedirectResponse(
        url=f"/inventory/counts/{session_id}?toast=count-line-saved",
        status_code=status.HTTP_303_SEE_OTHER,
    )


@router.post("/counts/{session_id}/submit")
def submit_inventory_count(
    session_id: int,
    actor: User = Depends(require_permission(Permission.VIEW_INVENTORY)),
    service: InventoryOperationsService = Depends(get_inventory_operations_service),
) -> RedirectResponse:
    try:
        service.submit_count(actor, session_id)
    except DomainError as exc:
        return RedirectResponse(
            url=f"/inventory/counts/{session_id}?error={quote(exc.message, safe='')}",
            status_code=status.HTTP_303_SEE_OTHER,
        )
    return RedirectResponse(
        url=f"/inventory/counts/{session_id}?toast=count-submitted",
        status_code=status.HTTP_303_SEE_OTHER,
    )


@router.post("/counts/{session_id}/review")
def review_inventory_count(
    session_id: int,
    approve: bool = Form(...),
    actor: User = Depends(require_permission(Permission.VIEW_INVENTORY)),
    service: InventoryOperationsService = Depends(get_inventory_operations_service),
) -> RedirectResponse:
    try:
        service.approve_count(actor, session_id, approve)
    except DomainError as exc:
        return RedirectResponse(
            url=f"/inventory/counts/{session_id}?error={quote(exc.message, safe='')}",
            status_code=status.HTTP_303_SEE_OTHER,
        )
    return RedirectResponse(
        url=f"/inventory/counts/{session_id}?toast=count-reviewed",
        status_code=status.HTTP_303_SEE_OTHER,
    )


@router.get("/reports/valuation.csv")
def export_inventory_valuation(
    warehouse_id: int | None = Query(None, ge=1),
    category_id: int | None = Query(None, ge=1),
    ves_per_usd: str = Query("1", max_length=32),
    actor: User = Depends(require_permission(Permission.VIEW_INVENTORY_REPORTS)),
    service: InventoryOperationsService = Depends(get_inventory_operations_service),
) -> StreamingResponse:
    rows = service.valuation(
        actor, warehouse_id=warehouse_id, category_id=category_id, ves_per_usd=ves_per_usd
    )
    output = io.StringIO(newline="")
    output.write("\\ufeff")
    writer = csv.writer(output, lineterminator="\\r\\n")
    writer.writerow(
        [
            "Producto",
            "SKU",
            "Categoría",
            "Almacén",
            "Existencia",
            "Unidad",
            "Costo unitario USD",
            "Valor USD",
            "Valor Bs",
        ]
    )
    for row in rows:
        writer.writerow(
            [
                _safe_csv_cell(row["product"]),
                _safe_csv_cell(row["sku"]),
                _safe_csv_cell(row["category"]),
                _safe_csv_cell(row["warehouse"]),
                row["quantity"],
                _safe_csv_cell(row["unit"]),
                row["unit_cost_usd"],
                row["total_usd"],
                row["total_ves"],
            ]
        )
    return StreamingResponse(
        iter([output.getvalue()]),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="tawara-valorizacion.csv"'},
    )


@router.get("/counts/{session_id}", response_class=HTMLResponse)
def inventory_count_detail(
    request: Request,
    session_id: int,
    actor: User = Depends(require_permission(Permission.VIEW_INVENTORY)),
) -> Any:
    conn = request.state.db_connection
    session = conn.execute(
        """SELECT s.*, w.name AS warehouse_name FROM inventory_count_session s
           JOIN inventory_warehouse w ON w.id = s.warehouse_id WHERE s.id = ?""",
        (session_id,),
    ).fetchone()
    if session is None:
        return HTMLResponse("Conteo no encontrado.", status_code=404)
    lines = conn.execute(
        """SELECT l.*, p.name AS product_name, p.sku, p.unit
           FROM inventory_count_line l JOIN inventory_product p ON p.id = l.product_id
           WHERE l.count_session_id = ? ORDER BY p.name COLLATE NOCASE""",
        (session_id,),
    ).fetchall()
    return request.app.state.templates.TemplateResponse(
        request=request,
        name="inventory_count.html",
        context={
            "actor": actor,
            "session": session,
            "lines": lines,
            "format_quantity": format_quantity_milli,
            "can_adjust": actor.has_permission(Permission.ADJUST_INVENTORY),
            "can_approve": actor.has_permission(Permission.APPROVE_INVENTORY_ADJUSTMENTS),
            "error": request.query_params.get("error", ""),
            "toast": request.query_params.get("toast", ""),
        },
    )


@router.post("/warehouses")
def create_inventory_warehouse(
    code: str = Form(...),
    name: str = Form(...),
    address: str = Form(""),
    actor: User = Depends(require_permission(Permission.VIEW_INVENTORY)),
    service: InventoryOperationsService = Depends(get_inventory_operations_service),
) -> RedirectResponse:
    try:
        service.create_warehouse(actor, code, name, address)
    except DomainError as exc:
        return RedirectResponse(
            url=f"/inventory/workspace?error={quote(exc.message, safe='')}",
            status_code=status.HTTP_303_SEE_OTHER,
        )
    return RedirectResponse(
        url="/inventory/workspace?toast=warehouse-created",
        status_code=status.HTTP_303_SEE_OTHER,
    )


@router.post("/suppliers")
def create_inventory_supplier(
    name: str = Form(...),
    code: str = Form(""),
    tax_id: str = Form(""),
    phone: str = Form(""),
    email: str = Form(""),
    address: str = Form(""),
    notes: str = Form(""),
    actor: User = Depends(require_permission(Permission.VIEW_INVENTORY)),
    service: InventoryOperationsService = Depends(get_inventory_operations_service),
) -> RedirectResponse:
    try:
        service.create_supplier(
            actor,
            name,
            code=code,
            tax_id=tax_id,
            phone=phone,
            email=email,
            address=address,
            notes=notes,
        )
    except DomainError as exc:
        return RedirectResponse(
            url=f"/inventory/workspace?error={quote(exc.message, safe='')}",
            status_code=status.HTTP_303_SEE_OTHER,
        )
    return RedirectResponse(
        url="/inventory/workspace?toast=supplier-created",
        status_code=status.HTTP_303_SEE_OTHER,
    )


@router.post("/purchase-orders")
def create_inventory_purchase_order(
    supplier_id: int = Form(...),
    warehouse_id: int = Form(...),
    product_id: int = Form(...),
    quantity: str = Form(...),
    unit_cost_amount: str = Form(...),
    currency: str = Form("USD"),
    exchange_rate: str = Form("1"),
    document_reference: str = Form(""),
    notes: str = Form(""),
    idempotency_key: str = Form(...),
    actor: User = Depends(require_permission(Permission.VIEW_INVENTORY)),
    service: InventoryOperationsService = Depends(get_inventory_operations_service),
) -> RedirectResponse:
    try:
        service.create_purchase_order(
            actor,
            supplier_id,
            warehouse_id,
            currency,
            exchange_rate,
            [(product_id, quantity, unit_cost_amount)],
            document_reference=document_reference,
            notes=notes,
            idempotency_key=idempotency_key,
        )
    except DomainError as exc:
        return RedirectResponse(
            url=f"/inventory/workspace?error={quote(exc.message, safe='')}",
            status_code=status.HTTP_303_SEE_OTHER,
        )
    return RedirectResponse(
        url="/inventory/workspace?toast=purchase-order-created",
        status_code=status.HTTP_303_SEE_OTHER,
    )


@router.post("/purchase-orders/{order_id}/send")
def send_inventory_purchase_order(
    order_id: int,
    actor: User = Depends(require_permission(Permission.VIEW_INVENTORY)),
    service: InventoryOperationsService = Depends(get_inventory_operations_service),
) -> RedirectResponse:
    try:
        service.send_purchase_order(actor, order_id)
    except DomainError as exc:
        return RedirectResponse(
            url=f"/inventory/workspace?error={quote(exc.message, safe='')}",
            status_code=status.HTTP_303_SEE_OTHER,
        )
    return RedirectResponse(
        url="/inventory/workspace?toast=purchase-order-sent",
        status_code=status.HTTP_303_SEE_OTHER,
    )


@router.post("/purchase-orders/{order_id}/receive")
def receive_inventory_purchase_order(
    order_id: int,
    line_ids: list[int] = Form(...),
    quantities: list[str] = Form(...),
    lot_numbers: list[str] = Form(...),
    expiry_dates: list[str] = Form(...),
    idempotency_key: str = Form(...),
    actor: User = Depends(require_permission(Permission.VIEW_INVENTORY)),
    service: InventoryOperationsService = Depends(get_inventory_operations_service),
) -> RedirectResponse:
    if not (len(line_ids) == len(quantities) == len(lot_numbers) == len(expiry_dates)):
        return RedirectResponse(
            url="/inventory/workspace?error=La%20recepci%C3%B3n%20est%C3%A1%20incompleta",
            status_code=status.HTTP_303_SEE_OTHER,
        )
    try:
        service.receive_purchase_order(
            actor, order_id,
            list(zip(line_ids, quantities, lot_numbers, expiry_dates, strict=True)),
            idempotency_key,
        )
    except DomainError as exc:
        return RedirectResponse(
            url=f"/inventory/workspace?error={quote(exc.message, safe='')}",
            status_code=status.HTTP_303_SEE_OTHER,
        )
    return RedirectResponse(
        url="/inventory/workspace?toast=purchase-order-received",
        status_code=status.HTTP_303_SEE_OTHER,
    )


@router.post("/purchase-orders/{order_id}/close")
def close_inventory_purchase_order(
    order_id: int,
    actor: User = Depends(require_permission(Permission.VIEW_INVENTORY)),
    service: InventoryOperationsService = Depends(get_inventory_operations_service),
) -> RedirectResponse:
    try:
        service.close_purchase_order(actor, order_id)
    except DomainError as exc:
        return RedirectResponse(
            url=f"/inventory/workspace?error={quote(exc.message, safe='')}",
            status_code=status.HTTP_303_SEE_OTHER,
        )
    return RedirectResponse(
        url="/inventory/workspace?toast=purchase-order-closed",
        status_code=status.HTTP_303_SEE_OTHER,
    )


@router.post("/products/{product_id}/unit-conversions")
def create_inventory_unit_conversion(
    product_id: int,
    unit_name: str = Form(...),
    base_quantity: str = Form(...),
    barcode: str = Form(""),
    actor: User = Depends(require_permission(Permission.MANAGE_INVENTORY)),
    service: InventoryOperationsService = Depends(get_inventory_operations_service),
) -> RedirectResponse:
    try:
        service.create_unit_conversion(actor, product_id, unit_name, base_quantity, barcode)
    except DomainError as exc:
        return RedirectResponse(
            url=f"/inventory/catalog/{product_id}?error={quote(exc.message, safe='')}",
            status_code=status.HTTP_303_SEE_OTHER,
        )
    return RedirectResponse(
        url=f"/inventory/catalog/{product_id}?toast=unit-conversion-created",
        status_code=status.HTTP_303_SEE_OTHER,
    )


@router.get("/reports/valuation", response_class=HTMLResponse)
def inventory_valuation_report(
    request: Request,
    warehouse_id: int | None = Query(None, ge=1),
    category_id: int | None = Query(None, ge=1),
    ves_per_usd: str = Query("1", max_length=32),
    actor: User = Depends(require_permission(Permission.VIEW_INVENTORY_REPORTS)),
    service: InventoryOperationsService = Depends(get_inventory_operations_service),
    catalog: InventoryService = Depends(get_inventory_service),
) -> Any:
    rows = service.valuation(
        actor, warehouse_id=warehouse_id, category_id=category_id, ves_per_usd=ves_per_usd
    )
    return request.app.state.templates.TemplateResponse(
        request=request,
        name="inventory_valuation_report.html",
        context={
            "actor": actor,
            "rows": rows,
            "warehouses": service.list_warehouses(actor),
            "categories": catalog.list_categories(actor),
            "selected_warehouse": warehouse_id,
            "selected_category": category_id,
            "ves_per_usd": ves_per_usd,
            "total_usd": f"{sum(Decimal(str(row['total_usd'])) for row in rows):.2f}",
            "total_ves": f"{sum(Decimal(str(row['total_ves'])) for row in rows):.2f}",
        },
    )


@router.get("/reports/valuation.xlsx")
def export_inventory_valuation_xlsx(
    warehouse_id: int | None = Query(None, ge=1),
    category_id: int | None = Query(None, ge=1),
    ves_per_usd: str = Query("1", max_length=32),
    actor: User = Depends(require_permission(Permission.VIEW_INVENTORY_REPORTS)),
    service: InventoryOperationsService = Depends(get_inventory_operations_service),
) -> Response:
    rows = service.valuation(
        actor, warehouse_id=warehouse_id, category_id=category_id, ves_per_usd=ves_per_usd
    )
    headers = [
        "Producto",
        "SKU",
        "Categoría",
        "Almacén",
        "Existencia",
        "Unidad",
        "Costo unitario USD",
        "Valor USD",
        "Valor Bs",
    ]
    data = [
        [
            _safe_csv_cell(row["product"]),
            _safe_csv_cell(row["sku"]),
            _safe_csv_cell(row["category"]),
            _safe_csv_cell(row["warehouse"]),
            str(row["quantity"]),
            _safe_csv_cell(row["unit"]),
            str(row["unit_cost_usd"]),
            str(row["total_usd"]),
            str(row["total_ves"]),
        ]
        for row in rows
    ]
    return Response(
        content=build_xlsx(headers, data),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": 'attachment; filename="tawara-valorizacion.xlsx"'},
    )


@router.get("/reports/kardex.csv")
def export_inventory_kardex_csv(
    product_id: int | None = Query(None, ge=1),
    warehouse_id: int | None = Query(None, ge=1),
    movement_type: str | None = Query(None, max_length=40),
    start_date: str | None = Query(None, max_length=10),
    end_date: str | None = Query(None, max_length=10),
    actor: User = Depends(require_permission(Permission.VIEW_INVENTORY_REPORTS)),
    service: InventoryOperationsService = Depends(get_inventory_operations_service),
) -> StreamingResponse:
    from datetime import date

    for value in (start_date, end_date):
        if value:
            try:
                date.fromisoformat(value)
            except ValueError as exc:
                raise DomainError("Las fechas deben usar AAAA-MM-DD.") from exc
    if start_date and end_date and start_date > end_date:
        raise DomainError("La fecha inicial no puede superar la fecha final.")
    rows = service.list_ledger(
        actor,
        product_id=product_id,
        warehouse_id=warehouse_id,
        movement_type=movement_type,
        start_date=start_date,
        end_date=(
            date.fromisoformat(end_date).isoformat() + "T23:59:59.999999" if end_date else None
        ),
        limit=1000,
    )
    include_costs = actor.has_permission(Permission.VIEW_INVENTORY_COSTS)
    output = io.StringIO(newline="")
    output.write("\ufeff")
    writer = csv.writer(output, lineterminator="\r\n")
    headers = [
        "Fecha",
        "Producto",
        "SKU",
        "Almacén",
        "Tipo",
        "Cantidad",
        "Saldo anterior",
        "Saldo posterior",
        "Motivo",
        "Documento",
        "Usuario",
    ]
    if include_costs:
        headers.extend(["Costo unitario USD", "Moneda", "Tasa"])
    writer.writerow(headers)
    for row in rows:
        values = [
            _safe_csv_cell(row["created_at_utc"]),
            _safe_csv_cell(row["product_name"]),
            _safe_csv_cell(row["sku"]),
            _safe_csv_cell(row["warehouse_name"]),
            _safe_csv_cell(row["movement_type"]),
            format_quantity_milli(int(row["quantity_milli"])),
            format_quantity_milli(int(row["stock_before_milli"])),
            format_quantity_milli(int(row["stock_after_milli"])),
            _safe_csv_cell(row["reason"]),
            _safe_csv_cell(row["reference_document"]),
            _safe_csv_cell(row["display_name"] or row["username"] or "Sistema"),
        ]
        if include_costs:
            unit_cost = row["unit_cost_usd_micros"]
            values.extend(
                [
                    str(Decimal(int(unit_cost or 0)) / Decimal(1_000_000)),
                    str(row["currency"] or ""),
                    str(row["exchange_rate"] or ""),
                ]
            )
        writer.writerow(values)
    return StreamingResponse(
        iter([output.getvalue()]),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="tawara-kardex.csv"'},
    )


@router.get("/reports/kardex.xlsx")
def export_inventory_kardex_xlsx(
    product_id: int | None = Query(None, ge=1),
    warehouse_id: int | None = Query(None, ge=1),
    movement_type: str | None = Query(None, max_length=40),
    start_date: str | None = Query(None, max_length=10),
    end_date: str | None = Query(None, max_length=10),
    actor: User = Depends(require_permission(Permission.VIEW_INVENTORY_REPORTS)),
    service: InventoryOperationsService = Depends(get_inventory_operations_service),
) -> Response:
    from datetime import date

    for value in (start_date, end_date):
        if value:
            try:
                date.fromisoformat(value)
            except ValueError as exc:
                raise DomainError("Las fechas deben usar AAAA-MM-DD.") from exc
    if start_date and end_date and start_date > end_date:
        raise DomainError("La fecha inicial no puede superar la fecha final.")
    rows = service.list_ledger(
        actor,
        product_id=product_id,
        warehouse_id=warehouse_id,
        movement_type=movement_type,
        start_date=start_date,
        end_date=(
            date.fromisoformat(end_date).isoformat() + "T23:59:59.999999"
            if end_date else None
        ),
        limit=1000,
    )
    headers = [
        "Fecha",
        "Producto",
        "SKU",
        "Almacén",
        "Tipo",
        "Cantidad",
        "Saldo anterior",
        "Saldo posterior",
        "Motivo",
        "Documento",
        "Usuario",
    ]
    include_costs = actor.has_permission(Permission.VIEW_INVENTORY_COSTS)
    if include_costs:
        headers.extend(["Costo unitario USD", "Moneda", "Tasa"])
    data: list[list[str]] = []
    for row in rows:
        values = [
            _safe_csv_cell(row["created_at_utc"]),
            _safe_csv_cell(row["product_name"]),
            _safe_csv_cell(row["sku"]),
            _safe_csv_cell(row["warehouse_name"]),
            _safe_csv_cell(row["movement_type"]),
            format_quantity_milli(int(row["quantity_milli"])),
            format_quantity_milli(int(row["stock_before_milli"])),
            format_quantity_milli(int(row["stock_after_milli"])),
            _safe_csv_cell(row["reason"]),
            _safe_csv_cell(row["reference_document"]),
            _safe_csv_cell(row["display_name"] or row["username"] or "Sistema"),
        ]
        if include_costs:
            values.extend(
                [
                    str(Decimal(int(row["unit_cost_usd_micros"] or 0)) / Decimal(1_000_000)),
                    str(row["currency"] or ""),
                    str(row["exchange_rate"] or ""),
                ]
            )
        data.append(values)
    return Response(
        content=build_xlsx(headers, data),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": 'attachment; filename="tawara-kardex.xlsx"'},
    )
