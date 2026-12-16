"""The Quality agent's tools. They read the factory database and cannot change it."""
from __future__ import annotations

from contextlib import closing

from langchain_core.tools import tool

from scm import planning, queries

from .scm_access import material_exists, read_only_connection, unknown_material


@tool
def check_quality_results() -> dict:
    """Show the reject rate for each inspected production order, and whether it's above
    the factory's limit."""
    with closing(read_only_connection()) as conn:
        return {"limit": planning.HIGH_REJECT_RATE, "orders": planning.quality_results(conn)}


@tool
def find_recurring_defects() -> dict:
    """List defects that have been found in more than one inspection."""
    with closing(read_only_connection()) as conn:
        return {"recurring": planning.recurring_defects(conn)}


@tool
def compare_supplier_quality(material_id: str) -> dict:
    """Show the quality score of every active supplier of a material. Use it to check
    whether switching suppliers could bring a quality risk."""
    with closing(read_only_connection()) as conn:
        if not material_exists(conn, material_id):
            return unknown_material(conn, material_id)
        return {
            "material_id": material_id,
            "low_score_limit": planning.LOW_QUALITY_SCORE,
            "suppliers": [
                {"supplier_id": o["supplier_id"], "name": o["name"],
                 "quality_score": o["quality_score"]}
                for o in queries.supplier_options(conn, material_id)
            ],
        }


QUALITY_TOOLS = [check_quality_results, find_recurring_defects, compare_supplier_quality]
