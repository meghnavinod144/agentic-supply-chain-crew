"""The crew's workflow, built with LangGraph.

    detect -> manager <-> specialists -> plan -> approval (pauses) -> execute -> finish

The AI investigates, writes reports, and recommends an option. Plain code detects the
problem, works out the options, checks the human's decision, and carries it out.
"""
from __future__ import annotations

import json
import operator
import re
import sqlite3
from pathlib import Path
from typing import Annotated, TypedDict

from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt

from agents.inventory import run_inventory_agent
from agents.logistics import run_logistics_agent
from agents.production import run_production_agent
from agents.quality import run_quality_agent
from agents.risk import run_risk_agent
from agents.supplier import run_supplier_agent
from scm import actions
from scm.db import ROOT, connect, init_db
from scm.notifications import AGENT_NAMES, notify
from tools.scm_access import current_date

from .options import build_options, detect_disruption, verify_action

PROMPTS = Path(__file__).parent.parent / "prompts"
CREW_ORDER = ["supplier", "inventory", "production", "logistics", "quality", "risk"]
FIRST, LAST = "supplier", "risk"  # the supplier frames the problem; risk is the final check
MIDDLE = [name for name in CREW_ORDER if name not in (FIRST, LAST)]
MANAGER_ACTOR = "manager-agent"
REPORT_CHARS = 2000  # keeps each report small, so runs use fewer tokens
DEFAULT_CHECKPOINTS = ROOT / "data" / "crew_checkpoints.db"


class CrewState(TypedDict, total=False):
    run_id: str
    mode: str
    focus: str | None
    today: str
    disruption: dict | None
    visited: list[str]
    reports: dict[str, str]
    failed_agents: list[str]
    pending_question: dict | None
    next_agent: str
    risk_verdict: str
    options: list[dict]
    recommendation: dict
    decision: dict
    execution: dict
    verification: dict
    status: str
    events: Annotated[list[dict], operator.add]


def _event(kind: str, **details) -> dict:
    return {"type": kind, **details}


def _conn() -> sqlite3.Connection:
    conn = connect()
    init_db(conn)
    return conn


def find_followup(report: str, sender: str) -> dict | None:
    """Find a line where one agent asks another crew member a question."""
    match = re.search(r"FOLLOWUP:\s*(\w+)\s*[-:—]\s*(.+)", report)
    if not match:
        return None
    target = match[1].lower()
    if target not in CREW_ORDER or target == sender:
        return None
    return {"from": sender, "to": target, "question": match[2].strip()}


def first_agent(disruption: dict | None) -> str:
    """Who frames the problem: Production for a broken machine, Supplier otherwise."""
    return "production" if disruption and disruption["kind"] == "MACHINE_DOWN" else FIRST


def describe(disruption: dict) -> str:
    """The problem in one paragraph, for the agents' requests."""
    customers = ", ".join(disruption["customers_at_risk"]) or "none"
    if disruption["kind"] == "MACHINE_DOWN":
        return (f"Problem {disruption['id']}: {disruption['machine_name']} "
                f"({disruption['reference']}) is down, so production order "
                f"{disruption['production_order_id']} ({disruption['qty_remaining']} units of "
                f"{disruption['product_id']}) is blocked. It is due {disruption['need_by']}. "
                f"Customer orders at risk: {customers}.")
    return (f"Problem {disruption['id']}: {disruption['supplier_name']} order "
            f"{disruption['reference']} is {disruption['days_late']} days late. "
            f"{disruption['warehouse_id']} is {disruption['shortage_qty']} units short of "
            f"{disruption['material_id']}, needed by {disruption['need_by']}. "
            f"Customer orders at risk: {customers}.")


def allowed_agents(visited: list[str], pending_question: dict | None,
                   first: str = FIRST) -> list[str]:
    """Which crew members may work next. These are rules, so they always hold:

    - The Supplier agent goes first, and the Risk agent always goes last.
    - Every crew member runs exactly once, so the crew always finishes.
    - A question to a crew member who hasn't worked yet is answered next.
    When more than one is allowed, the Manager's AI chooses the order.
    """
    if first not in visited:
        return [first]
    waiting = [name for name in CREW_ORDER if name not in visited and name != LAST]
    if pending_question and pending_question["to"] in waiting:
        return [pending_question["to"]]
    if waiting:
        return waiting
    return [] if LAST in visited else [LAST]


