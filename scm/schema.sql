-- The factory's records. Each CREATE TABLE is like one spreadsheet.
-- PRIMARY KEY: uniquely identifies a row.
-- REFERENCES: a foreign key, meaning the value must exist in the other table.
-- CHECK: a rule the database enforces, even if the code has a bug.

CREATE TABLE IF NOT EXISTS warehouses (
    id             TEXT PRIMARY KEY,
    name           TEXT NOT NULL,
    city           TEXT NOT NULL,
    capacity_units INTEGER NOT NULL CHECK (capacity_units > 0)
);

-- How long, and at what cost, stock can move between two warehouses.
CREATE TABLE IF NOT EXISTS warehouse_routes (
    from_warehouse_id TEXT NOT NULL REFERENCES warehouses(id),
    to_warehouse_id   TEXT NOT NULL REFERENCES warehouses(id),
    transit_days      INTEGER NOT NULL CHECK (transit_days >= 0),
    cost_per_unit_inr REAL NOT NULL CHECK (cost_per_unit_inr >= 0),
    PRIMARY KEY (from_warehouse_id, to_warehouse_id),
    CHECK (from_warehouse_id <> to_warehouse_id)
);

CREATE TABLE IF NOT EXISTS materials (
    id            TEXT PRIMARY KEY,
    name          TEXT NOT NULL,
    kind          TEXT NOT NULL CHECK (kind IN ('RAW', 'PACKAGING', 'FINISHED')),
    unit          TEXT NOT NULL,
    reorder_point INTEGER NOT NULL DEFAULT 0 CHECK (reorder_point >= 0)
);

-- A lot is one batch of a material in one warehouse, with its own expiry date.
CREATE TABLE IF NOT EXISTS inventory_lots (
    id           INTEGER PRIMARY KEY,
    warehouse_id TEXT NOT NULL REFERENCES warehouses(id),
    material_id  TEXT NOT NULL REFERENCES materials(id),
    lot_code     TEXT NOT NULL,
    qty          INTEGER NOT NULL CHECK (qty >= 0),
    expiry_date  TEXT,
    UNIQUE (warehouse_id, material_id, lot_code)
);

CREATE TABLE IF NOT EXISTS suppliers (
    id            TEXT PRIMARY KEY,
    name          TEXT NOT NULL,
    city          TEXT NOT NULL,
    on_time_rate  REAL NOT NULL CHECK (on_time_rate BETWEEN 0 AND 1),
    quality_score REAL NOT NULL CHECK (quality_score BETWEEN 0 AND 1),
    active        INTEGER NOT NULL DEFAULT 1 CHECK (active IN (0, 1))
);

-- What each supplier can sell us, at what price, and how quickly.
CREATE TABLE IF NOT EXISTS supplier_offers (
    supplier_id    TEXT NOT NULL REFERENCES suppliers(id),
    material_id    TEXT NOT NULL REFERENCES materials(id),
    unit_price_inr REAL NOT NULL CHECK (unit_price_inr > 0),
    lead_time_days INTEGER NOT NULL CHECK (lead_time_days >= 0),
    min_order_qty  INTEGER NOT NULL DEFAULT 1 CHECK (min_order_qty > 0),
    PRIMARY KEY (supplier_id, material_id)
);

-- idempotency_key: if the same action is retried, it must not create a second order.
CREATE TABLE IF NOT EXISTS purchase_orders (
    id              TEXT PRIMARY KEY,
    supplier_id     TEXT NOT NULL REFERENCES suppliers(id),
    material_id     TEXT NOT NULL REFERENCES materials(id),
    warehouse_id    TEXT NOT NULL REFERENCES warehouses(id),
    qty             INTEGER NOT NULL CHECK (qty > 0),
    unit_price_inr  REAL NOT NULL CHECK (unit_price_inr > 0),
    status          TEXT NOT NULL CHECK (status IN ('OPEN', 'RECEIVED', 'CANCELLED')),
    ordered_on      TEXT NOT NULL,
    promised_date   TEXT NOT NULL,
    expected_date   TEXT NOT NULL,
    received_date   TEXT,
    approved_by     TEXT NOT NULL,
    idempotency_key TEXT UNIQUE
);

