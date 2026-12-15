"""Changes to the factory's records. Every one needs a named human approver.

These functions are the only code that changes stock or creates orders. Each runs inside
a transaction (`with conn:`), so it either fully happens or does not happen at all.

Simplification: a transfer moves the stock straight away and records its arrival date.
It does not yet model goods being on a truck between warehouses.
"""
from __future__ import annotations

import json
import sqlite3
from datetime import date, timedelta


class ActionRejected(ValueError):
    """The action broke a business rule, so nothing was changed."""


def _require_approver(approved_by: str) -> str:
    approver = (approved_by or "").strip()
    if not approver:
        raise ActionRejected("A named human approver is required.")
    return approver


def _log(conn: sqlite3.Connection, today: str, actor: str, action: str, ref: str, details: dict):
    conn.execute(
        """
        INSERT INTO action_log (at_date, actor, action, reference, details)
        VALUES (?, ?, ?, ?, ?)
        """,
        (today, actor, action, ref, json.dumps(details, sort_keys=True)),
    )


def log_event(conn: sqlite3.Connection, today: str, actor: str, action: str, ref: str,
              details: dict) -> None:
    """Add one line to the permanent record."""
    with conn:
        _log(conn, today, actor, action, ref, details)


def receive_purchase_order(
    conn: sqlite3.Connection, *, po_id: str, received_by: str, today: str
) -> dict:
    """Record a delivery: the order closes, and its goods become usable stock."""
    receiver = (received_by or "").strip()
    if not receiver:
        raise ActionRejected("A named person must record the delivery.")
    with conn:
        order = conn.execute("SELECT * FROM purchase_orders WHERE id = ?", (po_id,)).fetchone()
        if order is None:
            raise ActionRejected(f"Unknown purchase order: {po_id}")
        if order["status"] == "RECEIVED":
            return {**dict(order), "replayed": True}
        if order["status"] != "OPEN":
            raise ActionRejected(f"{po_id} is {order['status']}, so it can't be received.")
        conn.execute(
            "UPDATE purchase_orders SET status = 'RECEIVED', received_date = ? WHERE id = ?",
            (today, po_id),
        )
        conn.execute(
            """
            INSERT INTO inventory_lots (warehouse_id, material_id, lot_code, qty, expiry_date)
            VALUES (?, ?, ?, ?, NULL)
            """,
            (order["warehouse_id"], order["material_id"], po_id, order["qty"]),
        )
        _log(conn, today, receiver, "RECEIVE_PURCHASE_ORDER", po_id, {"qty": order["qty"]})
        row = conn.execute("SELECT * FROM purchase_orders WHERE id = ?", (po_id,)).fetchone()
        return {**dict(row), "replayed": False}


def create_purchase_order(
    conn: sqlite3.Connection,
    *,
    supplier_id: str,
    material_id: str,
    warehouse_id: str,
    qty: int,
    approved_by: str,
    idempotency_key: str,
    today: str,
) -> dict:
    """Place an order using the supplier's stored price and lead time."""
    approver = _require_approver(approved_by)
    if qty <= 0:
        raise ActionRejected("Quantity must be greater than zero.")

    with conn:
        existing = conn.execute(
            "SELECT * FROM purchase_orders WHERE idempotency_key = ?", (idempotency_key,)
        ).fetchone()
        if existing:
            return {**dict(existing), "replayed": True}

        offer = conn.execute(
            """
            SELECT o.unit_price_inr, o.lead_time_days, o.min_order_qty
            FROM supplier_offers o
            JOIN suppliers s ON s.id = o.supplier_id
            WHERE o.supplier_id = ? AND o.material_id = ? AND s.active = 1
            """,
            (supplier_id, material_id),
        ).fetchone()
        if offer is None:
            raise ActionRejected(f"{supplier_id} has no active offer for {material_id}.")
        if qty < offer["min_order_qty"]:
            raise ActionRejected(
                f"{supplier_id} needs at least {offer['min_order_qty']} units; got {qty}."
            )

        count = conn.execute("SELECT COUNT(*) FROM purchase_orders").fetchone()[0]
        po_id = f"PO-{9001 + count}"
        expected = (date.fromisoformat(today) + timedelta(days=offer["lead_time_days"])).isoformat()
        conn.execute(
            """
            INSERT INTO purchase_orders (
                id, supplier_id, material_id, warehouse_id, qty, unit_price_inr, status,
                ordered_on, promised_date, expected_date, approved_by, idempotency_key
            ) VALUES (?, ?, ?, ?, ?, ?, 'OPEN', ?, ?, ?, ?, ?)
            """,
            (po_id, supplier_id, material_id, warehouse_id, qty, offer["unit_price_inr"],
             today, expected, expected, approver, idempotency_key),
        )
        _log(conn, today, approver, "CREATE_PURCHASE_ORDER", po_id, {
            "supplier_id": supplier_id, "material_id": material_id, "qty": qty,
            "total_inr": qty * offer["unit_price_inr"],
        })
        row = conn.execute("SELECT * FROM purchase_orders WHERE id = ?", (po_id,)).fetchone()
        return {**dict(row), "replayed": False}


