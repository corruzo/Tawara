-- Migración 0009: inventario multi-almacén, kardex, costos y operaciones.
-- Conserva inventory_movement como historial legado y copia cada fila al libro nuevo.
ALTER TABLE inventory_category ADD COLUMN parent_id INTEGER REFERENCES inventory_category(id) ON DELETE RESTRICT;
ALTER TABLE inventory_product ADD COLUMN description TEXT NOT NULL DEFAULT '';
ALTER TABLE inventory_product ADD COLUMN maximum_stock_milli INTEGER;
ALTER TABLE inventory_product ADD COLUMN reorder_point_milli INTEGER NOT NULL DEFAULT 0;
ALTER TABLE inventory_product ADD COLUMN track_lots INTEGER NOT NULL DEFAULT 0;
ALTER TABLE inventory_product ADD COLUMN image_path TEXT;

CREATE TABLE inventory_warehouse (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    code TEXT NOT NULL COLLATE NOCASE UNIQUE,
    name TEXT NOT NULL COLLATE NOCASE,
    address TEXT NOT NULL DEFAULT '',
    active INTEGER NOT NULL DEFAULT 1 CHECK (active IN (0, 1)),
    is_default INTEGER NOT NULL DEFAULT 0 CHECK (is_default IN (0, 1)),
    created_at_utc TEXT NOT NULL,
    created_by_user_id INTEGER REFERENCES user(id)
);
CREATE UNIQUE INDEX idx_inventory_warehouse_default
    ON inventory_warehouse(is_default) WHERE is_default = 1;
INSERT INTO inventory_warehouse (id, code, name, active, is_default, created_at_utc)
VALUES (1, 'MAIN', 'Almacén principal', 1, 1, strftime('%Y-%m-%dT%H:%M:%fZ', 'now'));

CREATE TABLE inventory_stock (
    product_id INTEGER NOT NULL REFERENCES inventory_product(id) ON DELETE RESTRICT,
    warehouse_id INTEGER NOT NULL REFERENCES inventory_warehouse(id) ON DELETE RESTRICT,
    quantity_milli INTEGER NOT NULL DEFAULT 0,
    average_cost_usd_micros INTEGER NOT NULL DEFAULT 0 CHECK (average_cost_usd_micros >= 0),
    version INTEGER NOT NULL DEFAULT 0,
    updated_at_utc TEXT NOT NULL,
    PRIMARY KEY (product_id, warehouse_id)
);
CREATE INDEX idx_inventory_stock_warehouse_qty
    ON inventory_stock(warehouse_id, quantity_milli);
INSERT INTO inventory_stock (product_id, warehouse_id, quantity_milli, updated_at_utc)
SELECT id, 1, stock_milli, updated_at_utc FROM inventory_product;

CREATE TABLE inventory_supplier (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    code TEXT COLLATE NOCASE UNIQUE,
    name TEXT NOT NULL COLLATE NOCASE,
    tax_id TEXT NOT NULL DEFAULT '',
    phone TEXT NOT NULL DEFAULT '',
    email TEXT NOT NULL DEFAULT '',
    address TEXT NOT NULL DEFAULT '',
    notes TEXT NOT NULL DEFAULT '',
    active INTEGER NOT NULL DEFAULT 1 CHECK (active IN (0, 1)),
    created_at_utc TEXT NOT NULL,
    updated_at_utc TEXT NOT NULL,
    CHECK (length(trim(name)) BETWEEN 1 AND 160)
);
CREATE INDEX idx_inventory_supplier_name ON inventory_supplier(name COLLATE NOCASE);