CREATE TABLE IF NOT EXISTS stock_transfers (
    id                TEXT PRIMARY KEY,
    material_id       TEXT NOT NULL REFERENCES materials(id),
    from_warehouse_id TEXT NOT NULL REFERENCES warehouses(id),
    to_warehouse_id   TEXT NOT NULL REFERENCES warehouses(id),
    qty               INTEGER NOT NULL CHECK (qty > 0),
    transferred_on    TEXT NOT NULL,
    arrival_date      TEXT NOT NULL,
    approved_by       TEXT NOT NULL,
    idempotency_key   TEXT UNIQUE,
    CHECK (from_warehouse_id <> to_warehouse_id)
);

CREATE TABLE IF NOT EXISTS machines (
    id                TEXT PRIMARY KEY,
    name              TEXT NOT NULL,
    status            TEXT NOT NULL CHECK (status IN ('RUNNING', 'IDLE', 'DOWN')),
    capacity_per_day  INTEGER NOT NULL CHECK (capacity_per_day > 0),
    cost_per_day_inr  REAL NOT NULL CHECK (cost_per_day_inr >= 0),   -- running cost
    repair_days       INTEGER NOT NULL CHECK (repair_days >= 0),     -- if it breaks down
    repair_cost_inr   REAL NOT NULL CHECK (repair_cost_inr >= 0)
);

CREATE TABLE IF NOT EXISTS products (
    id   TEXT PRIMARY KEY,
    name TEXT NOT NULL
);

-- Which products each machine can make.
CREATE TABLE IF NOT EXISTS machine_capabilities (
    machine_id TEXT NOT NULL REFERENCES machines(id),
    product_id TEXT NOT NULL REFERENCES products(id),
    PRIMARY KEY (machine_id, product_id)
);

-- The bill of materials: the "recipe" for one unit of a product.
CREATE TABLE IF NOT EXISTS bom_lines (
    product_id   TEXT NOT NULL REFERENCES products(id),
    material_id  TEXT NOT NULL REFERENCES materials(id),
    qty_per_unit INTEGER NOT NULL CHECK (qty_per_unit > 0),
    PRIMARY KEY (product_id, material_id)
);

CREATE TABLE IF NOT EXISTS customers (
    id           TEXT PRIMARY KEY,
    name         TEXT NOT NULL,
    city         TEXT NOT NULL,
    transit_days INTEGER NOT NULL CHECK (transit_days >= 0)  -- from the Nashik plant
);

CREATE TABLE IF NOT EXISTS sales_orders (
    id             TEXT PRIMARY KEY,
    customer_id    TEXT NOT NULL REFERENCES customers(id),
    product_id     TEXT NOT NULL REFERENCES products(id),
    qty            INTEGER NOT NULL CHECK (qty > 0),
    promised_date  TEXT NOT NULL,
    estimated_date TEXT NOT NULL,
    status         TEXT NOT NULL CHECK (status IN ('OPEN', 'SHIPPED', 'DELIVERED', 'CANCELLED'))
);

CREATE TABLE IF NOT EXISTS production_orders (
    id             TEXT PRIMARY KEY,
    product_id     TEXT NOT NULL REFERENCES products(id),
    machine_id     TEXT NOT NULL REFERENCES machines(id),
    warehouse_id   TEXT NOT NULL REFERENCES warehouses(id),
    sales_order_id TEXT REFERENCES sales_orders(id),
    qty            INTEGER NOT NULL CHECK (qty > 0),
    qty_done       INTEGER NOT NULL DEFAULT 0 CHECK (qty_done >= 0),
    start_date     TEXT NOT NULL,
    due_date       TEXT NOT NULL,
    status         TEXT NOT NULL CHECK (status IN ('PLANNED', 'RUNNING', 'BLOCKED', 'DONE')),
    CHECK (qty_done <= qty)
);

CREATE TABLE IF NOT EXISTS quality_inspections (
    id                  INTEGER PRIMARY KEY,
    production_order_id TEXT NOT NULL REFERENCES production_orders(id),
    inspected_on        TEXT NOT NULL,
    qty_checked         INTEGER NOT NULL CHECK (qty_checked > 0),
    qty_rejected        INTEGER NOT NULL CHECK (qty_rejected >= 0),
    defect              TEXT,
    CHECK (qty_rejected <= qty_checked)
);

