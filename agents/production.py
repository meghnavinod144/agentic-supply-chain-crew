"""The Production Planning agent: a crew member with its own instructions and read-only tools."""
from __future__ import annotations

from tools.production_tools import PRODUCTION_TOOLS

from .runner import build_agent, run_agent


def run_production_agent(request: str, model=None) -> dict:
    agent = build_agent("production", "scm_production_system.md", PRODUCTION_TOOLS, model)
    return run_agent(agent, request)
