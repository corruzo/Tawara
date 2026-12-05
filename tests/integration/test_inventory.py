"""Pruebas de integración del catálogo y los movimientos de inventario."""

from tawar.domain.auth import Role
from tawar.infrastructure.repositories.user import SqliteUserRepository
from tawar.infrastructure.security.hasher import hash_secret


def _login_owner(client, csrf_post, db_connection):
    owner = SqliteUserRepository(db_connection).create(
        "dueno", Role.OWNER, hash_secret("strongOwnerPassword!"), display_name="Dueño"
    )
    response = csrf_post(
        "/login/owner",
        data={"username": owner.username, "password": "strongOwnerPassword!"},
        follow_redirects=False,
    )
    assert response.status_code == 303
    return owner


def test_catalog_is_visible_and_product_stock_workflow_is_connected(
    client, csrf_post, db_connection
):
    _login_owner(client, csrf_post, db_connection)

    home = client.get("/")
    assert home.status_code == 200
    assert 'href="/inventory/catalog"' in home.text
    assert "Catálogo" in home.text

    catalog = client.get("/inventory/catalog")
    assert catalog.status_code == 200
    assert "Nuevo producto" in catalog.text
    assert 'id="inventory-live-region"' in catalog.text
    assert "data-toast-message" in client.get("/inventory/catalog?toast=product-created").text

    created = csrf_post(
        "/inventory/catalog/create",
        data={
            "name": "Cerveza Lager 330 ml",
            "sku": "CER-330",
            "barcode": "7501234567890",
            "category": "Cervezas",
            "unit": "botella",
            "initial_stock": "24",
            "minimum_stock": "6",
        },
        follow_redirects=False,
    )
    assert created.status_code == 303
    assert created.headers["location"].endswith("toast=product-created")
    assert (
        db_connection.execute(
            "SELECT COUNT(*) FROM realtime_event WHERE topic = 'inventory' "
            "AND event_type = 'inventory.changed'"
        ).fetchone()[0]
        == 1
    )

    catalog = client.get("/inventory/catalog")
    assert "Cerveza Lager 330 ml" in catalog.text
    assert "<strong>24</strong>" in catalog.text
    assert "<small>botella</small>" in catalog.text
    assert catalog.text.count('id="movement-modal"') == 1
    assert 'data-modal-open="movement-modal"' in catalog.text
    assert "data-stock-movement" in catalog.text
    assert "data-movement-form" in catalog.text

    product = db_connection.execute(
        "SELECT id, stock_milli FROM inventory_product WHERE sku = 'CER-330'"
    ).fetchone()
    assert product["stock_milli"] == 24000

    moved = csrf_post(
        f"/inventory/catalog/{product['id']}/movement",
        data={"movement_type": "out", "quantity": "3", "reason": "Venta de prueba"},
        follow_redirects=False,
    )
    assert moved.status_code == 303

    updated = db_connection.execute(
        "SELECT stock_milli FROM inventory_product WHERE id = ?", (product["id"],)
    ).fetchone()
    assert updated["stock_milli"] == 21000

    movement_count = db_connection.execute(
        "SELECT COUNT(*) FROM inventory_movement WHERE product_id = ?", (product["id"],)
    ).fetchone()[0]
    assert movement_count == 2

    detail = client.get(f"/inventory/catalog/{product['id']}")
    assert detail.status_code == 200
    assert "21 botella" in detail.text
    assert "21.000" not in detail.text
    assert 'data-modal-open="edit-product-modal"' in detail.text
    assert f'name="return_to" value="/inventory/catalog/{product["id"]}"' in detail.text
    assert "Historial de movimientos" in detail.text
    assert "inventory-workspace.css?v=8" in detail.text
    assert "<time datetime=" in detail.text
    assert "Venta de prueba" in detail.text
    assert "Existencia inicial" in detail.text

    rejected = csrf_post(
        f"/inventory/catalog/{product['id']}/movement",
        data={"movement_type": "out", "quantity": "22", "reason": "Salida excesiva"},
        follow_redirects=False,
    )
    assert rejected.status_code == 303
    assert "error=" in rejected.headers["location"]
    stock_after_rejected = db_connection.execute(
        "SELECT stock_milli FROM inventory_product WHERE id = ?", (product["id"],)
    ).fetchone()
    assert stock_after_rejected["stock_milli"] == 21000

    adjusted = csrf_post(
        f"/inventory/catalog/{product['id']}/movement",
        data={"movement_type": "adjustment", "quantity": "0", "reason": "Conteo físico"},
        follow_redirects=False,
    )
    assert adjusted.status_code == 303
    stock_after_adjustment = db_connection.execute(
        "SELECT stock_milli FROM inventory_product WHERE id = ?", (product["id"],)
    ).fetchone()
    assert stock_after_adjustment["stock_milli"] == 0


