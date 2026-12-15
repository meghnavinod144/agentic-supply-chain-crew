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


MACHINE_REPORTS = {
    "production": (
        "**Problem:** Press line 2 is down, so MO-502 (40 brackets) is blocked.\n"
        "**Options:** the Welding cell (idle, 15 a day) and Press line 1 (busy with MO-501 "
        "first) can both make brackets."
    ),
    "supplier": "**Supplier view:** no supplier issue affects this machine problem.",
    "inventory": "**Stock:** materials for MO-502 are in stock; bolts are low.",
    "logistics": "**Customer:** Deccan Tools' SO-1043 is on time if MO-502 finishes by Nov 23.",
    "quality": "**Quality:** MO-502 had 20% rejects on Press line 2; moving it may help.",
    "risk": "**Biggest risk:** the Welding cell is slower than Press line 2.\nVERDICT: PROCEED",
}


def _member(name: str):
    def run(request: str) -> dict:
        scripted = MACHINE_REPORTS if " is down, so production order " in request else REPORTS
        return {"report": f"{TAG}\n{scripted[name]}", "tool_calls": []}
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
