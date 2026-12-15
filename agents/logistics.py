"""The Logistics agent: a crew member with its own instructions and read-only tools."""
from __future__ import annotations

from tools.logistics_tools import LOGISTICS_TOOLS

from .runner import build_agent, run_agent


def run_logistics_agent(request: str, model=None) -> dict:
    agent = build_agent("logistics", "scm_logistics_system.md", LOGISTICS_TOOLS, model)
    return run_agent(agent, request)