CREATE TABLE IF NOT EXISTS waste_records (
    id           INTEGER PRIMARY KEY,
    material_id  TEXT NOT NULL REFERENCES materials(id),
    warehouse_id TEXT NOT NULL REFERENCES warehouses(id),
    qty          INTEGER NOT NULL CHECK (qty > 0),
    reason       TEXT NOT NULL CHECK (reason IN ('SCRAP', 'DAMAGED', 'EXPIRED')),
    recorded_on  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS shipments (
    id             TEXT PRIMARY KEY,
    sales_order_id TEXT NOT NULL REFERENCES sales_orders(id),
    carrier        TEXT NOT NULL,
    status         TEXT NOT NULL CHECK (
        status IN ('PLANNED', 'IN_TRANSIT', 'DELAYED', 'DELIVERED', 'RETURNED')
    ),
    eta            TEXT NOT NULL,
    damaged_qty    INTEGER NOT NULL DEFAULT 0 CHECK (damaged_qty >= 0)
);

-- One supply problem, from detection through to being fixed or handed to a person.
CREATE TABLE IF NOT EXISTS disruptions (
    id              TEXT PRIMARY KEY,
    kind            TEXT NOT NULL,
    reference       TEXT NOT NULL,
    material_id     TEXT REFERENCES materials(id),     -- empty for a machine problem
    warehouse_id    TEXT REFERENCES warehouses(id),
    shortage_qty    INTEGER NOT NULL DEFAULT 0 CHECK (shortage_qty >= 0),
    need_by         TEXT NOT NULL,
    status          TEXT NOT NULL CHECK (status IN (
        'OPEN', 'MITIGATED', 'RESOLVED', 'REJECTED', 'ESCALATED', 'REPLAN_NEEDED'
    )),
    action_type     TEXT CHECK (action_type IN ('TRANSFER', 'BUY', 'MOVE', 'REPAIR')),
    action_ref      TEXT,
    detected_on     TEXT NOT NULL,
    resolved_on     TEXT
);

-- Production orders moved to another machine after a breakdown.
CREATE TABLE IF NOT EXISTS production_moves (
    id                  TEXT PRIMARY KEY,
    production_order_id TEXT NOT NULL REFERENCES production_orders(id),
    from_machine_id     TEXT NOT NULL REFERENCES machines(id),
    to_machine_id       TEXT NOT NULL REFERENCES machines(id),
    start_date          TEXT NOT NULL,
    finish_date         TEXT NOT NULL,
    approved_by         TEXT NOT NULL,
    idempotency_key     TEXT UNIQUE,
    created_on          TEXT NOT NULL,
    CHECK (from_machine_id <> to_machine_id)
);

-- Repairs booked for broken machines.
CREATE TABLE IF NOT EXISTS repair_jobs (
    id              TEXT PRIMARY KEY,
    machine_id      TEXT NOT NULL REFERENCES machines(id),
    booked_on       TEXT NOT NULL,
    ready_date      TEXT NOT NULL,
    cost_inr        REAL NOT NULL CHECK (cost_inr >= 0),
    approved_by     TEXT NOT NULL,
    idempotency_key TEXT UNIQUE
);

-- Updates the crew sends to the person, through the Manager.
CREATE TABLE IF NOT EXISTS notifications (
    id          INTEGER PRIMARY KEY,
    factory_day TEXT NOT NULL,
    created_at  TEXT NOT NULL,
    agent       TEXT NOT NULL,
    severity    TEXT NOT NULL CHECK (severity IN ('info', 'success', 'warning', 'critical')),
    title       TEXT NOT NULL,
    body        TEXT NOT NULL,
    link_page   TEXT,
    reference   TEXT,
    dedupe_key  TEXT UNIQUE
);

-- Who has read which notification.
CREATE TABLE IF NOT EXISTS notification_reads (
    notification_id INTEGER NOT NULL REFERENCES notifications(id) ON DELETE CASCADE,
    reader          TEXT NOT NULL,
    PRIMARY KEY (notification_id, reader)
);

-- Weekly, monthly or yearly reports written by the Manager.
CREATE TABLE IF NOT EXISTS reports (
    id             INTEGER PRIMARY KEY,
    period         TEXT NOT NULL CHECK (period IN ('weekly', 'monthly', 'yearly')),
    start_date     TEXT NOT NULL,
    end_date       TEXT NOT NULL,
    created_at     TEXT NOT NULL,
    summary        TEXT NOT NULL,
    summary_source TEXT NOT NULL,
    data           TEXT NOT NULL,
    UNIQUE (period, start_date)
);

CREATE TABLE IF NOT EXISTS app_settings (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

-- A permanent record of every change the system makes.
CREATE TABLE IF NOT EXISTS action_log (
    id        INTEGER PRIMARY KEY,
    at_date   TEXT NOT NULL,
    actor     TEXT NOT NULL,
    action    TEXT NOT NULL,
    reference TEXT NOT NULL,
    details   TEXT NOT NULL
);
