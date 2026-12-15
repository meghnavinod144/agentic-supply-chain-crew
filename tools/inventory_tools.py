"""The Inventory agent's tools. They read the factory database and cannot change it.

There are no tools here for moving stock: only the approval step can do that.
"""
from __future__ import annotations

from contextlib import closing

from langchain_core.tools import tool

from scm import queries

from .scm_access import current_date, material_exists, read_only_connection


@tool
def check_stock_across_warehouses(material_id: str) -> dict:
    """Show how much usable stock of a material each warehouse holds. Expired stock isn't
    counted. Call this first when asked where a material is."""
    with closing(read_only_connection()) as conn:
        if not material_exists(conn, material_id):
            return {"error": f"Unknown material: {material_id}"}
        return {
            "material_id": material_id,
            "warehouses": queries.stock_by_warehouse(conn, material_id, current_date()),
        }


@tool
def compare_transfer_options(
    material_id: str, qty: int, to_warehouse_id: str, need_by: str
) -> dict:
    """Compare moving stock from other warehouses: how much each can spare after its own
    production, transport cost, arrival date, and whether it covers the need. need_by is a
    date such as 2026-11-13. Results are sorted best first. Always use these calculated
    figures; never work them out yourself."""
    with closing(read_only_connection()) as conn:
        if not material_exists(conn, material_id):
            return {"error": f"Unknown material: {material_id}"}
        try:
            options = queries.compare_transfers(
                conn, material_id, qty, to_warehouse_id, need_by, current_date()
            )
        except ValueError as exc:
            return {"error": str(exc)}
        return {"material_id": material_id, "qty_needed": qty, "to": to_warehouse_id,
                "need_by": need_by, "options": options}


@tool
def find_low_stock() -> dict:
    """List materials whose total usable stock is below their reorder point."""
    with closing(read_only_connection()) as conn:
        return {"low_stock": queries.low_stock_materials(conn, current_date())}


@tool
def find_expiring_stock(within_days: int) -> dict:
    """List stock lots that expire within the given number of days, soonest first."""
    with closing(read_only_connection()) as conn:
        today = current_date()
        return {"today": today, "lots": queries.expiring_lots(conn, today, within_days)}


@tool
def check_warehouse_capacity() -> dict:
    """Show how full each warehouse is and how much free space it has."""
    with closing(read_only_connection()) as conn:
        return {"warehouses": queries.warehouse_usage(conn)}


@tool
def summarize_waste() -> dict:
    """Show recorded scrap, damage and expired waste by material."""
    with closing(read_only_connection()) as conn:
        return {"waste": queries.waste_summary(conn)}


INVENTORY_TOOLS = [
    check_stock_across_warehouses,
    compare_transfer_options,
    find_low_stock,
    find_expiring_stock,
    check_warehouse_capacity,
    summarize_waste,
]
