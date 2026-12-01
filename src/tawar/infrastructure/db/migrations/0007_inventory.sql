-- Migración 0007: catálogo y libro de movimientos de inventario.
CREATE TABLE IF NOT EXISTS inventory_category (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL COLLATE NOCASE UNIQUE,
    active INTEGER NOT NULL DEFAULT 1 CHECK (active IN (0, 1)),
    created_at_utc TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS inventory_product (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    sku TEXT COLLATE NOCASE,
    barcode TEXT COLLATE NOCASE,
    name TEXT NOT NULL COLLATE NOCASE,
    category_id INTEGER REFERENCES inventory_category(id),
    unit TEXT NOT NULL CHECK (unit IN ('unidad', 'botella', 'caja', 'paquete', 'litro', 'mililitro', 'kilogramo', 'gramo')),
    stock_milli INTEGER NOT NULL DEFAULT 0 CHECK (stock_milli >= 0),
    minimum_stock_milli INTEGER NOT NULL DEFAULT 0 CHECK (minimum_stock_milli >= 0),
    active INTEGER NOT NULL DEFAULT 1 CHECK (active IN (0, 1)),
    created_at_utc TEXT NOT NULL,
    updated_at_utc TEXT NOT NULL,
    CHECK (length(trim(name)) BETWEEN 1 AND 160),
    CHECK (sku IS NULL OR length(trim(sku)) BETWEEN 1 AND 64),
    CHECK (barcode IS NULL OR length(trim(barcode)) BETWEEN 1 AND 64)
);

CREATE UNIQUE INDEX IF NOT EXISTS idx_inventory_product_sku
    ON inventory_product(sku COLLATE NOCASE) WHERE sku IS NOT NULL;
CREATE UNIQUE INDEX IF NOT EXISTS idx_inventory_product_barcode
    ON inventory_product(barcode COLLATE NOCASE) WHERE barcode IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_inventory_product_name
    ON inventory_product(name COLLATE NOCASE);
CREATE INDEX IF NOT EXISTS idx_inventory_product_category
    ON inventory_product(category_id, active);

CREATE TABLE IF NOT EXISTS inventory_movement (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    product_id INTEGER NOT NULL REFERENCES inventory_product(id),
    movement_type TEXT NOT NULL CHECK (movement_type IN ('opening', 'in', 'out', 'adjustment')),
    quantity_milli INTEGER NOT NULL CHECK (quantity_milli > 0),
    delta_milli INTEGER NOT NULL CHECK (delta_milli <> 0),
    stock_before_milli INTEGER NOT NULL CHECK (stock_before_milli >= 0),
    stock_after_milli INTEGER NOT NULL CHECK (stock_after_milli >= 0),
    reason TEXT NOT NULL CHECK (length(trim(reason)) BETWEEN 1 AND 240),
    idempotency_key TEXT NOT NULL UNIQUE,
    actor_user_id INTEGER NOT NULL REFERENCES user(id),
    created_at_utc TEXT NOT NULL,
    CHECK (stock_after_milli = stock_before_milli + delta_milli)
);

CREATE INDEX IF NOT EXISTS idx_inventory_movement_product_date
    ON inventory_movement(product_id, id DESC);
CREATE INDEX IF NOT EXISTS idx_inventory_movement_actor_date
    ON inventory_movement(actor_user_id, id DESC);

CREATE TRIGGER IF NOT EXISTS trg_inventory_movement_no_update
BEFORE UPDATE ON inventory_movement
BEGIN
    SELECT RAISE(ABORT, 'inventory_movement es solo-agregar');
END;

CREATE TRIGGER IF NOT EXISTS trg_inventory_movement_no_delete
BEFORE DELETE ON inventory_movement
BEGIN
    SELECT RAISE(ABORT, 'inventory_movement es solo-agregar');
END;
