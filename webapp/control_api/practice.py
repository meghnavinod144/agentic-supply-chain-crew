"""Practice mode: scripted crew members, so the screen can be tested and demonstrated
without using any AI quota.

Everything except the agents' words is real: the database, the calculations, the
approval pause, the checks and the changes. Every report says it's a practice report.
"""
from __future__ import annotations

TAG = "[Practice mode: scripted report, no AI used]"

REPORTS = {
    "supplier": (
        "**Problem:** Acme Steel order PO-9001 is 5 days late.\n"
        "**Recommendation:** Beta Metals is the only supplier that arrives in time.\n"
        "FOLLOWUP: inventory - Can another warehouse send steel to Nashik?"
    ),
    "inventory": "**Recommendation:** Pune can spare 60 sheets, arriving 2026-11-11.",
    "production": "**If we wait:** MO-501 finishes 2 days late. MC-2 is down.",
    "logistics": "**If we wait:** Sahyadri Motors gets SO-1042 1 day late.",
    "quality": "**Supplier quality:** Beta Metals' score is below the limit.",
    "risk": "**Biggest risk:** Pune is left with 20 sheets.\nVERDICT: CAUTION",
}


def _member(name: str):
    def run(request: str) -> dict:
        return {"report": f"{TAG}\n{REPORTS[name]}", "tool_calls": []}
    return run


PRACTICE_TEAM = {name: _member(name) for name in REPORTS}


def practice_route(state: dict, allowed: list[str]) -> str:
    return allowed[0]


def practice_recommend(disruption: dict, options: list[dict], reports: dict) -> dict:
    best = next(option for option in options if option["feasible"])
    return {
        "option_id": best["id"],
        "reason": "Practice mode: no AI was used. This is the lowest-cost feasible option.",
        "source": "practice",
    }
