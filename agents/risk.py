"""The Risk agent: a crew member with its own instructions and read-only tools."""
from __future__ import annotations

from tools.risk_tools import RISK_TOOLS

from .runner import build_agent, run_agent


def run_risk_agent(request: str, model=None) -> dict:
    agent = build_agent("risk", "scm_risk_system.md", RISK_TOOLS, model)
    return run_agent(agent, request)
