"""Updates from the crew to the person, passed on by the Manager.

Two kinds:
- Watch updates: each agent checks its own area for problems (plain code, no AI).
- Crew updates: steps of a crew run, such as a problem found or a decision needed.

A dedupe key means the same problem isn't reported twice.
"""
from __future__ import annotations

import sqlite3
from datetime import datetime

from . import planning, queries

AGENT_NAMES = {
    "manager": "Manager", "supplier": "Supplier", "inventory": "Inventory",
    "production": "Production", "logistics": "Logistics", "quality": "Quality", "risk": "Risk",
}


def notify(conn: sqlite3.Connection, *, agent: str, severity: str, title: str, body: str,
           today: str, link_page: str | None = None, reference: str | None = None,
           key: str | None = None) -> None:
    """Record one update. If the same key was already recorded, nothing happens."""
    with conn:
        conn.execute(
            """
            INSERT OR IGNORE INTO notifications (factory_day, created_at, agent, severity, title,
                                                 body, link_page, reference, dedupe_key)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (today, datetime.now().isoformat(timespec="seconds"), agent, severity, title, body,
             link_page, reference, key),
        )


def _via_manager(agent: str) -> str:
    return f"\n\n_Reported by the {AGENT_NAMES[agent]} agent and passed on by the Manager._"


def scan(conn: sqlite3.Connection, today: str) -> None:
    """Each agent checks its own area and reports anything new."""
    for order in queries.delayed_purchase_orders(conn, today):
        days = int(order["days_late"])
        notify(conn, agent="supplier", severity="warning", today=today, link_page="operations",
               reference=order["id"], key=f"late:{order['id']}:{order['expected_date']}",
               title=f"{order['supplier_name']} order {order['id']} is {days} days late",
               body=(f"**{order['supplier_name']}** now expects to deliver {order['qty']} "
                     f"{order['material_id']} to {order['warehouse_id']} on "
                     f"{order['expected_date']}, instead of {order['promised_date']}.\n\n"
                     "Next step: run the crew on the Operations page to see what this affects "
                     "and how to fix it." + _via_manager("supplier")))

    for order in planning.production_schedule(conn):
        if order["machine_status"] == "DOWN":
            notify(conn, agent="production", severity="critical", today=today,
                   link_page="factory", reference=order["machine_id"],
                   key=f"down:{order['machine_id']}:{order['id']}",
                   title=f"{order['machine_name']} is down",
                   body=(f"**{order['machine_name']}** ({order['machine_id']}) is down, so "
                         f"production order {order['id']} is blocked with "
                         f"{order['qty'] - order['qty_done']} units still to make, due "
                         f"{order['due_date']}.\n\nAsk the Production agent about other "
                         "machines that could take the work." + _via_manager("production")))

    for item in planning.shipment_status(conn, today):
        if item["status"] == "DELAYED" or item["damaged_qty"]:
            notify(conn, agent="logistics", severity="warning", today=today, link_page="factory",
                   reference=item["id"],
                   key=f"ship:{item['id']}:{item['status']}:{item['damaged_qty']}:{item['eta']}",
                   title=f"Shipment {item['id']} to {item['customer_name']} needs attention",
                   body=(f"Shipment **{item['id']}** with {item['carrier']} is "
                         f"{item['status'].lower()}, arriving {item['eta']} "
                         f"({item['days_after_promise']} day(s) after the promised date)"
                         + (f", with **{item['damaged_qty']} damaged** units"
                            if item["damaged_qty"] else "")
                         + ".\n\nConsider telling the customer, and arranging replacements "
                           "for damaged units." + _via_manager("logistics")))

    for result in planning.quality_results(conn):
        if result["above_limit"]:
            rate = round(result["reject_rate"] * 100)
            notify(conn, agent="quality", severity="warning", today=today, link_page="factory",
                   reference=result["production_order_id"],
                   key=f"quality:{result['production_order_id']}:{result['rejected']}",
                   title=f"{result['production_order_id']} has {rate}% rejects",
                   body=(f"{result['rejected']} of {result['checked']} inspected units of "
                         f"{result['product_id']} on {result['machine_id']} were rejected, "
                         f"above the {round(planning.HIGH_REJECT_RATE * 100)}% limit.\n\n"
                         "Suggested: check the machine and the cutting tools." +
                         _via_manager("quality")))

    for item in queries.low_stock_materials(conn, today):
        notify(conn, agent="inventory", severity="info", today=today, link_page="factory",
               reference=item["material_id"],
               key=f"low:{item['material_id']}:{item['total_stock']}",
               title=f"{item['name']} is running low",
               body=(f"Usable stock of **{item['name']}** is {item['total_stock']}, below its "
                     f"reorder point of {item['reorder_point']}.\n\nConsider ordering more."
                     + _via_manager("inventory")))

    for lot in queries.expiring_lots(conn, today, 14):
        notify(conn, agent="inventory", severity="warning", today=today, link_page="factory",
               reference=lot["lot_code"], key=f"expiry:{lot['lot_code']}:{lot['expiry_date']}",
               title=f"{lot['material_name']} lot {lot['lot_code']} expires {lot['expiry_date']}",
               body=(f"{lot['qty']} units of **{lot['material_name']}** in {lot['warehouse_id']} "
                     f"expire on {lot['expiry_date']}.\n\nUse it first, or move it to where "
                     "it's needed, to avoid waste." + _via_manager("inventory")))


def unread_count(conn: sqlite3.Connection, reader: str) -> int:
    return conn.execute(
        """
        SELECT COUNT(*) FROM notifications n
        WHERE NOT EXISTS (SELECT 1 FROM notification_reads r
                          WHERE r.notification_id = n.id AND r.reader = ?)
        """,
        (reader,),
    ).fetchone()[0]


def listing(conn: sqlite3.Connection, reader: str) -> list[dict]:
    rows = conn.execute(
        """
        SELECT n.*, EXISTS (SELECT 1 FROM notification_reads r
                            WHERE r.notification_id = n.id AND r.reader = ?) AS is_read
        FROM notifications n ORDER BY n.id DESC
        """,
        (reader,),
    ).fetchall()
    return [{**dict(row), "is_read": bool(row["is_read"])} for row in rows]


def mark_read(conn: sqlite3.Connection, reader: str, notification_id: int | None = None) -> None:
    with conn:
        if notification_id is None:
            conn.execute(
                "INSERT OR IGNORE INTO notification_reads SELECT id, ? FROM notifications",
                (reader,),
            )
        else:
            conn.execute(
                "INSERT OR IGNORE INTO notification_reads VALUES (?, ?)",
                (notification_id, reader),
            )
