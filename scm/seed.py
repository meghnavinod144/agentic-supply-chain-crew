"""Fills the database with a made-up factory. All names and numbers here are fictional.

The main story: Acme Steel will deliver 5 days late. The Nashik plant holds 40 steel sheets
but needs 100 for customer order SO-1042, while the Pune warehouse holds 80.

Rebuild it at any time with:  python -m scm.seed
"""
from __future__ import annotations

import sqlite3
from pathlib import Path

from .db import connect, default_path, init_db

SCENARIO_TODAY = "2026-11-10"

SEED_DATA: dict[str, list[tuple]] = {
    "warehouses": [
        ("WH-NASHIK", "Nashik plant store", "Nashik", 1000),
        ("WH-PUNE", "Pune warehouse", "Pune", 2000),
        ("WH-SURAT", "Surat warehouse", "Surat", 800),
    ],
    "warehouse_routes": [
        ("WH-PUNE", "WH-NASHIK", 1, 150.0),
        ("WH-NASHIK", "WH-PUNE", 1, 150.0),
        ("WH-SURAT", "WH-NASHIK", 2, 220.0),
        ("WH-NASHIK", "WH-SURAT", 2, 220.0),
        ("WH-PUNE", "WH-SURAT", 3, 260.0),
        ("WH-SURAT", "WH-PUNE", 3, 260.0),
    ],
    "materials": [
        ("M-BOLT", "Fastening bolt", "RAW", "piece", 200),
        ("M-STEEL", "Steel sheet", "RAW", "sheet", 50),
        ("M-ALU", "Aluminium bar", "RAW", "bar", 30),
        ("M-GLUE", "Industrial adhesive", "RAW", "litre", 20),
        ("PKG-CARTON", "Shipping carton", "PACKAGING", "piece", 100),
        ("FG-FRAME", "Finished steel frame", "FINISHED", "piece", 10),
    ],
    "inventory_lots": [
        (1, "WH-NASHIK", "M-STEEL", "ST-2201", 40, None),
        (2, "WH-PUNE", "M-STEEL", "ST-2202", 80, None),
        (3, "WH-SURAT", "M-STEEL", "ST-2203", 15, None),
        (4, "WH-NASHIK", "M-ALU", "AL-3101", 120, None),
        (5, "WH-NASHIK", "M-GLUE", "GL-4101", 25, "2026-11-18"),
        (6, "WH-PUNE", "M-GLUE", "GL-4102", 60, "2027-03-01"),
        (7, "WH-NASHIK", "PKG-CARTON", "CT-5101", 300, None),
        (8, "WH-PUNE", "FG-FRAME", "FR-6101", 12, None),
        (9, "WH-SURAT", "M-BOLT", "BT-7101", 150, None),
    ],
    "suppliers": [
        ("SUP-ACME", "Acme Steel", "Mumbai", 0.78, 0.96, 1),
        ("SUP-BETA", "Beta Metals", "Pune", 0.93, 0.91, 1),
        ("SUP-GAMMA", "Gamma Alloys", "Chennai", 0.88, 0.98, 1),
        ("SUP-DELTA", "Delta Packaging", "Nashik", 0.95, 0.90, 1),
    ],
    "supplier_offers": [
        ("SUP-ACME", "M-STEEL", 900.0, 10, 100),
        ("SUP-BETA", "M-STEEL", 1150.0, 3, 50),
        ("SUP-GAMMA", "M-STEEL", 1050.0, 7, 20),
        ("SUP-GAMMA", "M-ALU", 640.0, 6, 20),
        ("SUP-DELTA", "PKG-CARTON", 35.0, 2, 100),
    ],
    "purchase_orders": [
        ("PO-9001", "SUP-ACME", "M-STEEL", "WH-NASHIK", 200, 900.0, "OPEN", "2026-11-01",
         "2026-11-12", "2026-11-17", None, "Priya Rao", None),
        ("PO-9002", "SUP-DELTA", "PKG-CARTON", "WH-NASHIK", 500, 35.0, "OPEN", "2026-11-08",
         "2026-11-13", "2026-11-13", None, "Priya Rao", None),
    ],
    "machines": [
        ("MC-1", "Press line 1", "RUNNING", 25, 12000.0, 4, 50000.0),
        ("MC-2", "Press line 2", "DOWN", 20, 11000.0, 6, 45000.0),
        ("MC-3", "Welding cell", "IDLE", 15, 7000.0, 3, 30000.0),
    ],
    "products": [
        ("P-FRAME", "Steel frame"),
        ("P-BRACKET", "Aluminium bracket"),
    ],
    "machine_capabilities": [
        ("MC-1", "P-FRAME"),
        ("MC-1", "P-BRACKET"),
        ("MC-2", "P-BRACKET"),
        ("MC-3", "P-BRACKET"),
    ],
    "bom_lines": [
        ("P-FRAME", "M-STEEL", 1),
        ("P-FRAME", "PKG-CARTON", 1),
        ("P-BRACKET", "M-ALU", 2),
        ("P-BRACKET", "PKG-CARTON", 1),
    ],
    "customers": [
        ("C-100", "Sahyadri Motors", "Pune", 1),
        ("C-101", "Deccan Tools", "Hyderabad", 2),
    ],
    "sales_orders": [
        ("SO-1042", "C-100", "P-FRAME", 100, "2026-11-20", "2026-11-20", "OPEN"),
        ("SO-1043", "C-101", "P-BRACKET", 50, "2026-11-25", "2026-11-25", "OPEN"),
        ("SO-1041", "C-100", "P-FRAME", 80, "2026-11-03", "2026-11-03", "DELIVERED"),
        ("SO-1044", "C-101", "P-BRACKET", 30, "2026-11-09", "2026-11-12", "SHIPPED"),
    ],
    "production_orders": [
        ("MO-499", "P-FRAME", "MC-1", "WH-NASHIK", "SO-1041", 80, 80, "2026-10-28",
         "2026-11-01", "DONE"),
        ("MO-501", "P-FRAME", "MC-1", "WH-NASHIK", "SO-1042", 100, 0, "2026-11-13",
         "2026-11-18", "PLANNED"),
        ("MO-502", "P-BRACKET", "MC-2", "WH-NASHIK", "SO-1043", 50, 10, "2026-11-09",
         "2026-11-22", "BLOCKED"),
    ],
    "quality_inspections": [
        (1, "MO-502", "2026-11-09", 10, 2, "Burr on the cut edge"),
        (2, "MO-499", "2026-10-30", 40, 1, "Surface scratch"),
        (3, "MO-499", "2026-11-01", 40, 3, "Surface scratch"),
    ],
    "waste_records": [
        (1, "M-STEEL", "WH-NASHIK", 6, "SCRAP", "2026-11-07"),
        (2, "PKG-CARTON", "WH-NASHIK", 12, "DAMAGED", "2026-11-08"),
    ],
    "shipments": [
        ("SH-7001", "SO-1043", "BlueLine Logistics", "PLANNED", "2026-11-24", 0),
        ("SH-6999", "SO-1041", "BlueLine Logistics", "DELIVERED", "2026-11-03", 0),
        ("SH-7002", "SO-1044", "Konkan Freight", "DELAYED", "2026-11-12", 3),
    ],
}