def test_cashier_can_view_catalog_but_cannot_create_products(client, csrf_post, db_connection):
    cashier = SqliteUserRepository(db_connection).create(
        "cajero", Role.CASHIER, hash_secret("8492"), display_name="Cajero"
    )
    SqliteUserRepository(db_connection).create(
        "dueno", Role.OWNER, hash_secret("strongOwnerPassword!")
    )
    login = csrf_post(
        "/login/staff",
        data={"user_id": cashier.id, "pin": "8492"},
        follow_redirects=False,
    )
    assert login.status_code == 303

    catalog = client.get("/inventory/catalog")
    assert catalog.status_code == 200
    assert "Catálogo" in catalog.text
    assert "Nuevo producto" not in catalog.text

    export_denied = client.get("/inventory/catalog/export")
    assert export_denied.status_code == 403

    denied = csrf_post(
        "/inventory/catalog/create",
        data={
            "name": "Producto no autorizado",
            "unit": "unidad",
        },
        follow_redirects=False,
    )
    assert denied.status_code in {302, 303, 307, 403}
    assert db_connection.execute("SELECT COUNT(*) FROM inventory_product").fetchone()[0] == 0


def test_category_management_preserves_products_and_low_stock_filter(
    client, csrf_post, db_connection
):
    _login_owner(client, csrf_post, db_connection)

    created = csrf_post(
        "/inventory/categories/create",
        data={"name": "  Bebidas  "},
        follow_redirects=False,
    )
    assert created.status_code == 303
    category = db_connection.execute(
        "SELECT id, name FROM inventory_category WHERE name = 'Bebidas'"
    ).fetchone()
    assert category["name"] == "Bebidas"

    product_response = csrf_post(
        "/inventory/catalog/create",
        data={
            "name": "Agua mineral",
            "sku": "AGUA-01",
            "category": "Bebidas",
            "unit": "botella",
            "initial_stock": "2",
            "minimum_stock": "5",
        },
        follow_redirects=False,
    )
    assert product_response.status_code == 303

    catalog = client.get("/inventory/catalog")
    assert "Bebidas" in catalog.text
    assert "Agua mineral" in catalog.text
    assert catalog.text.count('id="category-products-modal"') == 1
    assert "data-category-browse" in catalog.text
    assert catalog.text.count('class="app-modal category-products-modal"') == 1
    assert "data-category-product-row" not in catalog.text

    category_products = client.get(f"/inventory/categories/{category['id']}/products")
    assert category_products.status_code == 200
    category_payload = category_products.json()
    assert category_payload["category"] == "Bebidas"
    assert category_payload["count"] == 1
    assert category_payload["products"][0]["name"] == "Agua mineral"
    assert category_payload["products"][0]["stock"] == "2"
    assert category_payload["products"][0]["active"] is True
    assert "no-store" in category_products.headers["cache-control"]

    missing_category = client.get("/inventory/categories/9999/products")
    assert missing_category.status_code == 404

    low_stock = client.get("/inventory/catalog?stock=low")
    assert low_stock.status_code == 200
    assert "Agua mineral" in low_stock.text

    renamed = csrf_post(
        f"/inventory/categories/{category['id']}/rename",
        data={"name": "Aguas"},
        follow_redirects=False,
    )
    assert renamed.status_code == 303
    linked_product = db_connection.execute(
        """
        SELECT c.name AS category_name
        FROM inventory_product p
        JOIN inventory_category c ON c.id = p.category_id
        WHERE p.sku = 'AGUA-01'
        """
    ).fetchone()
    assert linked_product["category_name"] == "Aguas"

    deactivated = csrf_post(
        f"/inventory/categories/{category['id']}/status",
        data={"active": "false"},
        follow_redirects=False,
    )
    assert deactivated.status_code == 303
    stored = db_connection.execute(
        "SELECT active FROM inventory_category WHERE id = ?", (category["id"],)
    ).fetchone()
    assert stored["active"] == 0

    reactivated = csrf_post(
        f"/inventory/categories/{category['id']}/status",
        data={"active": "true"},
        follow_redirects=False,
    )
    assert reactivated.status_code == 303
    stored = db_connection.execute(
        "SELECT active FROM inventory_category WHERE id = ?", (category["id"],)
    ).fetchone()
    assert stored["active"] == 1