CREATE TABLE inventory_product_supplier (
    product_id INTEGER NOT NULL REFERENCES inventory_product(id) ON DELETE RESTRICT,
    supplier_id INTEGER NOT NULL REFERENCES inventory_supplier(id) ON DELETE RESTRICT,
    supplier_sku TEXT NOT NULL DEFAULT '',
    lead_time_days INTEGER NOT NULL DEFAULT 0 CHECK (lead_time_days >= 0),
    is_preferred INTEGER NOT NULL DEFAULT 0 CHECK (is_preferred IN (0, 1)),
    PRIMARY KEY (product_id, supplier_id)
);
CREATE UNIQUE INDEX idx_inventory_product_preferred_supplier
    ON inventory_product_supplier(product_id) WHERE is_preferred = 1;

CREATE TABLE inventory_unit_conversion (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    product_id INTEGER NOT NULL REFERENCES inventory_product(id) ON DELETE RESTRICT,
    unit_name TEXT NOT NULL COLLATE NOCASE,
    base_quantity_milli INTEGER NOT NULL CHECK (base_quantity_milli > 0),
    barcode TEXT COLLATE NOCASE,
    active INTEGER NOT NULL DEFAULT 1 CHECK (active IN (0, 1)),
    UNIQUE (product_id, unit_name),
    UNIQUE (barcode)
);

CREATE TABLE inventory_lot (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    product_id INTEGER NOT NULL REFERENCES inventory_product(id) ON DELETE RESTRICT,
    warehouse_id INTEGER NOT NULL REFERENCES inventory_warehouse(id) ON DELETE RESTRICT,
    lot_number TEXT NOT NULL COLLATE NOCASE,
    expiry_date TEXT,
    created_at_utc TEXT NOT NULL,
    UNIQUE (product_id, warehouse_id, lot_number)
);
CREATE INDEX idx_inventory_lot_expiry ON inventory_lot(expiry_date, product_id);

CREATE TABLE inventory_stock_lot (
    lot_id INTEGER PRIMARY KEY REFERENCES inventory_lot(id) ON DELETE RESTRICT,
    product_id INTEGER NOT NULL REFERENCES inventory_product(id) ON DELETE RESTRICT,
    warehouse_id INTEGER NOT NULL REFERENCES inventory_warehouse(id) ON DELETE RESTRICT,
    quantity_milli INTEGER NOT NULL DEFAULT 0,
    updated_at_utc TEXT NOT NULL
);

CREATE TABLE inventory_purchase_order (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    order_number TEXT NOT NULL COLLATE NOCASE UNIQUE,
    supplier_id INTEGER NOT NULL REFERENCES inventory_supplier(id) ON DELETE RESTRICT,
    warehouse_id INTEGER NOT NULL DEFAULT 1 REFERENCES inventory_warehouse(id) ON DELETE RESTRICT,
    idempotency_key TEXT NOT NULL UNIQUE,
    status TEXT NOT NULL CHECK (status IN ('draft', 'sent', 'partially_received', 'received', 'closed', 'cancelled')),
    currency TEXT NOT NULL CHECK (currency IN ('USD', 'VES')),
    exchange_rate TEXT NOT NULL,
    document_reference TEXT NOT NULL DEFAULT '',
    notes TEXT NOT NULL DEFAULT '',
    created_by_user_id INTEGER NOT NULL REFERENCES user(id),
    created_at_utc TEXT NOT NULL,
    updated_at_utc TEXT NOT NULL
);
CREATE TABLE inventory_purchase_order_line (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    purchase_order_id INTEGER NOT NULL REFERENCES inventory_purchase_order(id) ON DELETE RESTRICT,
    product_id INTEGER NOT NULL REFERENCES inventory_product(id) ON DELETE RESTRICT,
    ordered_quantity_milli INTEGER NOT NULL CHECK (ordered_quantity_milli > 0),
    received_quantity_milli INTEGER NOT NULL DEFAULT 0 CHECK (received_quantity_milli >= 0),
    unit_cost_amount TEXT NOT NULL,
    UNIQUE (purchase_order_id, product_id)
);

