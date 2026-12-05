"""Integration tests for the enterprise inventory ledger and workflows."""

import sqlite3
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest

from tawar.application.services.inventory import InventoryService
from tawar.application.services.inventory_operations import InventoryOperationsService
from tawar.domain.auth import Role
from tawar.domain.errors import AuthorizationError, ValidationError
from tawar.infrastructure.db.connection import create_connection
from tawar.infrastructure.repositories.audit_log import SqliteAuditLog
from tawar.infrastructure.repositories.user import SqliteUserRepository
from tawar.infrastructure.security.hasher import hash_secret


def _actors(db_connection):
    users = SqliteUserRepository(db_connection)
    owner = users.create(
        "owner_inventory", Role.OWNER, hash_secret("strongOwnerPassword!"), display_name="Owner"
    )
    supervisor = users.create(
        "supervisor_inventory", Role.SUPERVISOR, hash_secret("925148"), display_name="Supervisor"
    )
    return owner, supervisor


def _services(db_connection, uow, fake_clock):
    audit = SqliteAuditLog(db_connection)
    catalog = InventoryService(db_connection, uow, fake_clock, audit)
    operations = InventoryOperationsService(db_connection, uow, fake_clock, audit)
    return catalog, operations


def _product(catalog, owner):
    return catalog.create_product(
        owner,
        name="Producto de prueba",
        sku="INV-TEST-01",
        barcode="750000000001",
        category="Pruebas",
        unit="unidad",
        initial_stock="0",
        minimum_stock="2",
    )


def _purchase(service, owner, product_id, key, quantity="10", cost="2"):
    return service.post_movement(
        owner,
        product_id=product_id,
        warehouse_id=1,
        movement_type="purchase_in",
        quantity=quantity,
        reason="Recepción de compra",
        idempotency_key=key,
        currency="USD",
        exchange_rate="1",
        unit_cost_amount=cost,
        reference_document="FACT-001",
    )


def test_weighted_average_cost_idempotency_and_reversal(db_connection, uow, fake_clock):
    owner, _ = _actors(db_connection)
    catalog, service = _services(db_connection, uow, fake_clock)
    product_id = _product(catalog, owner)

    first = _purchase(service, owner, product_id, "purchase-wac-1", "10", "2")
    repeated = _purchase(service, owner, product_id, "purchase-wac-1", "10", "2")
    assert repeated == first

    _purchase(service, owner, product_id, "purchase-wac-2", "10", "4")
    service.post_movement(
        owner,
        product_id=product_id,
        warehouse_id=1,
        movement_type="sale_out",
        quantity="5",
        reason="Venta",
        idempotency_key="sale-wac-1",
    )
    stock = db_connection.execute(
        """SELECT quantity_milli, average_cost_usd_micros FROM inventory_stock
           WHERE product_id = ? AND warehouse_id = 1""",
        (product_id,),
    ).fetchone()
    assert stock["quantity_milli"] == 15000
    assert stock["average_cost_usd_micros"] == 3_000_000

    sale = db_connection.execute(
        "SELECT * FROM inventory_ledger WHERE idempotency_key = 'sale-wac-1'"
    ).fetchone()
    assert sale["unit_cost_usd_micros"] == 3_000_000
    assert sale["currency"] == "USD"
    assert sale["exchange_rate"] == "1.000000"

    service.reverse_movement(owner, int(sale["id"]), "Reverso de venta", "reverse-sale-wac")
    after_reverse = db_connection.execute(
        "SELECT quantity_milli FROM inventory_stock WHERE product_id = ? AND warehouse_id = 1",
        (product_id,),
    ).fetchone()
    assert after_reverse["quantity_milli"] == 20000

    with pytest.raises(sqlite3.IntegrityError):
        db_connection.execute(
            "UPDATE inventory_ledger SET reason = 'alterado' WHERE id = ?", (first,)
        )
    with pytest.raises(sqlite3.IntegrityError):
        db_connection.execute("DELETE FROM inventory_ledger WHERE id = ?", (first,))


