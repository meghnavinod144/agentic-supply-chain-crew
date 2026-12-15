"""The Inventory agent finds stock across warehouses and spots stock problems."""
from __future__ import annotations

from tools.inventory_tools import INVENTORY_TOOLS

from .runner import build_agent, run_agent


def run_inventory_agent(request: str, model=None) -> dict:
    agent = build_agent("inventory", "inventory_agent_system.md", INVENTORY_TOOLS, model)
    return run_agent(agent, request)