CREATE TABLE inventory_transfer (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    transfer_number TEXT NOT NULL COLLATE NOCASE UNIQUE,
    from_warehouse_id INTEGER NOT NULL REFERENCES inventory_warehouse(id) ON DELETE RESTRICT,
    to_warehouse_id INTEGER NOT NULL REFERENCES inventory_warehouse(id) ON DELETE RESTRICT,
    status TEXT NOT NULL CHECK (status IN ('requested', 'in_transit', 'received', 'cancelled')),
    idempotency_key TEXT NOT NULL UNIQUE,
    notes TEXT NOT NULL DEFAULT '',
    requested_by_user_id INTEGER NOT NULL REFERENCES user(id),
    received_by_user_id INTEGER REFERENCES user(id),
    created_at_utc TEXT NOT NULL,
    shipped_at_utc TEXT,
    received_at_utc TEXT,
    CHECK (from_warehouse_id <> to_warehouse_id)
);
CREATE TABLE inventory_transfer_line (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    transfer_id INTEGER NOT NULL REFERENCES inventory_transfer(id) ON DELETE RESTRICT,
    product_id INTEGER NOT NULL REFERENCES inventory_product(id) ON DELETE RESTRICT,
    lot_id INTEGER REFERENCES inventory_lot(id) ON DELETE RESTRICT,
    requested_quantity_milli INTEGER NOT NULL CHECK (requested_quantity_milli > 0),
    shipped_quantity_milli INTEGER NOT NULL DEFAULT 0 CHECK (shipped_quantity_milli >= 0),
    received_quantity_milli INTEGER NOT NULL DEFAULT 0 CHECK (received_quantity_milli >= 0),
    unit_cost_usd_micros INTEGER NOT NULL DEFAULT 0 CHECK (unit_cost_usd_micros >= 0),
    UNIQUE (transfer_id, product_id, lot_id)
);

CREATE TABLE inventory_count_session (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    count_number TEXT NOT NULL COLLATE NOCASE UNIQUE,
    warehouse_id INTEGER NOT NULL REFERENCES inventory_warehouse(id) ON DELETE RESTRICT,
    status TEXT NOT NULL CHECK (status IN ('draft', 'counting', 'pending_approval', 'approved', 'rejected', 'cancelled')),
    idempotency_key TEXT NOT NULL UNIQUE,
    notes TEXT NOT NULL DEFAULT '',
    created_by_user_id INTEGER NOT NULL REFERENCES user(id),
    approved_by_user_id INTEGER REFERENCES user(id),
    created_at_utc TEXT NOT NULL,
    submitted_at_utc TEXT,
    approved_at_utc TEXT
);
CREATE TABLE inventory_count_line (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    count_session_id INTEGER NOT NULL REFERENCES inventory_count_session(id) ON DELETE RESTRICT,
    product_id INTEGER NOT NULL REFERENCES inventory_product(id) ON DELETE RESTRICT,
    system_quantity_milli INTEGER NOT NULL,
    counted_quantity_milli INTEGER,
    difference_milli INTEGER,
    lot_id INTEGER REFERENCES inventory_lot(id) ON DELETE RESTRICT,
    notes TEXT NOT NULL DEFAULT '',
    UNIQUE (count_session_id, product_id, lot_id)
);

CREATE TABLE inventory_adjustment_request (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    product_id INTEGER NOT NULL REFERENCES inventory_product(id) ON DELETE RESTRICT,
    warehouse_id INTEGER NOT NULL REFERENCES inventory_warehouse(id) ON DELETE RESTRICT,
    current_quantity_milli INTEGER NOT NULL,
    requested_quantity_milli INTEGER NOT NULL,
    difference_milli INTEGER NOT NULL,
    reason TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('pending', 'approved', 'rejected')),
    idempotency_key TEXT NOT NULL UNIQUE,
    requested_by_user_id INTEGER NOT NULL REFERENCES user(id),
    reviewed_by_user_id INTEGER REFERENCES user(id),
    created_at_utc TEXT NOT NULL,
    reviewed_at_utc TEXT
);

