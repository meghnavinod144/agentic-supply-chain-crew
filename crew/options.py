"""Finds the problem and works out the choices. This file is plain code, with no AI.

Everything here must be correct every time, so none of it is left to the model.
"""
from __future__ import annotations

import sqlite3

from scm import planning, queries
from scm.notifications import notify


def supplier_delays(conn: sqlite3.Connection, today: str) -> list[dict]:
    """Late orders that really leave production short of material.

    A late delivery only counts if there's a shortage, and the delivery comes after the
    material is needed.
    """
    found = []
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
        found.append({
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
            "title": f"{order['supplier_name']} order {order['id']} is "
                     f"{int(order['days_late'])} days late",
        })
    return found


def machine_breakdowns(conn: sqlite3.Connection, today: str) -> list[dict]:
    """Unfinished production orders stuck on a machine that is down."""
    found = []
    for order in planning.production_schedule(conn):
        if order["machine_status"] != "DOWN":
            continue
        found.append({
            "id": f"D-{order['machine_id']}-{order['id']}",
            "kind": "MACHINE_DOWN",
            "reference": order["machine_id"],
            "machine_name": order["machine_name"],
            "production_order_id": order["id"],
            "product_id": order["product_id"],
            "qty_remaining": order["qty"] - order["qty_done"],
            "sales_order_id": order["sales_order_id"],
            "warehouse_id": order["warehouse_id"],
            "material_id": None,
            "shortage_qty": 0,
            "need_by": order["due_date"],
            "customers_at_risk": [order["sales_order_id"]] if order["sales_order_id"] else [],
            "title": f"{order['machine_name']} is down, so {order['id']} is blocked",
        })
    return found


def detect_all(conn: sqlite3.Connection, today: str) -> list[dict]:
    """Every open problem the crew can handle, most urgent first."""
    problems = supplier_delays(conn, today) + machine_breakdowns(conn, today)
    return sorted(problems, key=lambda p: (p["need_by"], p["id"]))


def detect_disruption(conn: sqlite3.Connection, today: str, kind: str | None = None,
                      problem_id: str | None = None) -> dict | None:
    """The most urgent problem, optionally of one kind, or a specific one by id."""
    for problem in detect_all(conn, today):
        if kind and problem["kind"] != kind:
            continue
        if problem_id and problem["id"] != problem_id:
            continue
        return problem
    return None


def build_options(conn: sqlite3.Connection, disruption: dict, today: str) -> list[dict]:
    """List every choice with its facts. A feasible one fully fixes the problem in time."""
    if disruption["kind"] == "MACHINE_DOWN":
        return _machine_options(conn, disruption, today)
    return _supply_options(conn, disruption, today)