def find_verdict(report: str) -> str:
    match = re.search(r"VERDICT:\s*(PROCEED|CAUTION|HALT)", report)
    return match[1] if match else "MISSING"


def ai_route(state: dict, allowed: list[str]) -> str:
    """Ask the AI which allowed crew member should work next."""
    import llm

    system = (PROMPTS / "manager_routing.md").read_text(encoding="utf-8")
    done = {name: report[:600] for name, report in state.get("reports", {}).items()}
    user = json.dumps({"problem": state.get("disruption"), "finished_reports": done,
                       "choose_one_of": allowed}, indent=1)
    return llm.complete(system, user, agent="manager").strip().lower()


def choose_route(state: dict, allowed: list[str], route, label: str = "ai") -> tuple[str, str]:
    """Use the router's choice only if it's allowed; otherwise take the first allowed.

    label says who chose: "ai" normally, "practice" for Practice mode's scripted router.
    """
    if len(allowed) == 1:
        return allowed[0], "rule"
    try:
        answer = route(state, allowed)
        picked = next((name for name in allowed if name == str(answer).strip().lower()), None)
        if picked is None:
            picked = next((name for name in allowed if name in str(answer).lower()), None)
        if picked:
            return picked, label
    except Exception:  # noqa: BLE001 - a routing failure must not stop the crew
        pass
    return allowed[0], "rule_fallback"


def rule_based_choice(options: list[dict]) -> dict | None:
    return next((option for option in options if option["feasible"]), None)


def ai_recommendation(disruption: dict, options: list[dict], reports: dict) -> dict:
    """Ask the AI to recommend an option. Failures are handled by choose_recommendation."""
    import llm

    system = (PROMPTS / "manager_system.md").read_text(encoding="utf-8")
    user = json.dumps(
        {"disruption": disruption, "options": options, "specialist_reports": reports},
        indent=1,
    )
    reply = llm.complete(system, user, agent="manager")
    match = re.search(r"\{.*\}", reply, re.DOTALL)
    if not match:
        raise ValueError("The model didn't reply with JSON.")
    return json.loads(match[0])


def choose_recommendation(
    disruption: dict, options: list[dict], reports: dict, recommend
) -> dict:
    """Use the AI's choice only if it's feasible, otherwise use the rule and say so."""
    best = rule_based_choice(options)
    feasible_ids = {option["id"] for option in options if option["feasible"]}
    try:
        answer = recommend(disruption, options, reports)
        reason = str(answer["reason"]).strip()
        if answer["option_id"] in feasible_ids and reason:
            # Practice mode labels itself, so a scripted answer is never shown as AI.
            source = "practice" if answer.get("source") == "practice" else "ai"
            return {"option_id": answer["option_id"], "reason": reason, "source": source,
                    "rule_based_option_id": best["id"]}
        problem = f"The AI chose an option that isn't allowed: {answer['option_id']}."
    except Exception as exc:  # noqa: BLE001 - a model failure must never block the human
        problem = f"The AI recommendation failed ({type(exc).__name__})."
    return {
        "option_id": best["id"],
        "reason": f"{problem} Showing the lowest-cost feasible option instead.",
        "source": "rule_fallback",
        "rule_based_option_id": best["id"],
    }


def check_decision(decision: dict, options: list[dict]) -> tuple[dict | None, str]:
    """Return the chosen option, or the reason the decision can't be accepted."""
    if not isinstance(decision, dict):
        return None, "The decision wasn't readable."
    if not str(decision.get("approver") or "").strip():
        return None, "A named approver is required."
    if decision.get("decision") == "reject":
        return None, ""
    if decision.get("decision") != "approve":
        return None, "The decision must be approve or reject."
    option = next((o for o in options if o["id"] == decision.get("option_id")), None)
    if option is None or not option["feasible"]:
        return None, f"{decision.get('option_id')} isn't a feasible option."
    return option, ""