def test_product_can_be_edited_without_changing_stock_or_movement_history(
    client, csrf_post, db_connection
):
    _login_owner(client, csrf_post, db_connection)
    csrf_post(
        "/inventory/catalog/create",
        data={
            "name": "Refresco",
            "sku": "REF-01",
            "category": "Bebidas",
            "unit": "botella",
            "initial_stock": "12",
            "minimum_stock": "3",
        },
        follow_redirects=False,
    )
    product = db_connection.execute(
        "SELECT id FROM inventory_product WHERE sku = 'REF-01'"
    ).fetchone()
    response = csrf_post(
        f"/inventory/catalog/{product['id']}/edit",
        data={
            "name": "Refresco familiar",
            "sku": "REF-02",
            "barcode": "123456789",
            "category": "Gaseosas",
            "unit": "botella",
            "minimum_stock": "4",
        },
        follow_redirects=False,
    )
    assert response.status_code == 303
    stored = db_connection.execute(
        "SELECT * FROM inventory_product WHERE id = ?", (product["id"],)
    ).fetchone()
    assert stored["name"] == "Refresco familiar"
    assert stored["sku"] == "REF-02"
    assert stored["stock_milli"] == 12000
    assert stored["minimum_stock_milli"] == 4000
    movement_count = db_connection.execute(
        "SELECT COUNT(*) FROM inventory_movement WHERE product_id = ?",
        (product["id"],),
    ).fetchone()[0]
    assert movement_count == 1
    detail = client.get(f"/inventory/catalog/{product['id']}")
    assert detail.status_code == 200
    assert "Editar producto" in detail.text


def test_csv_import_requires_preview_and_creates_products_with_opening_movements(
    client, csrf_post, db_connection
):
    _login_owner(client, csrf_post, db_connection)
    csv_content = (
        "name,sku,barcode,category,unit,stock,minimum_stock\n"
        "Agua 500 ml,AGUA-500,759000001,Bebidas,botella,24,6\n"
        "Papas 150 g,PAPAS-150,759000002,Snacks,paquete,12,4\n"
    )
    preview = csrf_post(
        "/inventory/catalog/import/preview",
        files={"file": ("productos.csv", csv_content, "text/csv")},
    )
    assert preview.status_code == 200
    assert "Revisar importación" in preview.text
    assert "inventory-workspace.css?v=8" in preview.text
    assert "Agua 500 ml" in preview.text
    assert "No se ha guardado ningún producto todavía" in preview.text
    assert db_connection.execute("SELECT COUNT(*) FROM inventory_product").fetchone()[0] == 0

    imported = csrf_post(
        "/inventory/catalog/import",
        data={"csv_content": csv_content},
        follow_redirects=False,
    )
    assert imported.status_code == 303
    assert "imported-2" in imported.headers["location"]
    products = db_connection.execute(
        "SELECT name, stock_milli FROM inventory_product ORDER BY name"
    ).fetchall()
    assert [(row["name"], row["stock_milli"]) for row in products] == [
        ("Agua 500 ml", 24000),
        ("Papas 150 g", 12000),
    ]
    assert (
        db_connection.execute(
            "SELECT COUNT(*) FROM inventory_movement WHERE movement_type = 'opening'"
        ).fetchone()[0]
        == 2
    )
    assert db_connection.execute("SELECT COUNT(*) FROM inventory_category").fetchone()[0] == 2


def test_csv_import_preview_blocks_duplicate_codes_and_import_is_atomic(
    client, csrf_post, db_connection
):
    _login_owner(client, csrf_post, db_connection)
    csrf_post(
        "/inventory/catalog/create",
        data={
            "name": "Producto existente",
            "sku": "DUP-01",
            "unit": "unidad",
            "initial_stock": "0",
            "minimum_stock": "0",
        },
        follow_redirects=False,
    )
    csv_content = (
        "name,sku,unit,stock,minimum_stock\n"
        "Producto nuevo,NUEVO-01,unidad,5,1\n"
        "Producto duplicado,DUP-01,unidad,3,1\n"
    )
    preview = csrf_post(
        "/inventory/catalog/import/preview",
        files={"file": ("productos.csv", csv_content, "text/csv")},
    )
    assert preview.status_code == 200
    assert "Fila 3: código interno duplicado." in preview.text
    assert "La importación está bloqueada" in preview.text

    rejected = csrf_post(
        "/inventory/catalog/import",
        data={"csv_content": csv_content},
        follow_redirects=False,
    )
    assert rejected.status_code == 303
    assert db_connection.execute("SELECT COUNT(*) FROM inventory_product").fetchone()[0] == 1


