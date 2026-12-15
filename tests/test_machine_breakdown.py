"""Checks the crew handling a broken machine. Scripted agents, so no AI quota is used."""
import time

import pytest
from fastapi.testclient import TestClient

from crew import graph as crew_graph
from crew.graph import (
    allowed_agents,
    first_agent,
    open_checkpointer,
    pending_approval,
    start_run,
    submit_decision,
)
from crew.options import build_options, detect_all, detect_disruption, monitor_disruption
from scm import actions
from scm.db import connect
from scm.seed import SCENARIO_TODAY, seed

TODAY = SCENARIO_TODAY
PROBLEM = "D-MC-2-MO-502"


@pytest.fixture
def factory(tmp_path, monkeypatch):
    path = tmp_path / "factory.db"
    monkeypatch.setenv("SCM_DB_PATH", str(path))
    monkeypatch.delenv("SCM_TODAY", raising=False)
    conn = connect(str(path))
    seed(conn)
    yield conn
    conn.close()


def _team(calls=None):
    def member(name):
        def run(request):
            if calls is not None:
                calls.append((name, request))
            return {"report": "VERDICT: PROCEED" if name == "risk" else "ok", "tool_calls": []}
        return run
    return {name: member(name) for name in crew_graph.CREW_ORDER}


def _crew(tmp_path, calls=None, pick="MOVE:MC-3"):
    return crew_graph.build_crew(
        open_checkpointer(tmp_path / "runs.db"), _team(calls),
        lambda d, options, r: {"option_id": pick, "reason": "Cheapest, in time."},
        route=lambda state, allowed: allowed[0],
    )


def _options(factory):
    return {o["id"]: o for o in build_options(factory, detect_disruption(
        factory, TODAY, problem_id=PROBLEM), TODAY)}


def _order(factory):
    return factory.execute("SELECT * FROM production_orders WHERE id = 'MO-502'").fetchone()


def test_both_kinds_of_problem_are_found_most_urgent_first(factory):
    problems = detect_all(factory, TODAY)
    assert [(p["id"], p["kind"]) for p in problems] == [
        ("D-PO-9001", "SUPPLIER_DELAY"), (PROBLEM, "MACHINE_DOWN")]
    machine = problems[1]
    assert (machine["production_order_id"], machine["qty_remaining"], machine["need_by"]) == (
        "MO-502", 40, "2026-11-22")
    assert machine["customers_at_risk"] == ["SO-1043"]


def test_options_move_to_capable_machines_or_repair(factory):
    options = _options(factory)
    assert list(options) == ["MOVE:MC-3", "MOVE:MC-1", "REPAIR:MC-2", "WAIT"]
    welding = options["MOVE:MC-3"]
    assert (welding["immediate_cost_inr"], welding["finish_date"]) == (21000.0, "2026-11-12")
    assert welding["customer_impact"][0]["delivery_date"] == "2026-11-14"
    press = options["MOVE:MC-1"]
    assert (press["start_date"], press["finish_date"]) == ("2026-11-14", "2026-11-15")
    assert "Does 4 day(s) of its own work first" in press["risk_flags"]
    repair = options["REPAIR:MC-2"]
    assert (repair["immediate_cost_inr"], repair["finish_date"]) == (67000.0, "2026-11-17")
    assert options["WAIT"]["feasible"] is False


def test_a_machine_that_cannot_make_the_product_is_never_offered(factory):
    factory.execute("DELETE FROM machine_capabilities WHERE machine_id = 'MC-3'")
    assert "MOVE:MC-3" not in _options(factory)


def test_a_late_finish_is_not_feasible(factory):
    factory.execute("UPDATE production_orders SET due_date = '2026-11-12' WHERE id = 'MO-502'")
    feasible = [o for o, v in _options(factory).items() if v["feasible"]]
    assert feasible == ["MOVE:MC-3"]


def test_production_frames_a_machine_problem_and_risk_is_last(factory, tmp_path):
    calls = []
    start_run(_crew(tmp_path, calls), "run-m", focus=PROBLEM)
    names = [name for name, _ in calls]
    assert names[0] == "production"
    assert names[-1] == "risk"
    assert sorted(names) == sorted(crew_graph.CREW_ORDER)
    assert "Press line 2 (MC-2) is down" in calls[0][1]
    assert first_agent({"kind": "MACHINE_DOWN"}) == "production"
    assert allowed_agents([], None, "production") == ["production"]


def test_approving_a_move_moves_the_order_and_it_is_checked(factory, tmp_path):
    crew = _crew(tmp_path)
    start_run(crew, "run-m", focus=PROBLEM)
    assert pending_approval(crew, "run-m")["recommendation"]["option_id"] == "MOVE:MC-3"
    assert _order(factory)["machine_id"] == "MC-2"  # nothing changes before approval
    result = submit_decision(crew, "run-m", {"decision": "approve", "approver": "Priya Rao",
                                             "option_id": "MOVE:MC-3"})
    assert result["status"] == "MITIGATED"
    assert result["verification"]["confirmed"] is True
    order = _order(factory)
    assert (order["machine_id"], order["status"], order["start_date"]) == (
        "MC-3", "PLANNED", "2026-11-10")
    assert monitor_disruption(factory, PROBLEM, TODAY)["status"] == "RESOLVED"


