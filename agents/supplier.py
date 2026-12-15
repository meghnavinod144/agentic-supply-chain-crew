"""The Supplier agent investigates supplier problems and compares what to buy."""
from __future__ import annotations

from tools.supplier_tools import SUPPLIER_TOOLS

from .runner import build_agent, run_agent


def run_supplier_agent(request: str, model=None) -> dict:
    agent = build_agent("supplier", "supplier_agent_system.md", SUPPLIER_TOOLS, model)
    return run_agent(agent, request)
