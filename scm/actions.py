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
