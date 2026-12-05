"""Rutas del catálogo y control de existencias."""

import csv
import io
import uuid
from decimal import Decimal
from typing import Any
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Form, Query, Request, UploadFile, status
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, StreamingResponse

from tawar.application.services.inventory import UNITS, InventoryService, format_quantity_milli
from tawar.domain.auth import Permission, User
from tawar.domain.errors import DomainError
from tawar.interfaces.web.deps import get_inventory_service, require_permission

router = APIRouter(prefix="/inventory")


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
            url="/inventory/catalog?error=El%20archivo%20supera%20el%20l%C3%ADmite%20de%20100%20KB.",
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
) -> Any:
    product = service.get_product(actor, product_id)
    movements = service.movements(actor, product_id)
    return request.app.state.templates.TemplateResponse(
        request=request,
        name="inventory_product.html",
        context={
            "actor": actor,
            "product": product,
            "movements": movements,
            "categories": service.list_categories(actor),
            "units": UNITS,
            "format_quantity": format_quantity_milli,
            "error": request.query_params.get("error", ""),
            "toast": request.query_params.get("toast", ""),
            "can_manage": actor.has_permission(Permission.MANAGE_INVENTORY),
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
        service.record_movement(
            actor, product_id, movement_type, quantity, reason, idempotency_key
        )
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
    actor: User = Depends(require_permission(Permission.MANAGE_INVENTORY)),
    service: InventoryService = Depends(get_inventory_service),
) -> RedirectResponse:
    try:
        service.create_category(actor, name)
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
