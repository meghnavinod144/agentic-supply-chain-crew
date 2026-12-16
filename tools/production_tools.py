"""The Production agent's tools. They read the factory database and cannot change it."""
from __future__ import annotations

from contextlib import closing
from datetime import date

from langchain_core.tools import tool

from scm import planning

from .scm_access import material_exists, read_only_connection, unknown_material


@tool
def check_production_schedule() -> dict:
    """List every unfinished production order with its machine, dates and status, and
    whether its machine is running, idle or down."""
    with closing(read_only_connection()) as conn:
        return {"orders": planning.production_schedule(conn)}


@tool
def estimate_production_impact(
    material_id: str, warehouse_id: str, material_available_date: str
) -> dict:
    """Work out when each production order using a material would finish, and how many
    days late, if the material arrives on material_available_date (a date such as
    2026-11-13). Call it once for each arrival date you want to compare."""
    with closing(read_only_connection()) as conn:
        if not material_exists(conn, material_id):
            return unknown_material(conn, material_id)
        try:
            date.fromisoformat(material_available_date)
        except ValueError:
            return {"error": f"Not a date: {material_available_date}"}
        return {
            "material_available_date": material_available_date,
            "orders": planning.production_impact(
                conn, material_id, warehouse_id, material_available_date
            ),
        }


@tool
def find_alternative_machines(machine_id: str) -> dict:
    """For a machine that is down or overloaded, list other working machines, how many days
    each would need for its open order, and which orders each machine already has."""
    with closing(read_only_connection()) as conn:
        known = conn.execute("SELECT 1 FROM machines WHERE id = ?", (machine_id,)).fetchone()
        if not known:
            return {"error": f"Unknown machine: {machine_id}"}
        return {"machine_id": machine_id,
                "alternatives": planning.alternative_machines(conn, machine_id)}


PRODUCTION_TOOLS = [
    check_production_schedule,
    estimate_production_impact,
    find_alternative_machines,
]