# Parents are listed before the tables that point to them, so foreign keys are satisfied.
TABLE_ORDER = list(SEED_DATA)


def seed(conn: sqlite3.Connection) -> None:
    """Rebuild every table from scratch and fill it with the sample factory.

    Dropping the tables first means a database made by an older version gets the
    current table design.
    """
    tables = [row[0] for row in conn.execute(
        "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
    )]
    conn.execute("PRAGMA foreign_keys = OFF")
    for table in tables:
        conn.execute(f"DROP TABLE IF EXISTS {table}")  # noqa: S608 - names come from SQLite
    conn.execute("PRAGMA foreign_keys = ON")
    init_db(conn)
    with conn:
        for table in ["action_log", "disruptions", "stock_transfers", "production_moves",
                      "repair_jobs", *reversed(TABLE_ORDER)]:
            conn.execute(f"DELETE FROM {table}")  # noqa: S608 - fixed table names only
        for table in TABLE_ORDER:
            rows = SEED_DATA[table]
            marks = ", ".join("?" for _ in rows[0])
            conn.executemany(f"INSERT INTO {table} VALUES ({marks})", rows)  # noqa: S608


def main() -> None:
    path = default_path()
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    conn = connect(path)
    seed(conn)
    conn.close()
    print(f"Sample factory created in {path}")


if __name__ == "__main__":
    main()