def test_negative_stock_is_blocked_by_default(db_connection, uow, fake_clock):
    owner, _ = _actors(db_connection)
    catalog, service = _services(db_connection, uow, fake_clock)
    product_id = _product(catalog, owner)

    with pytest.raises(ValidationError, match="existencias disponibles"):
        service.post_movement(
            owner,
            product_id=product_id,
            warehouse_id=1,
            movement_type="sale_out",
            quantity="1",
            reason="Salida sin existencia",
            idempotency_key="negative-stock-1",
        )
    stock = db_connection.execute(
        "SELECT quantity_milli FROM inventory_stock WHERE product_id = ?", (product_id,)
    ).fetchone()
    assert stock["quantity_milli"] == 0


def test_adjustment_requires_owner_approval(db_connection, uow, fake_clock):
    owner, supervisor = _actors(db_connection)
    catalog, service = _services(db_connection, uow, fake_clock)
    product_id = _product(catalog, owner)
    _purchase(service, owner, product_id, "adjustment-seed", "10", "1")

    request_id = service.request_adjustment(
        supervisor, product_id, 1, "6", "Diferencia del conteo", "adjustment-request-1"
    )
    with pytest.raises(AuthorizationError):
        service.review_adjustment(supervisor, request_id, True)

    movement_id = service.review_adjustment(owner, request_id, True)
    assert movement_id is not None
    stock = db_connection.execute(
        "SELECT quantity_milli FROM inventory_stock WHERE product_id = ?", (product_id,)
    ).fetchone()
    assert stock["quantity_milli"] == 6000
    status = db_connection.execute(
        "SELECT status FROM inventory_adjustment_request WHERE id = ?", (request_id,)
    ).fetchone()
    assert status["status"] == "approved"


def test_transfer_and_physical_count_apply_atomic_movements(db_connection, uow, fake_clock):
    owner, supervisor = _actors(db_connection)
    catalog, service = _services(db_connection, uow, fake_clock)
    product_id = _product(catalog, owner)
    _purchase(service, owner, product_id, "transfer-seed", "10", "1")
    destination_id = service.create_warehouse(owner, "BACK", "Almacén trasero")

    transfer_id = service.create_transfer(
        supervisor, 1, destination_id, [(product_id, "4")], "Reposición interna"
    )
    service.ship_transfer(supervisor, transfer_id)
    source = db_connection.execute(
        "SELECT quantity_milli FROM inventory_stock WHERE product_id = ? AND warehouse_id = 1",
        (product_id,),
    ).fetchone()
    assert source["quantity_milli"] == 6000

    service.receive_transfer(supervisor, transfer_id, [(1, "3")])
    destination = db_connection.execute(
        "SELECT quantity_milli FROM inventory_stock WHERE product_id = ? AND warehouse_id = ?",
        (product_id, destination_id),
    ).fetchone()
    assert destination["quantity_milli"] == 3000

    transfer_line = db_connection.execute(
        """SELECT shipped_quantity_milli, received_quantity_milli
           FROM inventory_transfer_line WHERE transfer_id = ?""",
        (transfer_id,),
    ).fetchone()
    assert transfer_line["shipped_quantity_milli"] == 4000
    assert transfer_line["received_quantity_milli"] == 3000

    count_id = service.create_count_session(supervisor, destination_id, "Conteo cíclico")
    service.record_count_line(supervisor, count_id, product_id, "5", "Dos unidades encontradas")
    service.submit_count(supervisor, count_id)
    with pytest.raises(AuthorizationError):
        service.approve_count(supervisor, count_id, True)
    service.approve_count(owner, count_id, True)

    counted = db_connection.execute(
        "SELECT quantity_milli FROM inventory_stock WHERE product_id = ? AND warehouse_id = ?",
        (product_id, destination_id),
    ).fetchone()
    assert counted["quantity_milli"] == 5000
    state = db_connection.execute(
        "SELECT status FROM inventory_count_session WHERE id = ?", (count_id,)
    ).fetchone()
    assert state["status"] == "approved"


