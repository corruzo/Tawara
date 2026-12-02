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

    catalog = client.get("/inventory/catalog")
    assert "Cerveza Lager 330 ml" in catalog.text
    assert "24.000" in catalog.text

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
    assert "Historial de movimientos" in detail.text
    assert "Venta de prueba" in detail.text
    assert "Existencia inicial" in detail.text

    rejected = csrf_post(
        f"/inventory/catalog/{product['id']}/movement",
        data={"movement_type": "out", "quantity": "22", "reason": "Salida excesiva"},
        follow_redirects=False,
    )
    assert rejected.status_code == 400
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