def test_catalog_category_filter_and_csv_export_are_consistent(client, csrf_post, db_connection):
    _login_owner(client, csrf_post, db_connection)
    for name, sku, category_name in (
        ("Agua mineral", "AGUA-TEST", "Bebidas"),
        ("Papas fritas", "PAPAS-TEST", "Snacks"),
    ):
        response = csrf_post(
            "/inventory/catalog/create",
            data={
                "name": name,
                "sku": sku,
                "category": category_name,
                "unit": "unidad",
                "initial_stock": "8",
                "minimum_stock": "2",
            },
            follow_redirects=False,
        )
        assert response.status_code == 303

    category = db_connection.execute(
        "SELECT id FROM inventory_category WHERE name = 'Bebidas'"
    ).fetchone()
    filtered = client.get(f"/inventory/catalog?category_id={category['id']}")
    assert filtered.status_code == 200
    products_panel = filtered.text.split('id="inventory-panel-products"', 1)[1].split(
        "</section>", 1
    )[0]
    assert "Agua mineral" in products_panel
    assert "Papas fritas" not in products_panel

    exported = client.get(f"/inventory/catalog/export?category_id={category['id']}")
    assert exported.status_code == 200
    assert "text/csv" in exported.headers["content-type"]
    assert "Agua mineral" in exported.text
    assert "Papas fritas" not in exported.text
    assert "minimum_stock" in exported.text


def test_archiving_product_preserves_stock_history_and_can_be_reversed(
    client, csrf_post, db_connection
):
    _login_owner(client, csrf_post, db_connection)
    csrf_post(
        "/inventory/catalog/create",
        data={
            "name": "Producto para archivar",
            "sku": "ARCH-01",
            "unit": "unidad",
            "initial_stock": "5",
            "minimum_stock": "1",
        },
        follow_redirects=False,
    )
    product = db_connection.execute(
        "SELECT id FROM inventory_product WHERE sku = 'ARCH-01'"
    ).fetchone()
    archived = csrf_post(
        f"/inventory/catalog/{product['id']}/status",
        data={"active": "false"},
        follow_redirects=False,
    )
    assert archived.status_code == 303
    stored = db_connection.execute(
        "SELECT active, stock_milli FROM inventory_product WHERE id = ?",
        (product["id"],),
    ).fetchone()
    assert stored["active"] == 0
    assert stored["stock_milli"] == 5000
    assert (
        db_connection.execute(
            "SELECT COUNT(*) FROM inventory_movement WHERE product_id = ?",
            (product["id"],),
        ).fetchone()[0]
        == 1
    )

    restored = csrf_post(
        f"/inventory/catalog/{product['id']}/status",
        data={"active": "true"},
        follow_redirects=False,
    )
    assert restored.status_code == 303
    assert (
        db_connection.execute(
            "SELECT active FROM inventory_product WHERE id = ?", (product["id"],)
        ).fetchone()["active"]
        == 1
    )


def test_catalog_displays_category_product_modal_and_segmented_sections(
    client, csrf_post, db_connection
):
    _login_owner(client, csrf_post, db_connection)
    csrf_post(
        "/inventory/catalog/create",
        data={
            "name": "Agua",
            "sku": "AGUA-MODAL",
            "category": "Bebidas",
            "unit": "botella",
            "initial_stock": "9",
            "minimum_stock": "2",
        },
        follow_redirects=False,
    )
    response = client.get("/inventory/catalog")
    assert response.status_code == 200
    assert 'data-inventory-tab="products"' in response.text
    assert 'data-inventory-tab="categories"' in response.text
    assert response.text.count('id="category-products-modal"') == 1
    assert "data-category-browse" in response.text
    assert "Agua" in response.text
    category = db_connection.execute(
        "SELECT id FROM inventory_category WHERE name = 'Bebidas'"
    ).fetchone()
    assert category is not None
    products_response = client.get(f"/inventory/categories/{category['id']}/products")
    assert products_response.status_code == 200
    assert products_response.json()["products"][0]["stock"] == "9"
    assert products_response.json()["products"][0]["unit"] == "botella"