CREATE TABLE inventory_ledger (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    product_id INTEGER NOT NULL REFERENCES inventory_product(id) ON DELETE RESTRICT,
    warehouse_id INTEGER NOT NULL REFERENCES inventory_warehouse(id) ON DELETE RESTRICT,
    lot_id INTEGER REFERENCES inventory_lot(id) ON DELETE RESTRICT,
    movement_type TEXT NOT NULL CHECK (movement_type IN (
        'opening_balance', 'purchase_in', 'sale_out', 'consumption_out',
        'positive_adjustment', 'negative_adjustment', 'loss', 'supplier_return',
        'customer_return', 'transfer_out', 'transfer_in', 'reversal',
        'legacy_reconciliation'
    )),
    quantity_milli INTEGER NOT NULL CHECK (quantity_milli > 0),
    entered_quantity_milli INTEGER NOT NULL DEFAULT 0 CHECK (entered_quantity_milli >= 0),
    unit_conversion_id INTEGER REFERENCES inventory_unit_conversion(id) ON DELETE RESTRICT,
    delta_milli INTEGER NOT NULL CHECK (delta_milli <> 0),
    stock_before_milli INTEGER NOT NULL,
    stock_after_milli INTEGER NOT NULL,
    source_cost_amount TEXT,
    currency TEXT CHECK (currency IS NULL OR currency IN ('USD', 'VES')),
    exchange_rate TEXT,
    unit_cost_usd_micros INTEGER CHECK (unit_cost_usd_micros IS NULL OR unit_cost_usd_micros >= 0),
    cost_method TEXT NOT NULL DEFAULT 'WAC' CHECK (cost_method IN ('WAC', 'FIFO', 'LEGACY')),
    reason TEXT NOT NULL,
    reference_document TEXT NOT NULL DEFAULT '',
    idempotency_key TEXT NOT NULL UNIQUE,
    reversal_of_id INTEGER UNIQUE REFERENCES inventory_ledger(id) ON DELETE RESTRICT,
    transfer_id INTEGER REFERENCES inventory_transfer(id) ON DELETE RESTRICT,
    legacy_movement_id INTEGER UNIQUE REFERENCES inventory_movement(id) ON DELETE RESTRICT,
    legacy_migrated INTEGER NOT NULL DEFAULT 0 CHECK (legacy_migrated IN (0, 1)),
    actor_user_id INTEGER REFERENCES user(id),
    created_at_utc TEXT NOT NULL,
    CHECK (stock_after_milli = stock_before_milli + delta_milli)
);
CREATE INDEX idx_inventory_ledger_product_date ON inventory_ledger(product_id, created_at_utc, id);
CREATE INDEX idx_inventory_ledger_warehouse_date ON inventory_ledger(warehouse_id, created_at_utc, id);
CREATE INDEX idx_inventory_ledger_type_date ON inventory_ledger(movement_type, created_at_utc);
CREATE INDEX idx_inventory_ledger_actor_date ON inventory_ledger(actor_user_id, created_at_utc);
CREATE INDEX idx_inventory_ledger_reference ON inventory_ledger(reference_document) WHERE reference_document <> '';

CREATE TABLE inventory_purchase_receipt (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    receipt_number TEXT NOT NULL COLLATE NOCASE UNIQUE,
    purchase_order_id INTEGER NOT NULL REFERENCES inventory_purchase_order(id) ON DELETE RESTRICT,
    warehouse_id INTEGER NOT NULL REFERENCES inventory_warehouse(id) ON DELETE RESTRICT,
    document_reference TEXT NOT NULL DEFAULT '',
    idempotency_key TEXT NOT NULL UNIQUE,
    received_by_user_id INTEGER NOT NULL REFERENCES user(id),
    created_at_utc TEXT NOT NULL
);
CREATE TABLE inventory_purchase_receipt_line (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    receipt_id INTEGER NOT NULL REFERENCES inventory_purchase_receipt(id) ON DELETE RESTRICT,
    purchase_order_line_id INTEGER NOT NULL REFERENCES inventory_purchase_order_line(id) ON DELETE RESTRICT,
    received_quantity_milli INTEGER NOT NULL CHECK (received_quantity_milli > 0),
    movement_id INTEGER NOT NULL REFERENCES inventory_ledger(id) ON DELETE RESTRICT,
    lot_number TEXT NOT NULL DEFAULT '',
    expiry_date TEXT,
    UNIQUE (receipt_id, purchase_order_line_id)
);