def transfer_stock(
    conn: sqlite3.Connection,
    *,
    material_id: str,
    from_warehouse_id: str,
    to_warehouse_id: str,
    qty: int,
    approved_by: str,
    idempotency_key: str,
    today: str,
) -> dict:
    """Move stock along a known route, using the soonest-expiring usable lots first."""
    approver = _require_approver(approved_by)
    if qty <= 0:
        raise ActionRejected("Quantity must be greater than zero.")
    if from_warehouse_id == to_warehouse_id:
        raise ActionRejected("The two warehouses must be different.")

    with conn:
        existing = conn.execute(
            "SELECT * FROM stock_transfers WHERE idempotency_key = ?", (idempotency_key,)
        ).fetchone()
        if existing:
            return {**dict(existing), "replayed": True}

        route = conn.execute(
            """
            SELECT transit_days, cost_per_unit_inr FROM warehouse_routes
            WHERE from_warehouse_id = ? AND to_warehouse_id = ?
            """,
            (from_warehouse_id, to_warehouse_id),
        ).fetchone()
        if route is None:
            raise ActionRejected(f"No route from {from_warehouse_id} to {to_warehouse_id}.")

        # Expired stock can't be sent to production, so it doesn't count as available.
        lots = conn.execute(
            """
            SELECT * FROM inventory_lots
            WHERE warehouse_id = ? AND material_id = ? AND qty > 0
              AND (expiry_date IS NULL OR expiry_date >= ?)
            ORDER BY expiry_date IS NULL, expiry_date, lot_code
            """,
            (from_warehouse_id, material_id, today),
        ).fetchall()
        available = sum(lot["qty"] for lot in lots)
        if available < qty:
            raise ActionRejected(
                f"{from_warehouse_id} holds {available} of {material_id}; {qty} requested."
            )

        remaining = qty
        for lot in lots:
            if remaining == 0:
                break
            moved = min(lot["qty"], remaining)
            remaining -= moved
            conn.execute(
                "UPDATE inventory_lots SET qty = qty - ? WHERE id = ?", (moved, lot["id"])
            )
            conn.execute(
                """
                INSERT INTO inventory_lots (warehouse_id, material_id, lot_code, qty, expiry_date)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT (warehouse_id, material_id, lot_code)
                DO UPDATE SET qty = qty + excluded.qty
                """,
                (to_warehouse_id, material_id, lot["lot_code"], moved, lot["expiry_date"]),
            )

        count = conn.execute("SELECT COUNT(*) FROM stock_transfers").fetchone()[0]
        transfer_id = f"TR-{1001 + count}"
        arrival = (
            date.fromisoformat(today) + timedelta(days=route["transit_days"])
        ).isoformat()
        conn.execute(
            """
            INSERT INTO stock_transfers (
                id, material_id, from_warehouse_id, to_warehouse_id, qty, transferred_on,
                arrival_date, approved_by, idempotency_key
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (transfer_id, material_id, from_warehouse_id, to_warehouse_id, qty, today, arrival,
             approver, idempotency_key),
        )
        _log(conn, today, approver, "TRANSFER_STOCK", transfer_id, {
            "material_id": material_id, "from": from_warehouse_id, "to": to_warehouse_id,
            "qty": qty, "transport_cost_inr": qty * route["cost_per_unit_inr"],
        })
        row = conn.execute("SELECT * FROM stock_transfers WHERE id = ?", (transfer_id,)).fetchone()
        return {**dict(row), "replayed": False}


def move_production(
    conn: sqlite3.Connection,
    *,
    production_order_id: str,
    to_machine_id: str,
    start_date: str,
    finish_date: str,
    approved_by: str,
    idempotency_key: str,
    today: str,
) -> dict:
    """Move a production order to another machine that can make the product and works."""
    approver = _require_approver(approved_by)
    with conn:
        existing = conn.execute(
            "SELECT * FROM production_moves WHERE idempotency_key = ?", (idempotency_key,)
        ).fetchone()
        if existing:
            return {**dict(existing), "replayed": True}
        order = conn.execute(
            "SELECT * FROM production_orders WHERE id = ?", (production_order_id,)
        ).fetchone()
        if order is None or order["status"] == "DONE":
            raise ActionRejected(f"{production_order_id} isn't an unfinished production order.")
        machine = conn.execute(
            """
            SELECT m.status FROM machines m
            JOIN machine_capabilities c ON c.machine_id = m.id
            WHERE m.id = ? AND c.product_id = ?
            """,
            (to_machine_id, order["product_id"]),
        ).fetchone()
        if machine is None:
            raise ActionRejected(f"{to_machine_id} can't make {order['product_id']}.")
        if machine["status"] == "DOWN":
            raise ActionRejected(f"{to_machine_id} is down.")
        if to_machine_id == order["machine_id"]:
            raise ActionRejected(f"{production_order_id} is already on {to_machine_id}.")

        count = conn.execute("SELECT COUNT(*) FROM production_moves").fetchone()[0]
        move_id = f"MV-{2001 + count}"
        conn.execute(
            "UPDATE production_orders SET machine_id = ?, start_date = ?, status = 'PLANNED' "
            "WHERE id = ?",
            (to_machine_id, start_date, production_order_id),
        )
        conn.execute(
            """
            INSERT INTO production_moves (id, production_order_id, from_machine_id,
                to_machine_id, start_date, finish_date, approved_by, idempotency_key, created_on)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (move_id, production_order_id, order["machine_id"], to_machine_id, start_date,
             finish_date, approver, idempotency_key, today),
        )
        _log(conn, today, approver, "MOVE_PRODUCTION", move_id, {
            "production_order_id": production_order_id, "from": order["machine_id"],
            "to": to_machine_id, "start": start_date, "finish": finish_date,
        })
        row = conn.execute("SELECT * FROM production_moves WHERE id = ?", (move_id,)).fetchone()
        return {**dict(row), "replayed": False}