def test_concurrent_sales_cannot_oversell_stock(temp_db_path, fake_clock):
    setup_conn = create_connection(temp_db_path)
    from tawar.infrastructure.db.migrator import Migrator
    from tawar.infrastructure.db.uow import SqliteUnitOfWork

    Migrator(setup_conn).run_migrations()
    owner = SqliteUserRepository(setup_conn).create(
        "concurrent_owner", Role.OWNER, hash_secret("strongOwnerPassword!"), display_name="Owner"
    )
    catalog, setup_service = _services(setup_conn, SqliteUnitOfWork(setup_conn), fake_clock)
    product_id = _product(catalog, owner)
    _purchase(setup_service, owner, product_id, "concurrent-seed", "10", "1")
    setup_conn.close()

    barrier = Barrier(2)

    def sell(key: str) -> str:
        conn = create_connection(temp_db_path)
        from tawar.infrastructure.db.uow import SqliteUnitOfWork

        service = InventoryOperationsService(
            conn, SqliteUnitOfWork(conn), fake_clock, SqliteAuditLog(conn)
        )
        barrier.wait()
        try:
            service.post_movement(
                owner,
                product_id=product_id,
                warehouse_id=1,
                movement_type="sale_out",
                quantity="7",
                reason="Venta concurrente",
                idempotency_key=key,
            )
            return "ok"
        except ValidationError:
            return "rejected"
        finally:
            conn.close()

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(sell, ("concurrent-sale-a", "concurrent-sale-b")))

    assert sorted(results) == ["ok", "rejected"]
    verify_conn = create_connection(temp_db_path)
    stock = verify_conn.execute(
        "SELECT quantity_milli FROM inventory_stock WHERE product_id = ?", (product_id,)
    ).fetchone()
    assert stock["quantity_milli"] == 3000
    assert (
        verify_conn.execute(
            "SELECT COUNT(*) FROM inventory_ledger WHERE movement_type = 'sale_out'"
        ).fetchone()[0]
        == 1
    )
    verify_conn.close()


def test_valuation_replenishment_abc_and_expiry_alerts(db_connection, uow, fake_clock):
    from datetime import timedelta

    owner, _ = _actors(db_connection)
    catalog, service = _services(db_connection, uow, fake_clock)
    moving_product = _product(catalog, owner)
    _purchase(service, owner, moving_product, "insight-purchase-1", "10", "2")
    service.post_movement(
        owner,
        product_id=moving_product,
        warehouse_id=1,
        movement_type="sale_out",
        quantity="5",
        reason="Consumo reciente",
        idempotency_key="insight-sale-1",
    )
    db_connection.execute(
        "UPDATE inventory_product SET reorder_point_milli = 6000 WHERE id = ?",
        (moving_product,),
    )

    slow_product = catalog.create_product(
        owner,
        name="Producto sin rotación",
        sku="INV-TEST-SLOW",
        barcode="750000000002",
        category="Pruebas",
        unit="unidad",
        initial_stock="0",
        minimum_stock="1",
    )
    _purchase(service, owner, slow_product, "insight-purchase-slow", "8", "3")

    lot_product = catalog.create_product(
        owner,
        name="Producto con lote",
        sku="INV-TEST-LOT",
        barcode="750000000003",
        category="Pruebas",
        unit="unidad",
        initial_stock="0",
        minimum_stock="1",
        track_lots=True,
    )
    expired_date = (fake_clock.now_utc().date() - timedelta(days=1)).isoformat()
    service.post_movement(
        owner,
        product_id=lot_product,
        warehouse_id=1,
        movement_type="purchase_in",
        quantity="4",
        reason="Recepción lote vencido",
        idempotency_key="insight-expired-lot",
        unit_cost_amount="1",
        lot_number="LOT-OLD",
        expiry_date=expired_date,
    )

    valuation = service.valuation(owner, ves_per_usd="50")
    moving_value = next(row for row in valuation if row["product_id"] == moving_product)
    assert moving_value["total_usd"] == "10.000000"
    assert moving_value["total_ves"] == "500.000000"

    rotation = service.rotation_analysis(owner)
    suggested = next(
        row for row in rotation["reorder_suggestions"] if row["product_id"] == moving_product
    )
    assert suggested["suggested_milli"] >= 1000
    assert any(row["product_id"] == slow_product for row in rotation["no_rotation"])
    assert any(row["product_id"] == moving_product for row in rotation["abc"])

    alerts = service.alerts(owner)
    assert any(row["lot_number"] == "LOT-OLD" for row in alerts["expired"])