def decision_impact(option: dict, options: list[dict]) -> dict:
    """What a decision achieved, recorded at the time so reports can add it up later.

    Saving: compared with the cheapest workable option of a different kind (for example,
    a transfer compared with buying, or moving work compared with repairing first).
    Delay avoided: compared with waiting, when waiting has a delivery date at all.
    """
    def worst_delay(choice: dict | None) -> int | None:
        impact = (choice or {}).get("customer_impact")
        if impact is None:
            return None
        return max((c["days_late"] or 0 for c in impact), default=0)

    wait = next((o for o in options if o["id"] == "WAIT"), None)
    alternatives = [o["immediate_cost_inr"] for o in options
                    if o["feasible"] and o["kind"] not in (option["kind"], "WAIT")]
    saving = max(0.0, min(alternatives) - option["immediate_cost_inr"]) if alternatives else 0.0
    waited, chosen = worst_delay(wait), worst_delay(option)
    return {
        "option_id": option["id"],
        "cost_inr": option["immediate_cost_inr"],
        "customer_days_late_avoided": (max(0, waited - (chosen or 0))
                                       if waited is not None else None),
        "saving_vs_next_best_inr": saving,
    }


def build_crew(
    checkpointer,
    specialists: dict | None = None,
    recommend=ai_recommendation,
    route=ai_route,
    route_label: str = "ai",
):
    """Assemble the workflow. Tests pass in scripted agents to avoid using AI quota."""
    team = specialists or {
        "supplier": run_supplier_agent,
        "inventory": run_inventory_agent,
        "production": run_production_agent,
        "logistics": run_logistics_agent,
        "quality": run_quality_agent,
        "risk": run_risk_agent,
    }

    def detect(state: CrewState) -> dict:
        today = state.get("today") or current_date()
        conn = _conn()
        try:
            disruption = detect_disruption(conn, today, problem_id=state.get("focus"))
            if disruption is None:
                return {"today": today, "disruption": None, "status": "NO_DISRUPTION",
                        "events": [_event("detected_nothing")]}
            with conn:
                conn.execute(
                    """
                    INSERT INTO disruptions (id, kind, reference, material_id, warehouse_id,
                                             shortage_qty, need_by, status, detected_on)
                    VALUES (?, ?, ?, ?, ?, ?, ?, 'OPEN', ?)
                    ON CONFLICT (id) DO UPDATE SET status = 'OPEN',
                        shortage_qty = excluded.shortage_qty, need_by = excluded.need_by
                    """,
                    (disruption["id"], disruption["kind"], disruption["reference"],
                     disruption["material_id"], disruption["warehouse_id"],
                     disruption["shortage_qty"], disruption["need_by"], today),
                )
            actions.log_event(conn, today, MANAGER_ACTOR, "DISRUPTION_DETECTED",
                              disruption["id"], disruption)
            notify(conn, agent="manager", severity="critical", today=today,
                   link_page="operations", reference=disruption["id"],
                   key=f"{state['run_id']}:detected",
                   title=(f"Machine problem: {disruption['title']}"
                          if disruption["kind"] == "MACHINE_DOWN" else
                          f"Supply problem: {disruption['shortage_qty']} "
                          f"{disruption['material_id']} short"),
                   body=describe(disruption) + "\n\nThe crew is investigating now.")
            return {
                "today": today, "disruption": disruption, "visited": [], "reports": {},
                "failed_agents": [], "pending_question": None, "risk_verdict": "NOT_RUN",
                "status": "INVESTIGATING",
                "events": [_event("detected", disruption=disruption)],
            }
        finally:
            conn.close()

    def manager(state: CrewState) -> dict:
        allowed = allowed_agents(state["visited"], state.get("pending_question"),
                                 first_agent(state.get("disruption")))
        if not allowed:
            return {"next_agent": "plan", "events": [_event("route", to="plan", source="rule")]}
        name, source = choose_route(state, allowed, route, route_label)
        return {"next_agent": name,
                "events": [_event("route", to=name, allowed=allowed, source=source)]}

    def specialist(name: str):
        def node(state: CrewState) -> dict:
            disruption = state["disruption"]
            question = state.get("pending_question")
            parts = [describe(disruption)]
            for sender, report in state["reports"].items():
                parts.append(f"Report from {sender}:\n{report[:REPORT_CHARS]}")
            if question and question["to"] == name:
                parts.append(f"Question from {question['from']}: {question['question']}")
            try:
                result = team[name]("\n\n".join(parts))
                report = result["report"]
                failed = list(state["failed_agents"])
                tool_calls = result["tool_calls"]
                event = _event("agent_report", agent=name, report=report, tool_calls=tool_calls,
                               model_calls=result.get("model_calls", 0))
            except Exception as exc:  # noqa: BLE001 - one failed agent must not hide the rest
                report = f"[{name} failed: {type(exc).__name__}. Its input is missing.]"
                failed = [*state["failed_agents"], name]
                event = _event("agent_failed", agent=name, error=type(exc).__name__)
            update = {
                "visited": [*state["visited"], name],
                "reports": {**state["reports"], name: report},
                "failed_agents": failed,
                "pending_question": find_followup(report, name),
                "events": [event],
            }
            if name == LAST:
                update["risk_verdict"] = "FAILED" if name in failed else find_verdict(report)
            conn = _conn()
            try:
                notify(conn, agent=name, severity="warning" if name in failed else "info",
                       today=state["today"], link_page="operations", reference=disruption["id"],
                       key=f"{state['run_id']}:{name}",
                       title=(f"{AGENT_NAMES[name]} couldn't finish its report" if name in failed
                              else f"{AGENT_NAMES[name]} reported to the Manager"),
                       body=report[:3000])
            finally:
                conn.close()
            return update
        return node

    def plan(state: CrewState) -> dict:
        conn = _conn()
        try:
            disruption = state["disruption"]
            options = build_options(conn, disruption, state["today"])
            if state.get("risk_verdict") == "HALT":
                with conn:
                    conn.execute("UPDATE disruptions SET status = 'ESCALATED' WHERE id = ?",
                                 (disruption["id"],))
                actions.log_event(conn, state["today"], MANAGER_ACTOR, "ESCALATED_RISK_HALT",
                                  disruption["id"], {"risk_report": state["reports"].get(LAST)})
                notify(conn, agent="manager", severity="critical", today=state["today"],
                       link_page="operations", reference=disruption["id"],
                       key=f"{state['run_id']}:escalated",
                       title="The Risk agent stopped the plan for a person to review",
                       body=("The Risk agent said HALT, so no approval was requested and nothing "
                             "changed.\n\n" + str(state["reports"].get(LAST, ""))[:2000]))
                return {"options": options, "status": "ESCALATED",
                        "events": [_event("escalated", reason="Risk agent said HALT",
                                          options=options)]}
            if rule_based_choice(options) is None:
                with conn:
                    conn.execute("UPDATE disruptions SET status = 'ESCALATED' WHERE id = ?",
                                 (disruption["id"],))
                actions.log_event(conn, state["today"], MANAGER_ACTOR, "ESCALATED_NO_OPTION",
                                  disruption["id"], {"options": [o["id"] for o in options]})
                notify(conn, agent="manager", severity="critical", today=state["today"],
                       link_page="operations", reference=disruption["id"],
                       key=f"{state['run_id']}:escalated",
                       title="No option can fix the supply problem in time",
                       body=("None of the options fixes the shortage in time, so it needs a "
                             "person's judgement. Nothing was changed."))
                return {"options": options, "status": "ESCALATED",
                        "events": [_event("escalated", options=options)]}
            recommendation = choose_recommendation(
                disruption, options, state["reports"], recommend
            )
            actions.log_event(conn, state["today"], MANAGER_ACTOR, "RECOMMENDED",
                              disruption["id"], recommendation)
            chosen = next(o for o in options if o["id"] == recommendation["option_id"])
            notify(conn, agent="manager", severity="warning", today=state["today"],
                   link_page="operations", reference=disruption["id"],
                   key=f"{state['run_id']}:decision",
                   title="Your decision is needed",
                   body=(f"The crew has finished. The Manager recommends **{chosen['label']}** "
                         f"({chosen['arrival_date']}, ₹{chosen['immediate_cost_inr']:,.0f}).\n\n"
                         f"{recommendation['reason']}\n\nRisk agent's verdict: "
                         f"{state.get('risk_verdict', 'NOT_RUN')}. Open Operations to approve "
                         "or reject."))
            return {"options": options, "recommendation": recommendation,
                    "status": "AWAITING_APPROVAL",
                    "events": [_event("recommendation", recommendation=recommendation,
                                      options=options)]}
        finally:
            conn.close()

    def approval(state: CrewState) -> dict:
        # interrupt() freezes the run here and saves it to disk. Nothing has changed yet.
        decision = interrupt({
            "type": "approval_request",
            "disruption": state["disruption"],
            "options": state["options"],
            "recommendation": state["recommendation"],
            "failed_agents": state["failed_agents"],
            "risk_verdict": state.get("risk_verdict", "NOT_RUN"),
            "risk_report": state["reports"].get(LAST, ""),
        })
        return {"decision": decision,
                "events": [_event("human_decision", decision=decision)]}

    def execute(state: CrewState) -> dict:
        disruption, today = state["disruption"], state["today"]
        decision = state["decision"]
        conn = _conn()
        try:
            option, problem = check_decision(decision, state["options"])
            named = decision.get("approver") if isinstance(decision, dict) else None
            approver = str(named or "unknown")
            if option is None:
                status = "INVALID_DECISION" if problem else "REJECTED"
                if status == "REJECTED":
                    with conn:
                        conn.execute("UPDATE disruptions SET status = 'REJECTED' WHERE id = ?",
                                     (disruption["id"],))
                actions.log_event(conn, today, approver, status, disruption["id"],
                                  {"problem": problem} if problem else {})
                notify(conn, agent="manager", severity="info", today=today,
                       link_page="operations", reference=disruption["id"],
                       key=f"{state['run_id']}:{status.lower()}",
                       title=("Plan rejected, nothing changed" if status == "REJECTED"
                              else "Decision refused, nothing changed"),
                       body=problem or f"{approver} rejected the plan.")
                return {"status": status, "execution": {"done": False, "problem": problem},
                        "events": [_event(status.lower(), problem=problem)]}

            # Things may have changed during the wait, so check the facts again before acting.
            fresh = next(
                (o for o in build_options(conn, disruption, today) if o["id"] == option["id"]),
                None,
            )
            if fresh is None or not fresh["feasible"] or fresh["qty"] != option["qty"]:
                with conn:
                    conn.execute(
                        "UPDATE disruptions SET status = 'REPLAN_NEEDED' WHERE id = ?",
                        (disruption["id"],),
                    )
                problem = f"{option['id']} is no longer possible, so nothing was changed."
                actions.log_event(conn, today, approver, "REPLAN_NEEDED", disruption["id"],
                                  {"problem": problem})
                return {"status": "REPLAN_NEEDED",
                        "execution": {"done": False, "problem": problem},
                        "events": [_event("replan_needed", problem=problem)]}

            key = f"{state['run_id']}:{option['id']}"
            try:
                if option["kind"] == "MOVE":
                    result = actions.move_production(
                        conn, production_order_id=disruption["production_order_id"],
                        to_machine_id=option["source_id"], start_date=option["start_date"],
                        finish_date=option["finish_date"], approved_by=approver,
                        idempotency_key=key, today=today,
                    )
                elif option["kind"] == "REPAIR":
                    result = actions.book_repair(
                        conn, machine_id=option["source_id"], ready_date=option["start_date"],
                        cost_inr=option["immediate_cost_inr"], approved_by=approver,
                        idempotency_key=key, today=today,
                    )
                elif option["kind"] == "TRANSFER":
                    result = actions.transfer_stock(
                        conn, material_id=disruption["material_id"],
                        from_warehouse_id=option["source_id"],
                        to_warehouse_id=disruption["warehouse_id"], qty=option["qty"],
                        approved_by=approver, idempotency_key=key, today=today,
                    )
                else:
                    result = actions.create_purchase_order(
                        conn, supplier_id=option["source_id"],
                        material_id=disruption["material_id"],
                        warehouse_id=disruption["warehouse_id"], qty=option["qty"],
                        approved_by=approver, idempotency_key=key, today=today,
                    )
            except actions.ActionRejected as exc:
                return {"status": "REPLAN_NEEDED",
                        "execution": {"done": False, "problem": str(exc)},
                        "events": [_event("replan_needed", problem=str(exc))]}

            check = verify_action(conn, disruption, option, result["id"])
            status = "MITIGATED" if check["confirmed"] else "ESCALATED"
            with conn:
                conn.execute(
                    "UPDATE disruptions SET status = ?, action_type = ?, action_ref = ? "
                    "WHERE id = ?",
                    (status, option["kind"], result["id"], disruption["id"]),
                )
            impact = decision_impact(option, state["options"])
            actions.log_event(conn, today, MANAGER_ACTOR, "ACTION_VERIFIED", disruption["id"],
                              {"action_ref": result["id"], **check, "impact": impact})
            notify(conn, agent="manager", severity="success", today=today,
                   link_page="operations", reference=result["id"],
                   key=f"{state['run_id']}:done",
                   title=f"Done: {option['label']}",
                   body=(f"Approved by **{approver}**. Record {result['id']} was created and "
                         f"checked in the database. Due {option['arrival_date']}.\n\n"
                         + (f"Customer delay avoided: {impact['customer_days_late_avoided']} "
                            "day(s). " if impact["customer_days_late_avoided"] is not None
                            else "Without this, the customer order couldn't be delivered. ")
                         + "Saving compared with the next best option: "
                         f"₹{impact['saving_vs_next_best_inr']:,.0f}."))
            return {
                "status": status,
                "execution": {"done": True, "option_id": option["id"], "ref": result["id"],
                              "arrival_date": option["arrival_date"], "approver": approver},
                "verification": check,
                "events": [_event("executed", ref=result["id"], verification=check)],
            }
        finally:
            conn.close()

    graph = StateGraph(CrewState)
    graph.add_node("detect", detect)
    graph.add_node("manager", manager)
    for name in CREW_ORDER:
        graph.add_node(name, specialist(name))
        graph.add_edge(name, "manager")
    graph.add_node("plan", plan)
    graph.add_node("approval", approval)
    graph.add_node("execute", execute)

    graph.add_edge(START, "detect")
    graph.add_conditional_edges(
        "detect", lambda s: "manager" if s.get("disruption") else END, ["manager", END]
    )
    graph.add_conditional_edges(
        "manager", lambda s: s["next_agent"], [*CREW_ORDER, "plan"]
    )
    graph.add_conditional_edges(
        "plan", lambda s: "approval" if s["status"] == "AWAITING_APPROVAL" else END,
        ["approval", END],
    )
    graph.add_edge("approval", "execute")
    graph.add_edge("execute", END)
    return graph.compile(checkpointer=checkpointer)