def book_repair(
    conn: sqlite3.Connection,
    *,
    machine_id: str,
    ready_date: str,
    cost_inr: float,
    approved_by: str,
    idempotency_key: str,
    today: str,
) -> dict:
    """Book a repair. The machine stays down until the repair's ready date."""
    approver = _require_approver(approved_by)
    with conn:
        existing = conn.execute(
            "SELECT * FROM repair_jobs WHERE idempotency_key = ?", (idempotency_key,)
        ).fetchone()
        if existing:
            return {**dict(existing), "replayed": True}
        machine = conn.execute("SELECT status FROM machines WHERE id = ?",
                               (machine_id,)).fetchone()
        if machine is None or machine["status"] != "DOWN":
            raise ActionRejected(f"{machine_id} isn't a machine that's down.")
        count = conn.execute("SELECT COUNT(*) FROM repair_jobs").fetchone()[0]
        job_id = f"RJ-{3001 + count}"
        conn.execute(
            """
            INSERT INTO repair_jobs (id, machine_id, booked_on, ready_date, cost_inr,
                                     approved_by, idempotency_key)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (job_id, machine_id, today, ready_date, cost_inr, approver, idempotency_key),
        )
        _log(conn, today, approver, "BOOK_REPAIR", job_id,
             {"machine_id": machine_id, "ready_date": ready_date, "cost_inr": cost_inr})
        row = conn.execute("SELECT * FROM repair_jobs WHERE id = ?", (job_id,)).fetchone()
        return {**dict(row), "replayed": False}
