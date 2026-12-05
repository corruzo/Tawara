-- Rollback for 0009_inventory_enterprise.sql.
-- Run only after a verified backup and only when the guard below succeeds.
-- This rollback intentionally refuses to run after any enterprise inventory data has been written.
BEGIN IMMEDIATE;

CREATE TEMP TABLE inventory_rollback_guard (
    safe INTEGER NOT NULL CHECK (safe = 1)
);
INSERT INTO inventory_rollback_guard(safe)
SELECT CASE WHEN
    EXISTS (SELECT 1 FROM inventory_ledger WHERE legacy_migrated = 0)
    OR EXISTS (SELECT 1 FROM inventory_migration_reconciliation)
    OR EXISTS (SELECT 1 FROM inventory_supplier)
    OR EXISTS (SELECT 1 FROM inventory_product_supplier)
    OR EXISTS (SELECT 1 FROM inventory_unit_conversion)
    OR EXISTS (SELECT 1 FROM inventory_lot)
    OR EXISTS (SELECT 1 FROM inventory_purchase_order)
    OR EXISTS (SELECT 1 FROM inventory_transfer)
    OR EXISTS (SELECT 1 FROM inventory_count_session)
    OR EXISTS (SELECT 1 FROM inventory_adjustment_request)
    OR (SELECT COUNT(*) FROM inventory_warehouse) > 1
    OR EXISTS (
        SELECT 1 FROM inventory_product
        WHERE description <> ''
           OR maximum_stock_milli IS NOT NULL
           OR track_lots <> 0
           OR reorder_point_milli <> minimum_stock_milli
    )
    OR EXISTS (SELECT 1 FROM inventory_category WHERE parent_id IS NOT NULL)
THEN 0 ELSE 1 END;

DROP TRIGGER IF EXISTS trg_inventory_ledger_no_update;
DROP TRIGGER IF EXISTS trg_inventory_ledger_no_delete;
DROP TRIGGER IF EXISTS trg_inventory_product_stock_init;
DROP TRIGGER IF EXISTS trg_inventory_stock_insert_aggregate;
DROP TRIGGER IF EXISTS trg_inventory_stock_update_aggregate;
DROP TRIGGER IF EXISTS trg_inventory_stock_delete_aggregate;
DROP TRIGGER IF EXISTS trg_inventory_legacy_movement_mirror;

DELETE FROM schema_migrations WHERE version = 9;

DROP TABLE inventory_purchase_receipt_line;
DROP TABLE inventory_purchase_receipt;
DROP TABLE inventory_transfer_line;
DROP TABLE inventory_transfer;
DROP TABLE inventory_count_line;
DROP TABLE inventory_count_session;
DROP TABLE inventory_adjustment_request;
DROP TABLE inventory_purchase_order_line;
DROP TABLE inventory_purchase_order;
DROP TABLE inventory_ledger;
DROP TABLE inventory_stock_lot;
DROP TABLE inventory_lot;
DROP TABLE inventory_product_supplier;
DROP TABLE inventory_unit_conversion;
DROP TABLE inventory_stock;
DROP TABLE inventory_migration_reconciliation;
DROP TABLE inventory_supplier;
DROP TABLE inventory_warehouse;

ALTER TABLE inventory_product DROP COLUMN track_lots;
ALTER TABLE inventory_product DROP COLUMN reorder_point_milli;
ALTER TABLE inventory_product DROP COLUMN maximum_stock_milli;
ALTER TABLE inventory_product DROP COLUMN description;
ALTER TABLE inventory_category DROP COLUMN parent_id;

DROP TABLE inventory_rollback_guard;
COMMIT;