def test_supplier_purchase_order_partial_receipt_and_close(db_connection, uow, fake_clock):
    owner, supervisor = _actors(db_connection)
    catalog, service = _services(db_connection, uow, fake_clock)
    product_id = _product(catalog, owner)
    supplier_id = service.create_supplier(
        owner, "Distribuidora de prueba", code="SUP-TEST", tax_id="J-12345678-9"
    )
    service.link_product_supplier(
        owner, product_id, supplier_id, supplier_sku="SUP-P-01", lead_time_days=5, preferred=True
    )
    order_id = service.create_purchase_order(
        supervisor,
        supplier_id,
        1,
        "USD",
        "1",
        [(product_id, "10", "2")],
        document_reference="FACT-PO-001",
        notes="Reposición mensual",
        idempotency_key="po-create-001",
    )
    assert (
        service.create_purchase_order(
            supervisor,
            supplier_id,
            1,
            "USD",
            "1",
            [(product_id, "10", "2")],
            document_reference="FACT-PO-001",
            notes="Reposición mensual",
            idempotency_key="po-create-001",
        )
        == order_id
    )

    service.send_purchase_order(supervisor, order_id)
    line = db_connection.execute(
        "SELECT id FROM inventory_purchase_order_line WHERE purchase_order_id = ?",
        (order_id,),
    ).fetchone()
    line_id = int(line["id"])

    first_receipt = service.receive_purchase_order(
        supervisor, order_id, [(line_id, "4", "", "")], "po-receipt-001"
    )
    assert (
        service.receive_purchase_order(
            supervisor, order_id, [(line_id, "4", "", "")], "po-receipt-001"
        )
        == first_receipt
    )
    state = db_connection.execute(
        "SELECT status FROM inventory_purchase_order WHERE id = ?", (order_id,)
    ).fetchone()
    assert state["status"] == "partially_received"

    service.receive_purchase_order(supervisor, order_id, [(line_id, "6", "", "")], "po-receipt-002")
    service.close_purchase_order(supervisor, order_id)
    final_state = db_connection.execute(
        "SELECT status FROM inventory_purchase_order WHERE id = ?", (order_id,)
    ).fetchone()
    assert final_state["status"] == "closed"
    stock = db_connection.execute(
        """SELECT quantity_milli, average_cost_usd_micros FROM inventory_stock
           WHERE product_id = ? AND warehouse_id = 1""",
        (product_id,),
    ).fetchone()
    assert stock["quantity_milli"] == 10000
    assert stock["average_cost_usd_micros"] == 2_000_000
    assert (
        db_connection.execute(
            "SELECT COUNT(*) FROM inventory_purchase_receipt_line WHERE movement_id IN "
            "(SELECT id FROM inventory_ledger WHERE reference_document = 'FACT-PO-001')"
        ).fetchone()[0]
        == 2
    )


def test_unit_conversion_is_recorded_and_applied_in_base_units(db_connection, uow, fake_clock):
    owner, _ = _actors(db_connection)
    catalog, service = _services(db_connection, uow, fake_clock)
    product_id = _product(catalog, owner)
    conversion_id = service.create_unit_conversion(owner, product_id, "Caja", "24", "750000000099")
    movement_id = service.post_movement(
        owner,
        product_id=product_id,
        warehouse_id=1,
        movement_type="purchase_in",
        quantity="2",
        reason="Recepción por cajas",
        idempotency_key="conversion-purchase-1",
        unit_conversion_id=conversion_id,
        unit_cost_amount="48",
    )
    movement = db_connection.execute(
        "SELECT * FROM inventory_ledger WHERE id = ?", (movement_id,)
    ).fetchone()
    assert movement["quantity_milli"] == 48000
    assert movement["entered_quantity_milli"] == 2000
    assert movement["unit_conversion_id"] == conversion_id
    assert movement["unit_cost_usd_micros"] == 2_000_000
    stock = db_connection.execute(
        "SELECT quantity_milli FROM inventory_stock WHERE product_id = ?", (product_id,)
    ).fetchone()
    assert stock["quantity_milli"] == 48000