CREATE TABLE inventory_migration_reconciliation (
    product_id INTEGER PRIMARY KEY REFERENCES inventory_product(id) ON DELETE RESTRICT,
    legacy_movement_count INTEGER NOT NULL,
    ledger_quantity_milli INTEGER NOT NULL,
    product_stock_milli INTEGER NOT NULL,
    reconciliation_delta_milli INTEGER NOT NULL,
    reconciled_at_utc TEXT NOT NULL
);

-- Copia exacta de los movimientos históricos. Los campos no existentes quedan NULL/vacíos.
INSERT INTO inventory_ledger (
    product_id, warehouse_id, movement_type, quantity_milli, entered_quantity_milli,
    delta_milli, stock_before_milli, stock_after_milli, reason, idempotency_key,
    legacy_movement_id, legacy_migrated, actor_user_id, created_at_utc, cost_method
)
SELECT
    m.product_id, 1,
    CASE
        WHEN m.movement_type = 'opening' THEN 'opening_balance'
        WHEN m.movement_type = 'in' THEN 'purchase_in'
        WHEN m.movement_type = 'out' THEN 'sale_out'
        WHEN m.movement_type = 'adjustment' AND m.delta_milli > 0 THEN 'positive_adjustment'
        WHEN m.movement_type = 'adjustment' THEN 'negative_adjustment'
        ELSE 'legacy_reconciliation'
    END,
    ABS(m.delta_milli), ABS(m.delta_milli), m.delta_milli,
    m.stock_before_milli, m.stock_after_milli,
    m.reason, m.idempotency_key, m.id, 1, m.actor_user_id, m.created_at_utc, 'LEGACY'
FROM inventory_movement m
ORDER BY m.id;

-- Si el saldo almacenado no coincide con la suma del historial antiguo, conserva el saldo
-- operativo y deja un asiento de conciliación explícito; nunca modifica filas antiguas.
INSERT INTO inventory_migration_reconciliation (
    product_id, legacy_movement_count, ledger_quantity_milli,
    product_stock_milli, reconciliation_delta_milli, reconciled_at_utc
)
SELECT
    p.id,
    (SELECT COUNT(*) FROM inventory_movement m WHERE m.product_id = p.id),
    COALESCE((SELECT SUM(m.delta_milli) FROM inventory_movement m WHERE m.product_id = p.id), 0),
    p.stock_milli,
    p.stock_milli - COALESCE((SELECT SUM(m.delta_milli) FROM inventory_movement m WHERE m.product_id = p.id), 0),
    strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
FROM inventory_product p
WHERE p.stock_milli <> COALESCE(
    (SELECT SUM(m.delta_milli) FROM inventory_movement m WHERE m.product_id = p.id), 0
);

INSERT INTO inventory_ledger (
    product_id, warehouse_id, movement_type, quantity_milli, entered_quantity_milli,
    delta_milli, stock_before_milli, stock_after_milli, reason, idempotency_key,
    legacy_migrated, actor_user_id, created_at_utc, cost_method
)
SELECT
    r.product_id, 1, 'legacy_reconciliation', ABS(r.reconciliation_delta_milli),
    ABS(r.reconciliation_delta_milli), r.reconciliation_delta_milli,
    r.ledger_quantity_milli, r.product_stock_milli,
    'Conciliación de migración del saldo legado', 'legacy-reconcile-' || r.product_id,
    1, NULL, r.reconciled_at_utc, 'LEGACY'