def _machine_options(conn: sqlite3.Connection, disruption: dict, today: str) -> list[dict]:
    """Move the blocked work to another machine that can make it, or repair the broken one.

    Simplification: a machine finishes its own orders first, then takes the moved work.
    The cost is the machine's running cost for the days needed, plus any repair cost.
    """
    import math
    from datetime import date, timedelta

    broken = conn.execute("SELECT * FROM machines WHERE id = ?",
                          (disruption["reference"],)).fetchone()
    remaining = disruption["qty_remaining"]
    due = disruption["need_by"]
    start_day = date.fromisoformat(today)
    so = disruption["sales_order_id"]

    def plan(machine, wait_days: int, extra_cost: float) -> dict:
        days = math.ceil(remaining / machine["capacity_per_day"])
        start = start_day + timedelta(days=wait_days)
        finish = start + timedelta(days=days - 1)
        return {"start_date": start.isoformat(), "finish_date": finish.isoformat(),
                "production_days": days,
                "cost": extra_cost + days * machine["cost_per_day_inr"],
                "customer_impact": [planning.customer_delivery(conn, so, finish.isoformat())]
                if so else []}

    options = []
    for machine in planning.machines_that_can_make(conn, disruption["product_id"]):
        if machine["id"] == broken["id"] or machine["status"] == "DOWN":
            continue
        load = planning.machine_load_days(conn, machine["id"])
        result = plan(machine, load, 0.0)
        problems = [] if result["finish_date"] <= due else [
            f"Finishes {result['finish_date']}, after the due date {due}"]
        flags = []
        if load:
            flags.append(f"Does {load} day(s) of its own work first")
        if machine["capacity_per_day"] < broken["capacity_per_day"]:
            flags.append(f"Slower: {machine['capacity_per_day']} a day, against "
                         f"{broken['capacity_per_day']} on {broken['name']}")
        flags += [f"{c['customer_name']} still {c['days_late']} day(s) late"
                  for c in result["customer_impact"] if c["days_late"]]
        options.append({
            "id": f"MOVE:{machine['id']}", "kind": "MOVE",
            "label": f"Move {disruption['production_order_id']} to {machine['name']}",
            "source_id": machine["id"], "qty": remaining,
            "immediate_cost_inr": result["cost"], "arrival_date": result["finish_date"],
            "start_date": result["start_date"], "finish_date": result["finish_date"],
            "feasible": not problems, "problems": problems,
            "side_effect": (f"{broken['name']} stays down; book its repair separately. "
                            f"Cost is {result['production_days']} day(s) of running "
                            f"{machine['name']}."),
            "customer_impact": result["customer_impact"], "risk_flags": flags,
        })

    repair = plan(broken, broken["repair_days"], broken["repair_cost_inr"])
    problems = [] if repair["finish_date"] <= due else [
        f"Finishes {repair['finish_date']}, after the due date {due}"]
    options.append({
        "id": f"REPAIR:{broken['id']}", "kind": "REPAIR",
        "label": f"Repair {broken['name']} and wait",
        "source_id": broken["id"], "qty": remaining,
        "immediate_cost_inr": repair["cost"], "arrival_date": repair["finish_date"],
        "start_date": repair["start_date"], "finish_date": repair["finish_date"],
        "feasible": not problems, "problems": problems,
        "side_effect": (f"Fixes {broken['name']} for future work too. Includes the "
                        f"₹{broken['repair_cost_inr']:,.0f} repair."),
        "customer_impact": repair["customer_impact"],
        "risk_flags": [f"The order waits {broken['repair_days']} days for the repair"] + [
            f"{c['customer_name']} still {c['days_late']} day(s) late"
            for c in repair["customer_impact"] if c["days_late"]],
    })
    options.sort(key=lambda o: (not o["feasible"], o["immediate_cost_inr"], o["id"]))
    customers = ", ".join(disruption["customers_at_risk"]) or "no customer order"
    options.append({
        "id": "WAIT", "kind": "WAIT", "label": f"Leave {disruption['production_order_id']} blocked",
        "source_id": None, "qty": 0, "immediate_cost_inr": 0.0, "arrival_date": None,
        "feasible": False, "problems": ["The machine stays down, so the order can't finish"],
        "side_effect": "No action is taken.", "customer_impact": None,
        "risk_flags": [f"{customers} can't be delivered while the machine is down"],
    })
    return options


def _supply_options(conn: sqlite3.Connection, disruption: dict, today: str) -> list[dict]:
    """Transfers from other warehouses, purchases, or waiting for the late delivery.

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
    if option["kind"] == "MOVE":
        order = conn.execute(
            "SELECT p.machine_id, m.status FROM production_orders p "
            "JOIN machines m ON m.id = p.machine_id WHERE p.id = ?",
            (disruption["production_order_id"],),
        ).fetchone()
        moved = conn.execute("SELECT id FROM production_moves WHERE id = ?", (ref,)).fetchone()
        ok = bool(moved) and order["machine_id"] == option["source_id"] and order["status"] != "DOWN"
        return {"record_found": moved is not None, "shortage_now": None, "confirmed": ok}
    if option["kind"] == "REPAIR":
        job = conn.execute("SELECT ready_date FROM repair_jobs WHERE id = ?", (ref,)).fetchone()
        return {"record_found": job is not None, "shortage_now": None,
                "confirmed": job is not None and job["ready_date"] <= disruption["need_by"]}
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
    if item["action_type"] == "MOVE":
        move = conn.execute(
            "SELECT * FROM production_moves WHERE id = ?", (item["action_ref"],)
        ).fetchone()
        resolved = move["start_date"] <= today
        detail = (f"{move['production_order_id']} moved to {move['to_machine_id']}, starting "
                  f"{move['start_date']} and finishing {move['finish_date']}.")
    elif item["action_type"] == "REPAIR":
        job = conn.execute("SELECT * FROM repair_jobs WHERE id = ?",
                           (item["action_ref"],)).fetchone()
        resolved = job["ready_date"] <= today
        detail = f"Repair {job['id']} on {job['machine_id']} is due by {job['ready_date']}."
        if resolved:
            with conn:
                conn.execute("UPDATE machines SET status = 'RUNNING' WHERE id = ?",
                             (job["machine_id"],))
                conn.execute(
                    "UPDATE production_orders SET status = 'PLANNED' "
                    "WHERE machine_id = ? AND status = 'BLOCKED'",
                    (job["machine_id"],),
                )
    elif item["action_type"] == "TRANSFER":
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
