"""Finds the problem and works out the choices. This file is plain code, with no AI.

Everything here must be correct every time, so none of it is left to the model.
"""
from __future__ import annotations

import sqlite3

from scm import planning, queries
from scm.notifications import notify


def detect_disruption(conn: sqlite3.Connection, today: str) -> dict | None:
    """Find the most urgent late order that really leaves production short of material.

    A late delivery only counts if there's a shortage, and the delivery comes after the
    material is needed.
    """
    for order in queries.delayed_purchase_orders(conn, today):
        shortage = queries.material_shortage(
            conn, order["material_id"], order["warehouse_id"], today
        )
        if shortage["shortage"] == 0:
            continue
        starts = conn.execute(
            """
            SELECT MIN(p.start_date) AS need_by
            FROM production_orders p
            JOIN bom_lines b ON b.product_id = p.product_id
            WHERE b.material_id = ? AND p.warehouse_id = ? AND p.status <> 'DONE'
            """,
            (order["material_id"], order["warehouse_id"]),
        ).fetchone()
        need_by = max(starts["need_by"], today)
        if order["expected_date"] <= need_by:
            continue
        return {
            "id": f"D-{order['id']}",
            "kind": "SUPPLIER_DELAY",
            "reference": order["id"],
            "supplier_name": order["supplier_name"],
            "days_late": int(order["days_late"]),
            "expected_date": order["expected_date"],
            "material_id": order["material_id"],
            "warehouse_id": order["warehouse_id"],
            "shortage_qty": shortage["shortage"],
            "need_by": need_by,
            "customers_at_risk": [
                so["id"] for so in queries.affected_sales_orders(conn, order["material_id"])
            ],
        }
    return None


def build_options(conn: sqlite3.Connection, disruption: dict, today: str) -> list[dict]:
    """List every choice with its facts. A feasible one fully fixes the problem in time.

    Workable options come first, lowest immediate cost first. A transfer and a purchase
    don't cost the same kind of money, so each option states its side effect too.
    """
    material = disruption["material_id"]
    warehouse = disruption["warehouse_id"]
    qty = disruption["shortage_qty"]
    need_by = disruption["need_by"]
    options = []

    for transfer in queries.compare_transfers(conn, material, qty, warehouse, need_by, today):
        problems = []
        if not transfer["covers_full_need"]:
            problems.append(f"Still {transfer['still_short_by']} short")
        if not transfer["arrives_in_time"]:
            problems.append("Arrives too late")
        if not transfer["fits_in_destination"]:
            problems.append("Destination has too little space")
        source = transfer["from_warehouse_id"]
        options.append({
            "id": f"TRANSFER:{source}",
            "kind": "TRANSFER",
            "label": f"Transfer {transfer['transfer_qty']} from {source}",
            "source_id": source,
            "qty": transfer["transfer_qty"],
            "remaining_at_source": transfer["on_hand"] - transfer["transfer_qty"],
            "immediate_cost_inr": transfer["transport_cost_inr"],
            "arrival_date": transfer["arrival_date"],
            "feasible": not problems,
            "problems": problems,
            "side_effect": (
                f"{source} goes from {transfer['on_hand']} to "
                f"{transfer['on_hand'] - transfer['transfer_qty']} units. "
                "Cost is transport only, using stock already owned."
            ),
        })

    free_space = next(
        w["free_units"] for w in queries.warehouse_usage(conn) if w["warehouse_id"] == warehouse
    )
    for supplier in queries.compare_suppliers(conn, material, qty, need_by, today):
        problems = [] if supplier["arrives_in_time"] else [
            f"Arrives {supplier['days_after_need_by']} days too late"
        ]
        if supplier["order_qty"] > free_space:
            problems.append("Destination has too little space")
        extra = supplier["extra_units_due_to_minimum"]
        options.append({
            "id": f"BUY:{supplier['supplier_id']}",
            "kind": "BUY",
            "label": f"Buy {supplier['order_qty']} from {supplier['name']}",
            "source_id": supplier["supplier_id"],
            "qty": supplier["order_qty"],
            "immediate_cost_inr": supplier["total_cost_inr"],
            "arrival_date": supplier["arrival_date"],
            "feasible": not problems,
            "problems": problems,
            "side_effect": (
                "Adds new stock and keeps other warehouses unchanged."
                + (f" The supplier's minimum adds {extra} extra units." if extra else "")
            ),
        })

    reorder_point = conn.execute(
        "SELECT reorder_point FROM materials WHERE id = ?", (material,)
    ).fetchone()["reorder_point"]
    for option in options:
        # Customer dates only make sense for an option that brings all the missing material.
        partial = any(problem.startswith("Still") for problem in option["problems"])
        option["customer_impact"] = None if partial else planning.delivery_forecast(
            conn, material, warehouse, option["arrival_date"]
        )
        option["risk_flags"] = _risk_flags(conn, option, reorder_point, today)

    options.sort(key=lambda o: (not o["feasible"], o["immediate_cost_inr"], o["id"]))
    wait_impact = planning.delivery_forecast(
        conn, material, warehouse, disruption["expected_date"]
    )
    options.append({
        "id": "WAIT",
        "customer_impact": wait_impact,
        "risk_flags": [
            f"{item['customer_name']} gets order {item['sales_order_id']} "
            f"{item['days_late']} day(s) late"
            for item in wait_impact if item["days_late"]
        ],
        "kind": "WAIT",
        "label": f"Wait for {disruption['supplier_name']}",
        "source_id": None,
        "qty": 0,
        "immediate_cost_inr": 0.0,
        "arrival_date": disruption["expected_date"],
        "feasible": False,
        "problems": [f"Delivery on {disruption['expected_date']} misses {need_by}"],
        "side_effect": "No action is taken, and production waits for the material.",
    })
    return options