def open_checkpointer(path: str | Path | None = None) -> SqliteSaver:
    """Save runs to a file, so an approval still waits after the program restarts."""
    conn = sqlite3.connect(str(path or DEFAULT_CHECKPOINTS), check_same_thread=False)
    saver = SqliteSaver(conn)
    saver.setup()
    return saver


def run_config(run_id: str) -> dict:
    return {"configurable": {"thread_id": run_id}}


def start_run(graph, run_id: str, today: str | None = None, mode: str = "live",
              focus: str | None = None) -> dict:
    """Start the crew. focus picks a problem by id; otherwise the most urgent one is used."""
    state = {"run_id": run_id, "mode": mode, "focus": focus, "events": []}
    if today:
        state["today"] = today
    return graph.invoke(state, run_config(run_id))


def pending_approval(graph, run_id: str) -> dict | None:
    snapshot = graph.get_state(run_config(run_id))
    for task in snapshot.tasks:
        for item in task.interrupts:
            return item.value
    return None


def submit_decision(graph, run_id: str, decision: dict) -> dict:
    """Give the human's decision to a paused run. It only works once per approval."""
    if pending_approval(graph, run_id) is None:
        raise ValueError(f"Run {run_id} isn't waiting for an approval.")
    return graph.invoke(Command(resume=decision), run_config(run_id))
