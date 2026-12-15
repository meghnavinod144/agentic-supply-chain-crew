"""The Supplier agent's tools. They read the factory database and cannot change it.

The docstrings are written for the AI model, because they are how it decides which tool
to use. There are no tools here for placing orders: only the approval step can do that.
"""
from __future__ import annotations

from contextlib import closing

from langchain_core.tools import tool

from scm import queries

from .scm_access import current_date, material_exists, read_only_connection


@tool
def find_delayed_purchase_orders() -> dict:
    """List open purchase orders that are late or expected after their promised date.
    Call this first to see which suppliers are causing a problem."""
    with closing(read_only_connection()) as conn:
        today = current_date()
        return {"today": today, "delayed": queries.delayed_purchase_orders(conn, today)}


@tool
def check_material_shortage(material_id: str, warehouse_id: str) -> dict:
    """Compare how much of a material production at a warehouse needs with how much that
    warehouse holds. Use the material_id and warehouse_id from the delayed order."""
    with closing(read_only_connection()) as conn:
        if not material_exists(conn, material_id):
            return {"error": f"Unknown material: {material_id}"}
        return queries.material_shortage(conn, material_id, warehouse_id, current_date())


@tool
def find_affected_orders(material_id: str) -> dict:
    """Find the unfinished production orders and customer orders that depend on a material,
    with their dates. Use production start_date and due_date to decide when material is needed."""
    with closing(read_only_connection()) as conn:
        if not material_exists(conn, material_id):
            return {"error": f"Unknown material: {material_id}"}
        production = queries.affected_production_orders(conn, material_id)
        for order in production:
            row = conn.execute(
                "SELECT start_date FROM production_orders WHERE id = ?", (order["id"],)
            ).fetchone()
            order["start_date"] = row["start_date"]
        return {
            "production_orders": production,
            "customer_orders": queries.affected_sales_orders(conn, material_id),
        }


@tool
def compare_supplier_options(material_id: str, qty: int, need_by: str) -> dict:
    """Compare every active supplier for a material: total cost, arrival date, whether it
    arrives in time, and reliability. need_by is a date such as 2026-11-13. Results are
    sorted best first. Always use these calculated figures; never work them out yourself."""
    with closing(read_only_connection()) as conn:
        if not material_exists(conn, material_id):
            return {"error": f"Unknown material: {material_id}"}
        try:
            options = queries.compare_suppliers(conn, material_id, qty, need_by, current_date())
        except ValueError as exc:
            return {"error": str(exc)}
        return {"material_id": material_id, "qty_needed": qty, "need_by": need_by,
                "options": options}


SUPPLIER_TOOLS = [
    find_delayed_purchase_orders,
    check_material_shortage,
    find_affected_orders,
    compare_supplier_options,
]