def _risk_flags(conn: sqlite3.Connection, option: dict, reorder_point: int, today: str) -> list:
    """Warnings a person should see before approving. They inform, they don't block."""
    flags = []
    if option["kind"] == "BUY":
        flags += planning.supplier_risk(conn, option["source_id"], today)["warnings"]
    elif option["kind"] == "TRANSFER":
        left = option["remaining_at_source"]
        if left < reorder_point:
            flags.append(
                f"Leaves {option['source_id']} with only {left} "
                f"(the factory-wide reorder point is {reorder_point})"
            )
    for item in option["customer_impact"] or []:
        if item["days_late"]:
            flags.append(f"{item['customer_name']} still {item['days_late']} day(s) late")
    return flags


def verify_action(conn: sqlite3.Connection, disruption: dict, option: dict, ref: str) -> dict:
    """Read the database again to confirm that the action really happened."""
    shortage = queries.material_shortage(
        conn, disruption["material_id"], disruption["warehouse_id"]
    )["shortage"]
    if option["kind"] == "TRANSFER":
        row = conn.execute("SELECT id FROM stock_transfers WHERE id = ?", (ref,)).fetchone()
        return {"record_found": row is not None, "shortage_now": shortage,
                "confirmed": row is not None and shortage == 0}
    row = conn.execute(
        "SELECT expected_date, status FROM purchase_orders WHERE id = ?", (ref,)
    ).fetchone()
    in_time = row is not None and row["expected_date"] <= disruption["need_by"]
    return {"record_found": row is not None, "shortage_now": shortage,
            "confirmed": row is not None and row["status"] == "OPEN" and in_time}


def monitor_disruption(conn: sqlite3.Connection, disruption_id: str, today: str) -> dict:
    """Check whether an approved fix has really solved the problem by this date."""
    item = conn.execute("SELECT * FROM disruptions WHERE id = ?", (disruption_id,)).fetchone()
    if item is None:
        raise ValueError(f"Unknown disruption: {disruption_id}")
    if item["status"] != "MITIGATED":
        return {"id": disruption_id, "status": item["status"],
                "detail": "No approved fix is waiting to be checked."}

    resolved = False
    overdue = False
    if item["action_type"] == "TRANSFER":
        transfer = conn.execute(
            "SELECT arrival_date FROM stock_transfers WHERE id = ?", (item["action_ref"],)
        ).fetchone()
        resolved = transfer["arrival_date"] <= today
        detail = f"Transfer {item['action_ref']} is due on {transfer['arrival_date']}."
    else:
        order = conn.execute(
            "SELECT status, expected_date FROM purchase_orders WHERE id = ?",
            (item["action_ref"],),
        ).fetchone()
        shortage = queries.material_shortage(
            conn, item["material_id"], item["warehouse_id"], today
        )["shortage"]
        resolved = order["status"] == "RECEIVED" and shortage == 0
        overdue = order["status"] == "OPEN" and order["expected_date"] < today
        detail = (
            f"Order {item['action_ref']} is {order['status']}, expected "
            f"{order['expected_date']}. Shortage is {shortage}."
        )

    if resolved:
        with conn:
            conn.execute(
                "UPDATE disruptions SET status = 'RESOLVED', resolved_on = ? WHERE id = ?",
                (today, disruption_id),
            )
        notify(conn, agent="manager", severity="success", today=today,
               link_page="operations", reference=disruption_id,
               key=f"resolved:{disruption_id}:{item['action_ref']}",
               title=f"Resolved: {disruption_id}", body=f"{detail}\n\nThe shortage is fixed.")
    return {"id": disruption_id, "status": "RESOLVED" if resolved else "MITIGATED",
            "overdue": overdue, "detail": detail}