def test_catalog_edit_action_opens_modal_and_returns_to_catalog(client, csrf_post, db_connection):
    _login_owner(client, csrf_post, db_connection)
    csrf_post(
        "/inventory/catalog/create",
        data={
            "name": "Producto editable",
            "sku": "EDIT-MODAL",
            "unit": "botella",
            "initial_stock": "9",
            "minimum_stock": "2",
        },
        follow_redirects=False,
    )
    product = db_connection.execute(
        "SELECT id FROM inventory_product WHERE sku = 'EDIT-MODAL'"
    ).fetchone()
    product_id = product["id"]

    catalog = client.get("/inventory/catalog")
    assert catalog.status_code == 200
    assert 'data-modal-open="edit-product-modal"' in catalog.text
    assert 'id="edit-product-modal"' in catalog.text
    assert 'action="/inventory/catalog/0/edit"' in catalog.text
    assert f'data-product-id="{product_id}"' in catalog.text
    assert "data-product-edit" in catalog.text
    assert 'aria-label="Más acciones para Producto editable"' in catalog.text
    assert '<circle cx="12" cy="5" r="1"' in catalog.text
    assert 'name="return_to" value="/inventory/catalog"' in catalog.text
    assert f'href="/inventory/catalog/{product_id}">Editar</a>' not in catalog.text

    updated = csrf_post(
        f"/inventory/catalog/{product_id}/edit",
        data={
            "name": "Producto actualizado",
            "sku": "EDIT-MODAL-2",
            "unit": "botella",
            "minimum_stock": "3",
            "return_to": "/inventory/catalog",
        },
        follow_redirects=False,
    )
    assert updated.status_code == 303
    assert updated.headers["location"] == "/inventory/catalog?toast=product-updated"


def test_quantity_formatter_removes_unnecessary_decimal_zeros_and_keeps_precision():
    from tawar.application.services.inventory import format_quantity_milli

    assert format_quantity_milli(9000) == "9"
    assert format_quantity_milli(1250) == "1,25"
    assert format_quantity_milli(1000000) == "1.000"


def test_adjustment_limit_and_missing_product_errors_are_actionable(
    client, csrf_post, db_connection
):
    _login_owner(client, csrf_post, db_connection)
    created = csrf_post(
        "/inventory/catalog/create",
        data={
            "name": "Producto con límite",
            "sku": "LIMIT-01",
            "unit": "unidad",
            "initial_stock": "8",
            "minimum_stock": "2",
        },
        follow_redirects=False,
    )
    assert created.status_code == 303
    product = db_connection.execute(
        "SELECT id FROM inventory_product WHERE sku = 'LIMIT-01'"
    ).fetchone()
    assert product is not None

    rejected = csrf_post(
        f"/inventory/catalog/{product['id']}/movement",
        data={
            "movement_type": "adjustment",
            "quantity": "1000000000",
            "reason": "Ajuste fuera de rango",
        },
        follow_redirects=False,
    )
    assert rejected.status_code == 303
    assert "error=" in rejected.headers["location"]
    stored = db_connection.execute(
        "SELECT stock_milli FROM inventory_product WHERE id = ?", (product["id"],)
    ).fetchone()
    assert stored["stock_milli"] == 8000
    assert (
        db_connection.execute(
            "SELECT COUNT(*) FROM inventory_movement WHERE product_id = ?", (product["id"],)
        ).fetchone()[0]
        == 1
    )

    missing = csrf_post(
        "/inventory/catalog/999999/status",
        data={"active": "false"},
        follow_redirects=False,
    )
    assert missing.status_code == 303
    assert "error=" in missing.headers["location"]


def test_repeated_stock_movement_request_is_applied_only_once(client, csrf_post, db_connection):
    _login_owner(client, csrf_post, db_connection)
    csrf_post(
        "/inventory/catalog/create",
        data={
            "name": "Producto con reintento",
            "sku": "RETRY-01",
            "unit": "unidad",
            "initial_stock": "8",
            "minimum_stock": "2",
        },
        follow_redirects=False,
    )
    product = db_connection.execute(
        "SELECT id FROM inventory_product WHERE sku = 'RETRY-01'"
    ).fetchone()
    assert product is not None
    movement = {
        "movement_type": "in",
        "quantity": "2",
        "reason": "Entrada con reintento",
        "idempotency_key": "retryable-movement-0001",
    }
    first = csrf_post(
        f"/inventory/catalog/{product['id']}/movement",
        data=movement,
        follow_redirects=False,
    )
    retry = csrf_post(
        f"/inventory/catalog/{product['id']}/movement",
        data=movement,
        follow_redirects=False,
    )
    assert first.status_code == 303
    assert retry.status_code == 303
    stock = db_connection.execute(
        "SELECT stock_milli FROM inventory_product WHERE id = ?", (product["id"],)
    ).fetchone()
    assert stock["stock_milli"] == 10000
    movements = db_connection.execute(
        "SELECT COUNT(*) FROM inventory_movement WHERE product_id = ?", (product["id"],)
    ).fetchone()[0]
    assert movements == 2
