"""Production, delivery, quality and supplier-risk calculations. Plain code, no AI.

Simplification: production on an order can't start until all the missing material is
there, and finished goods leave the plant the day production finishes.
"""
from __future__ import annotations

import math
import sqlite3
from datetime import date, timedelta

# The limits that turn a fact into a risk warning. Change them here, in one place.
LOW_ON_TIME_RATE = 0.85
LOW_QUALITY_SCORE = 0.92
HIGH_REJECT_RATE = 0.05


def _rows(cursor: sqlite3.Cursor) -> list[dict]:
    return [dict(row) for row in cursor.fetchall()]


def _day(text: str) -> date:
    return date.fromisoformat(text)


def production_schedule(conn: sqlite3.Connection) -> list[dict]:
    """Every unfinished production order with its machine's status."""
    return _rows(conn.execute(
        """
        SELECT p.id, p.product_id, p.machine_id, m.name AS machine_name,
               m.status AS machine_status, m.capacity_per_day, p.warehouse_id,
               p.sales_order_id, p.qty, p.qty_done, p.start_date, p.due_date, p.status
        FROM production_orders p
        JOIN machines m ON m.id = p.machine_id
        WHERE p.status <> 'DONE'
        ORDER BY p.due_date, p.id
        """
    ))


def production_impact(
    conn: sqlite3.Connection, material_id: str, warehouse_id: str, available_date: str
) -> list[dict]:
    """When each order using this material would finish if the material arrives that day."""
    results = []
    for order in production_schedule(conn):
        uses_material = conn.execute(
            "SELECT 1 FROM bom_lines WHERE product_id = ? AND material_id = ?",
            (order["product_id"], material_id),
        ).fetchone()
        if not uses_material or order["warehouse_id"] != warehouse_id:
            continue
        remaining = order["qty"] - order["qty_done"]
        item = {
            "production_order_id": order["id"],
            "sales_order_id": order["sales_order_id"],
            "machine_id": order["machine_id"],
            "qty_remaining": remaining,
            "due_date": order["due_date"],
        }
        if order["machine_status"] == "DOWN":
            results.append({**item, "blocked": True, "reason": "Machine is down",
                            "finish_date": None, "days_late": None})
            continue
        days = math.ceil(remaining / order["capacity_per_day"])
        start = max(_day(order["start_date"]), _day(available_date))
        finish = start + timedelta(days=max(days - 1, 0))
        results.append({
            **item,
            "blocked": False,
            "start_date": start.isoformat(),
            "production_days": days,
            "finish_date": finish.isoformat(),
            "days_late": max(0, (finish - _day(order["due_date"])).days),
        })
    return results


def alternative_machines(conn: sqlite3.Connection, machine_id: str) -> list[dict]:
    """Other working machines, how long each would take for this machine's open order,
    and which orders each machine already has, since a busy machine isn't really free."""
    order = conn.execute(
        """
        SELECT qty - qty_done AS remaining FROM production_orders
        WHERE machine_id = ? AND status <> 'DONE' ORDER BY due_date LIMIT 1
        """,
        (machine_id,),
    ).fetchone()
    remaining = order["remaining"] if order else None
    machines = _rows(conn.execute(
        """
        SELECT id AS machine_id, name, status, capacity_per_day FROM machines
        WHERE id <> ? AND status <> 'DOWN' ORDER BY capacity_per_day DESC, id
        """,
        (machine_id,),
    ))
    for machine in machines:
        machine["can_make"] = [row[0] for row in conn.execute(
            "SELECT product_id FROM machine_capabilities WHERE machine_id = ? ORDER BY 1",
            (machine["machine_id"],),
        )]
        machine["its_own_open_orders"] = [row[0] for row in conn.execute(
            "SELECT id FROM production_orders WHERE machine_id = ? AND status <> 'DONE'",
            (machine["machine_id"],),
        )]
        machine["days_for_its_open_order"] = (
            math.ceil(remaining / machine["capacity_per_day"]) if remaining else None
        )
    return machines


def machine_load_days(conn: sqlite3.Connection, machine_id: str) -> int:
    """Days of work a machine already has, from its own unfinished orders."""
    machine = conn.execute(
        "SELECT capacity_per_day FROM machines WHERE id = ?", (machine_id,)
    ).fetchone()
    remaining = conn.execute(
        """
        SELECT COALESCE(SUM(qty - qty_done), 0) FROM production_orders
        WHERE machine_id = ? AND status NOT IN ('DONE', 'BLOCKED')
        """,
        (machine_id,),
    ).fetchone()[0]
    return math.ceil(remaining / machine["capacity_per_day"]) if remaining else 0


def machines_that_can_make(conn: sqlite3.Connection, product_id: str) -> list[dict]:
    return _rows(conn.execute(
        """
        SELECT m.* FROM machines m
        JOIN machine_capabilities c ON c.machine_id = m.id
        WHERE c.product_id = ? ORDER BY m.id
        """,
        (product_id,),
    ))


