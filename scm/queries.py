"""Read-only questions about the factory. Agents can use these freely."""
from __future__ import annotations

import sqlite3
from datetime import date, timedelta


def _rows(cursor: sqlite3.Cursor) -> list[dict]:
    return [dict(row) for row in cursor.fetchall()]


def delayed_purchase_orders(conn: sqlite3.Connection, today: str) -> list[dict]:
    """Open orders expected after their promised date, or already overdue."""
    return _rows(conn.execute(
        """
        SELECT po.id, po.material_id, po.warehouse_id, po.qty, po.promised_date,
               po.expected_date, s.id AS supplier_id, s.name AS supplier_name,
               julianday(MAX(po.expected_date, ?)) - julianday(po.promised_date) AS days_late
        FROM purchase_orders po
        JOIN suppliers s ON s.id = po.supplier_id
        WHERE po.status = 'OPEN'
          AND (po.expected_date > po.promised_date OR po.promised_date < ?)
        ORDER BY days_late DESC, po.id
        """,
        (today, today),
    ))


def stock_by_warehouse(
    conn: sqlite3.Connection, material_id: str, today: str | None = None
) -> list[dict]:
    """How much of a material each warehouse holds. With a date, expired stock isn't counted."""
    return _rows(conn.execute(
        """
        SELECT w.id AS warehouse_id, w.name, w.city, COALESCE(SUM(l.qty), 0) AS qty
        FROM warehouses w
        LEFT JOIN inventory_lots l
          ON l.warehouse_id = w.id AND l.material_id = ?
         AND (? IS NULL OR l.expiry_date IS NULL OR l.expiry_date >= ?)
        GROUP BY w.id
        ORDER BY qty DESC, w.id
        """,
        (material_id, today, today),
    ))


def supplier_options(conn: sqlite3.Connection, material_id: str) -> list[dict]:
    """Active suppliers who sell a material, fastest first."""
    return _rows(conn.execute(
        """
        SELECT s.id AS supplier_id, s.name, s.city, s.on_time_rate, s.quality_score,
               o.unit_price_inr, o.lead_time_days, o.min_order_qty
        FROM supplier_offers o
        JOIN suppliers s ON s.id = o.supplier_id
        WHERE o.material_id = ? AND s.active = 1
        ORDER BY o.lead_time_days, o.unit_price_inr
        """,
        (material_id,),
    ))


def affected_production_orders(conn: sqlite3.Connection, material_id: str) -> list[dict]:
    """Unfinished production that needs this material, and how much it still needs."""
    return _rows(conn.execute(
        """
        SELECT p.id, p.product_id, p.machine_id, p.warehouse_id, p.sales_order_id,
               p.due_date, p.status, (p.qty - p.qty_done) AS qty_remaining,
               (p.qty - p.qty_done) * b.qty_per_unit AS material_needed
        FROM production_orders p
        JOIN bom_lines b ON b.product_id = p.product_id
        WHERE b.material_id = ? AND p.status <> 'DONE'
        ORDER BY p.due_date, p.id
        """,
        (material_id,),
    ))


def affected_sales_orders(conn: sqlite3.Connection, material_id: str) -> list[dict]:
    """Customer orders that depend on production using this material."""
    return _rows(conn.execute(
        """
        SELECT DISTINCT so.id, so.customer_id, c.name AS customer_name, so.qty,
               so.promised_date, so.estimated_date, so.status
        FROM sales_orders so
        JOIN customers c ON c.id = so.customer_id
        JOIN production_orders p ON p.sales_order_id = so.id AND p.status <> 'DONE'
        JOIN bom_lines b ON b.product_id = p.product_id
        WHERE b.material_id = ? AND so.status = 'OPEN'
        ORDER BY so.promised_date, so.id
        """,
        (material_id,),
    ))


def material_shortage(
    conn: sqlite3.Connection, material_id: str, warehouse_id: str, today: str | None = None
) -> dict:
    """Compare what production at a warehouse needs with what it holds.

    With a date, expired stock isn't counted as available.
    """
    needed = conn.execute(
        """
        SELECT COALESCE(SUM((p.qty - p.qty_done) * b.qty_per_unit), 0) AS total
        FROM production_orders p
        JOIN bom_lines b ON b.product_id = p.product_id
        WHERE b.material_id = ? AND p.warehouse_id = ? AND p.status <> 'DONE'
        """,
        (material_id, warehouse_id),
    ).fetchone()["total"]
    on_hand = conn.execute(
        """
        SELECT COALESCE(SUM(qty), 0) AS total FROM inventory_lots
        WHERE material_id = ? AND warehouse_id = ?
          AND (? IS NULL OR expiry_date IS NULL OR expiry_date >= ?)
        """,
        (material_id, warehouse_id, today, today),
    ).fetchone()["total"]
    return {
        "material_id": material_id,
        "warehouse_id": warehouse_id,
        "needed": needed,
        "on_hand": on_hand,
        "shortage": max(0, needed - on_hand),
    }


