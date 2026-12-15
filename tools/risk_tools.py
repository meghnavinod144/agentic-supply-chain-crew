"""The Risk agent's tools. They read the factory database and cannot change it."""
from __future__ import annotations

from contextlib import closing

from langchain_core.tools import tool

from crew.options import build_options, detect_disruption
from scm import planning

from .scm_access import current_date, read_only_connection


@tool
def review_recovery_options(problem_id: str = "") -> dict:
    """Show a problem and every recovery option, with cost, dates, customer delivery dates,
    side effects and risk warnings, all calculated by code. Pass the problem id from your
    request, such as D-PO-9001; without one, the most urgent problem is shown."""
    with closing(read_only_connection()) as conn:
        today = current_date()
        disruption = detect_disruption(conn, today, problem_id=problem_id or None)
        if disruption is None:
            return {"disruption": None, "options": []}
        return {"disruption": disruption, "options": build_options(conn, disruption, today)}


@tool
def check_supplier_risk(supplier_id: str) -> dict:
    """Show a supplier's on-time rate, quality score, late open orders, materials it alone
    supplies, and warnings."""
    with closing(read_only_connection()) as conn:
        try:
            return planning.supplier_risk(conn, supplier_id, current_date())
        except ValueError as exc:
            return {"error": str(exc)}


RISK_TOOLS = [review_recovery_options, check_supplier_risk]