FROM inventory_migration_reconciliation r
WHERE r.reconciliation_delta_milli <> 0;

-- El libro nuevo es append-only.
CREATE TRIGGER trg_inventory_ledger_no_update
BEFORE UPDATE ON inventory_ledger
BEGIN
    SELECT RAISE(ABORT, 'inventory_ledger es solo-agregar');
END;
CREATE TRIGGER trg_inventory_ledger_no_delete
BEFORE DELETE ON inventory_ledger
BEGIN
    SELECT RAISE(ABORT, 'inventory_ledger es solo-agregar');
END;

-- El saldo agregado del producto es una proyección mantenida desde los saldos por almacén.
CREATE TRIGGER trg_inventory_product_stock_init
AFTER INSERT ON inventory_product
BEGIN
    INSERT OR IGNORE INTO inventory_stock (
        product_id, warehouse_id, quantity_milli, updated_at_utc
    ) VALUES (
        NEW.id, (SELECT id FROM inventory_warehouse WHERE is_default = 1),
        NEW.stock_milli, NEW.updated_at_utc
    );
END;
CREATE TRIGGER trg_inventory_stock_insert_aggregate
AFTER INSERT ON inventory_stock
BEGIN
    UPDATE inventory_product
    SET stock_milli = (
        SELECT COALESCE(SUM(quantity_milli), 0)
        FROM inventory_stock WHERE product_id = NEW.product_id
    )
    WHERE id = NEW.product_id;
END;
CREATE TRIGGER trg_inventory_stock_update_aggregate
AFTER UPDATE OF quantity_milli ON inventory_stock
BEGIN
    UPDATE inventory_product
    SET stock_milli = (
        SELECT COALESCE(SUM(quantity_milli), 0)
        FROM inventory_stock WHERE product_id = NEW.product_id
    )
    WHERE id = NEW.product_id;
END;
CREATE TRIGGER trg_inventory_stock_delete_aggregate
AFTER DELETE ON inventory_stock
BEGIN
    UPDATE inventory_product
    SET stock_milli = (
        SELECT COALESCE(SUM(quantity_milli), 0)
        FROM inventory_stock WHERE product_id = OLD.product_id
    )
    WHERE id = OLD.product_id;
END;

-- Compatibilidad: las rutas antiguas siguen registrando en inventory_movement, pero cada
-- inserción se refleja en el nuevo libro y en el saldo del almacén principal.
CREATE TRIGGER trg_inventory_legacy_movement_mirror
AFTER INSERT ON inventory_movement
BEGIN
    INSERT INTO inventory_ledger (
        product_id, warehouse_id, movement_type, quantity_milli, entered_quantity_milli,
        delta_milli, stock_before_milli, stock_after_milli, reason, idempotency_key,
        legacy_movement_id, legacy_migrated, actor_user_id, created_at_utc, cost_method
    ) VALUES (
        NEW.product_id, 1,
        CASE
            WHEN NEW.movement_type = 'opening' THEN 'opening_balance'
            WHEN NEW.movement_type = 'in' THEN 'purchase_in'
            WHEN NEW.movement_type = 'out' THEN 'sale_out'
            WHEN NEW.delta_milli > 0 THEN 'positive_adjustment'
            ELSE 'negative_adjustment'
        END,
        ABS(NEW.delta_milli), ABS(NEW.delta_milli), NEW.delta_milli, NEW.stock_before_milli,
        NEW.stock_after_milli, NEW.reason, NEW.idempotency_key,
        NEW.id, 0, NEW.actor_user_id, NEW.created_at_utc, 'LEGACY'
    );
    UPDATE inventory_stock
    SET quantity_milli = NEW.stock_after_milli,
        version = version + 1,
        updated_at_utc = NEW.created_at_utc
    WHERE product_id = NEW.product_id AND warehouse_id = 1;
END;