def test_approving_a_repair_books_it_and_fixes_the_machine_when_ready(factory, tmp_path):
    crew = _crew(tmp_path, pick="REPAIR:MC-2")
    start_run(crew, "run-r", focus=PROBLEM)
    result = submit_decision(crew, "run-r", {"decision": "approve", "approver": "Priya Rao",
                                             "option_id": "REPAIR:MC-2"})
    assert result["status"] == "MITIGATED"
    job = factory.execute("SELECT * FROM repair_jobs").fetchone()
    assert (job["machine_id"], job["ready_date"], job["cost_inr"]) == ("MC-2", "2026-11-16",
                                                                      67000.0)
    assert monitor_disruption(factory, PROBLEM, "2026-11-15")["status"] == "MITIGATED"
    assert monitor_disruption(factory, PROBLEM, "2026-11-16")["status"] == "RESOLVED"
    machine = factory.execute("SELECT status FROM machines WHERE id = 'MC-2'").fetchone()
    assert machine["status"] == "RUNNING"
    assert _order(factory)["status"] == "PLANNED"


def test_the_move_saving_is_compared_with_repairing(factory, tmp_path):
    crew = _crew(tmp_path)
    start_run(crew, "run-m", focus=PROBLEM)
    submit_decision(crew, "run-m", {"decision": "approve", "approver": "A", "option_id": "MOVE:MC-3"})
    impact = factory.execute(
        "SELECT details FROM action_log WHERE action = 'ACTION_VERIFIED'").fetchone()["details"]
    assert '"saving_vs_next_best_inr": 46000.0' in impact  # ₹67,000 repair minus ₹21,000
    assert '"customer_days_late_avoided": null' in impact  # waiting has no delivery date


def test_facts_are_rechecked_before_a_move(factory, tmp_path):
    crew = _crew(tmp_path)
    start_run(crew, "run-m", focus=PROBLEM)
    factory.execute("UPDATE machines SET status = 'DOWN' WHERE id = 'MC-3'")
    factory.commit()
    result = submit_decision(crew, "run-m", {"decision": "approve", "approver": "A",
                                             "option_id": "MOVE:MC-3"})
    assert result["status"] == "REPLAN_NEEDED"
    assert _order(factory)["machine_id"] == "MC-2"


@pytest.mark.parametrize(
    ("change", "message"),
    [({"to_machine_id": "MC-9"}, "can't make"),
     ({"approved_by": ""}, "approver")],
)
def test_bad_moves_are_refused(factory, change, message):
    args = {"production_order_id": "MO-502", "to_machine_id": "MC-3",
            "start_date": TODAY, "finish_date": "2026-11-12", "approved_by": "A",
            "idempotency_key": "k", "today": TODAY, **change}
    with pytest.raises(actions.ActionRejected, match=message):
        actions.move_production(factory, **args)


def test_a_move_is_not_repeated_on_retry(factory):
    args = {"production_order_id": "MO-502", "to_machine_id": "MC-3", "start_date": TODAY,
            "finish_date": "2026-11-12", "approved_by": "A", "idempotency_key": "k",
            "today": TODAY}
    assert actions.move_production(factory, **args)["replayed"] is False
    assert actions.move_production(factory, **args)["replayed"] is True
    assert factory.execute("SELECT COUNT(*) FROM production_moves").fetchone()[0] == 1


def test_a_repair_is_only_for_a_machine_that_is_down(factory):
    with pytest.raises(actions.ActionRejected, match="isn't a machine that's down"):
        actions.book_repair(factory, machine_id="MC-1", ready_date=TODAY, cost_inr=1,
                            approved_by="A", idempotency_key="r", today=TODAY)


def test_the_screen_can_list_problems_and_run_the_crew_on_one(tmp_path, monkeypatch):
    database = tmp_path / "f.db"
    monkeypatch.setenv("SCM_DB_PATH", str(database))
    monkeypatch.setenv("SCM_REQUIRE_LOGIN", "0")
    monkeypatch.setenv("SCM_ACCOUNTS_DB", str(tmp_path / "accounts.db"))
    monkeypatch.setattr(crew_graph, "DEFAULT_CHECKPOINTS", tmp_path / "runs.db")
    conn = connect(str(database))
    seed(conn)
    conn.close()
    from webapp.control_api import main

    main._running.clear()
    client = TestClient(main.app)
    assert [p["id"] for p in client.get("/api/problems").json()] == ["D-PO-9001", PROBLEM]
    run_id = client.post("/api/runs", json={"mode": "practice", "focus": PROBLEM}).json()["run_id"]
    for _ in range(100):
        body = client.get(f"/api/runs/{run_id}").json()
        if not body["working"]:
            break
        time.sleep(0.05)
    assert body["approval"]["options"][0]["id"] == "MOVE:MC-3"
    reports = [e["report"] for e in body["events"] if e["type"] == "agent_report"]
    assert any("Press line 2 is down" in report for report in reports)
