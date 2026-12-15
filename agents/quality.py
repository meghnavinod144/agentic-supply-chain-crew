"""The Quality agent: a crew member with its own instructions and read-only tools."""
from __future__ import annotations

from tools.quality_tools import QUALITY_TOOLS

from .runner import build_agent, run_agent


def run_quality_agent(request: str, model=None) -> dict:
    agent = build_agent("quality", "scm_quality_system.md", QUALITY_TOOLS, model)
    return run_agent(agent, request)
