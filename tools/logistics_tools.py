"""The Logistics agent's tools. They read the factory database and cannot change it."""
from __future__ import annotations

from contextlib import closing
from datetime import date

from langchain_core.tools import tool

from scm import planning, queries

from .scm_access import current_date, material_exists, read_only_connection


@tool
def check_shipments() -> dict:
    """List shipments that haven't been delivered, with carrier, expected arrival, how many
    days after the customer's promised date, and any damaged units."""
    with closing(read_only_connection()) as conn:
        today = current_date()
        return {"today": today, "shipments": planning.shipment_status(conn, today)}


@tool
def find_customer_orders_at_risk(material_id: str) -> dict:
    """List open customer orders whose production needs this material."""
    with closing(read_only_connection()) as conn:
        if not material_exists(conn, material_id):
            return {"error": f"Unknown material: {material_id}"}
        return {"customer_orders": queries.affected_sales_orders(conn, material_id)}


@tool
def estimate_customer_delivery(
    material_id: str, warehouse_id: str, material_available_date: str
) -> dict:
    """Work out when each affected customer would receive their order, and how many days
    late, if the missing material arrives on material_available_date (such as 2026-11-13).
    Call it once for each arrival date you want to compare."""
    with closing(read_only_connection()) as conn:
        if not material_exists(conn, material_id):
            return {"error": f"Unknown material: {material_id}"}
        try:
            date.fromisoformat(material_available_date)
        except ValueError:
            return {"error": f"Not a date: {material_available_date}"}
        return {
            "material_available_date": material_available_date,
            "deliveries": planning.delivery_forecast(
                conn, material_id, warehouse_id, material_available_date
            ),
        }


@tool
def estimate_delivery_for_order(sales_order_id: str, ready_date: str) -> dict:
    """Work out when a customer receives an order that's ready to ship on ready_date (such
    as 2026-11-15), and how many days late that is. Use it for a broken-machine problem,
    with each possible finish date."""
    with closing(read_only_connection()) as conn:
        try:
            date.fromisoformat(ready_date)
            return planning.customer_delivery(conn, sales_order_id, ready_date)
        except ValueError as exc:
            return {"error": str(exc) if "Unknown" in str(exc) else f"Not a date: {ready_date}"}


LOGISTICS_TOOLS = [check_shipments, find_customer_orders_at_risk, estimate_customer_delivery,
                   estimate_delivery_for_order]