def compare_suppliers(
    conn: sqlite3.Connection, material_id: str, qty: int, need_by: str, today: str
) -> list[dict]:
    """Work out each supplier's real cost and arrival date, best option first.

    The arithmetic and the ordering are plain code, so the AI can't get them wrong:
    suppliers who arrive in time come first, then the lowest total cost.
    """
    if qty <= 0:
        raise ValueError("Quantity must be greater than zero.")
    start = date.fromisoformat(today)
    deadline = date.fromisoformat(need_by)

    options = []
    for offer in supplier_options(conn, material_id):
        order_qty = max(qty, offer["min_order_qty"])
        arrival = start + timedelta(days=offer["lead_time_days"])
        options.append({
            "supplier_id": offer["supplier_id"],
            "name": offer["name"],
            "order_qty": order_qty,
            "extra_units_due_to_minimum": order_qty - qty,
            "unit_price_inr": offer["unit_price_inr"],
            "total_cost_inr": order_qty * offer["unit_price_inr"],
            "arrival_date": arrival.isoformat(),
            "days_after_need_by": max(0, (arrival - deadline).days),
            "arrives_in_time": arrival <= deadline,
            "on_time_rate": offer["on_time_rate"],
            "quality_score": offer["quality_score"],
        })
    return sorted(options, key=lambda o: (not o["arrives_in_time"], o["total_cost_inr"]))


def warehouse_usage(conn: sqlite3.Connection) -> list[dict]:
    """How full each warehouse is, fullest first."""
    return _rows(conn.execute(
        """
        SELECT w.id AS warehouse_id, w.name, w.capacity_units,
               COALESCE(SUM(l.qty), 0) AS units_stored,
               w.capacity_units - COALESCE(SUM(l.qty), 0) AS free_units
        FROM warehouses w
        LEFT JOIN inventory_lots l ON l.warehouse_id = w.id
        GROUP BY w.id
        ORDER BY 1.0 * COALESCE(SUM(l.qty), 0) / w.capacity_units DESC, w.id
        """
    ))


def compare_transfers(
    conn: sqlite3.Connection,
    material_id: str,
    qty: int,
    to_warehouse_id: str,
    need_by: str,
    today: str,
) -> list[dict]:
    """Work out which warehouses could send stock, and its cost and arrival, best first.

    A warehouse can only spare what its own production doesn't need, and expired stock
    doesn't count. Options that fully cover the need and arrive in time come first.
    """
    if qty <= 0:
        raise ValueError("Quantity must be greater than zero.")
    start = date.fromisoformat(today)
    deadline = date.fromisoformat(need_by)
    free_space = next(
        (w["free_units"] for w in warehouse_usage(conn) if w["warehouse_id"] == to_warehouse_id),
        None,
    )
    if free_space is None:
        raise ValueError(f"Unknown warehouse: {to_warehouse_id}")

    routes = conn.execute(
        """
        SELECT from_warehouse_id, transit_days, cost_per_unit_inr FROM warehouse_routes
        WHERE to_warehouse_id = ?
        """,
        (to_warehouse_id,),
    ).fetchall()

    options = []
    for route in routes:
        source = route["from_warehouse_id"]
        status = material_shortage(conn, material_id, source, today)
        spare = max(0, status["on_hand"] - status["needed"])
        if spare == 0:
            continue
        send_qty = min(spare, qty)
        arrival = start + timedelta(days=route["transit_days"])
        options.append({
            "from_warehouse_id": source,
            "on_hand": status["on_hand"],
            "needed_by_its_own_production": status["needed"],
            "spare_qty": spare,
            "transfer_qty": send_qty,
            "covers_full_need": send_qty == qty,
            "still_short_by": qty - send_qty,
            "transport_cost_inr": send_qty * route["cost_per_unit_inr"],
            "arrival_date": arrival.isoformat(),
            "arrives_in_time": arrival <= deadline,
            "fits_in_destination": send_qty <= free_space,
        })
    return sorted(options, key=lambda o: (
        not (o["covers_full_need"] and o["arrives_in_time"] and o["fits_in_destination"]),
        o["transport_cost_inr"],
    ))


def low_stock_materials(conn: sqlite3.Connection, today: str) -> list[dict]:
    """Materials whose usable stock across all warehouses is below their reorder point."""
    return _rows(conn.execute(
        """
        SELECT m.id AS material_id, m.name, m.reorder_point,
               COALESCE(SUM(l.qty), 0) AS total_stock
        FROM materials m
        LEFT JOIN inventory_lots l
          ON l.material_id = m.id AND (l.expiry_date IS NULL OR l.expiry_date >= ?)
        GROUP BY m.id
        HAVING total_stock < m.reorder_point
        ORDER BY m.id
        """,
        (today,),
    ))


def waste_summary(conn: sqlite3.Connection) -> list[dict]:
    """Recorded waste by material and reason, largest first."""
    return _rows(conn.execute(
        """
        SELECT w.material_id, m.name, w.reason, SUM(w.qty) AS total_qty
        FROM waste_records w
        JOIN materials m ON m.id = w.material_id
        GROUP BY w.material_id, w.reason
        ORDER BY total_qty DESC, w.material_id, w.reason
        """
    ))


def expiring_lots(conn: sqlite3.Connection, today: str, within_days: int) -> list[dict]:
    """Stock that expires within the given number of days, soonest first."""
    cutoff = (date.fromisoformat(today) + timedelta(days=within_days)).isoformat()
    return _rows(conn.execute(
        """
        SELECT l.lot_code, l.material_id, m.name AS material_name, l.warehouse_id, l.qty,
               l.expiry_date
        FROM inventory_lots l
        JOIN materials m ON m.id = l.material_id
        WHERE l.qty > 0 AND l.expiry_date IS NOT NULL AND l.expiry_date <= ?
        ORDER BY l.expiry_date, l.lot_code
        """,
        (cutoff,),
    ))