def customer_delivery(
    conn: sqlite3.Connection, sales_order_id: str, ready_date: str | None
) -> dict:
    """When a customer would receive goods that are ready to ship on a given day."""
    row = conn.execute(
        """
        SELECT so.id, so.promised_date, c.name AS customer_name, c.transit_days
        FROM sales_orders so JOIN customers c ON c.id = so.customer_id WHERE so.id = ?
        """,
        (sales_order_id,),
    ).fetchone()
    if row is None:
        raise ValueError(f"Unknown customer order: {sales_order_id}")
    result = {"sales_order_id": row["id"], "customer_name": row["customer_name"],
              "promised_date": row["promised_date"]}
    if ready_date is None:
        return {**result, "delivery_date": None, "days_late": None,
                "note": "Can't be estimated while production is blocked."}
    delivered = _day(ready_date) + timedelta(days=row["transit_days"])
    return {**result, "delivery_date": delivered.isoformat(),
            "days_late": max(0, (delivered - _day(row["promised_date"])).days)}


def delivery_forecast(
    conn: sqlite3.Connection, material_id: str, warehouse_id: str, available_date: str
) -> list[dict]:
    """Customer delivery dates if the missing material arrives on the given day."""
    return [
        customer_delivery(conn, item["sales_order_id"], item["finish_date"])
        for item in production_impact(conn, material_id, warehouse_id, available_date)
        if item["sales_order_id"]
    ]


def shipment_status(conn: sqlite3.Connection, today: str) -> list[dict]:
    """Shipments that haven't been delivered, with any delay or damage."""
    shipments = _rows(conn.execute(
        """
        SELECT sh.id, sh.sales_order_id, c.name AS customer_name, sh.carrier, sh.status,
               sh.eta, sh.damaged_qty, so.promised_date
        FROM shipments sh
        JOIN sales_orders so ON so.id = sh.sales_order_id
        JOIN customers c ON c.id = so.customer_id
        WHERE sh.status NOT IN ('DELIVERED')
        ORDER BY sh.eta, sh.id
        """
    ))
    for shipment in shipments:
        shipment["days_after_promise"] = max(
            0, (_day(shipment["eta"]) - _day(shipment["promised_date"])).days
        )
        shipment["eta_has_passed"] = shipment["eta"] < today
    return shipments


def quality_results(conn: sqlite3.Connection) -> list[dict]:
    """Reject rate for each production order that has been inspected."""
    rows = _rows(conn.execute(
        """
        SELECT q.production_order_id, p.product_id, p.machine_id,
               SUM(q.qty_checked) AS checked, SUM(q.qty_rejected) AS rejected
        FROM quality_inspections q
        JOIN production_orders p ON p.id = q.production_order_id
        GROUP BY q.production_order_id
        ORDER BY q.production_order_id
        """
    ))
    for row in rows:
        row["reject_rate"] = round(row["rejected"] / row["checked"], 3)
        row["above_limit"] = row["reject_rate"] > HIGH_REJECT_RATE
    return rows


def recurring_defects(conn: sqlite3.Connection) -> list[dict]:
    """Defects found in more than one inspection."""
    return _rows(conn.execute(
        """
        SELECT q.defect, p.product_id, COUNT(*) AS inspections, SUM(q.qty_rejected) AS rejected
        FROM quality_inspections q
        JOIN production_orders p ON p.id = q.production_order_id
        WHERE q.defect IS NOT NULL
        GROUP BY q.defect, p.product_id
        HAVING COUNT(*) > 1
        ORDER BY rejected DESC
        """
    ))


def supplier_risk(conn: sqlite3.Connection, supplier_id: str, today: str) -> dict:
    """A supplier's reliability, quality, late orders, and materials only it can supply."""
    supplier = conn.execute("SELECT * FROM suppliers WHERE id = ?", (supplier_id,)).fetchone()
    if supplier is None:
        raise ValueError(f"Unknown supplier: {supplier_id}")
    late = conn.execute(
        """
        SELECT COUNT(*) FROM purchase_orders
        WHERE supplier_id = ? AND status = 'OPEN'
          AND (expected_date > promised_date OR promised_date < ?)
        """,
        (supplier_id, today),
    ).fetchone()[0]
    only_source = [row[0] for row in conn.execute(
        """
        SELECT material_id FROM supplier_offers o
        WHERE supplier_id = ? AND NOT EXISTS (
            SELECT 1 FROM supplier_offers x JOIN suppliers s ON s.id = x.supplier_id
            WHERE x.material_id = o.material_id AND x.supplier_id <> o.supplier_id
              AND s.active = 1
        )
        """,
        (supplier_id,),
    )]
    warnings = []
    if supplier["on_time_rate"] < LOW_ON_TIME_RATE:
        warnings.append(f"Often late: on time {supplier['on_time_rate']:.0%} of the time")
    if supplier["quality_score"] < LOW_QUALITY_SCORE:
        warnings.append(f"Lower quality score: {supplier['quality_score']:.0%}")
    if late:
        warnings.append(f"{late} open order(s) running late")
    if only_source:
        warnings.append(f"Only active source of {', '.join(only_source)}")
    return {"supplier_id": supplier_id, "name": supplier["name"],
            "on_time_rate": supplier["on_time_rate"],
            "quality_score": supplier["quality_score"], "late_open_orders": late,
            "only_source_of": only_source, "warnings": warnings}
