"""Checks the whole crew workflow with scripted agents, so it uses no AI quota."""
import pytest

from crew import graph as crew_graph
from crew.graph import (
    allowed_agents,
    choose_recommendation,
    find_followup,
    open_checkpointer,
    pending_approval,
    start_run,
    submit_decision,
)
from crew.options import build_options, detect_disruption, monitor_disruption
from scm import actions, queries
from scm.db import connect
from scm.seed import SCENARIO_TODAY, seed

TODAY = SCENARIO_TODAY
RUN = "run-test"


def build_crew(checkpointer, team=None, recommend=None):
    """The real crew, with scripted routing so tests never call the AI."""
    return crew_graph.build_crew(
        checkpointer, team or _team(), recommend or _recommend(),
        route=lambda state, allowed: allowed[0],
    )


def _report(text):
    return lambda request: {"report": text, "tool_calls": []}


def _team(calls=None):
    def supplier(request):
        if calls is not None:
            calls.append(("supplier", request))
        return {"report": "Beta is in time.\nFOLLOWUP: inventory - any stock elsewhere?",
                "tool_calls": [{"tool": "x", "args": {}}]}

    def inventory(request):
        if calls is not None:
            calls.append(("inventory", request))
        return {"report": "Pune can send 60.", "tool_calls": []}

    return {
        "supplier": supplier,
        "inventory": inventory,
        "production": _report("Production starts 2026-11-13 if steel arrives."),
        "logistics": _report("Sahyadri Motors is on time if steel arrives."),
        "quality": _report("Beta Metals has a lower quality score."),
        "risk": _report("Workable.\nVERDICT: PROCEED"),
    }


def _recommend(option_id="TRANSFER:WH-PUNE"):
    return lambda disruption, options, reports: {"option_id": option_id, "reason": "Cheapest."}


@pytest.fixture
def factory(tmp_path, monkeypatch):
    path = tmp_path / "factory.db"
    monkeypatch.setenv("SCM_DB_PATH", str(path))
    monkeypatch.delenv("SCM_TODAY", raising=False)
    conn = connect(str(path))
    seed(conn)
    yield conn
    conn.close()


@pytest.fixture
def crew(factory, tmp_path):
    return build_crew(open_checkpointer(tmp_path / "runs.db"), _team(), _recommend())


def _stock(conn):
    return {r["warehouse_id"]: r["qty"] for r in queries.stock_by_warehouse(conn, "M-STEEL")}


def _counts(conn):
    return (
        conn.execute("SELECT COUNT(*) FROM purchase_orders").fetchone()[0],
        conn.execute("SELECT COUNT(*) FROM stock_transfers").fetchone()[0],
    )


def _approve(option="TRANSFER:WH-PUNE", approver="Priya Rao"):
    return {"decision": "approve", "approver": approver, "option_id": option}


def _status(conn, disruption_id="D-PO-9001"):
    return conn.execute(
        "SELECT status FROM disruptions WHERE id = ?", (disruption_id,)
    ).fetchone()["status"]


# Detecting the problem and working out the options


def test_the_late_supplier_is_detected_with_its_impact(factory):
    found = detect_disruption(factory, TODAY)
    assert found["id"] == "D-PO-9001"
    assert (found["shortage_qty"], found["need_by"]) == (60, "2026-11-13")
    assert found["customers_at_risk"] == ["SO-1042"]


def test_a_late_order_with_no_shortage_is_not_a_disruption(factory):
    factory.execute("UPDATE inventory_lots SET qty = 100 WHERE lot_code = 'ST-2201'")
    assert detect_disruption(factory, TODAY, kind="SUPPLIER_DELAY") is None


def test_a_late_order_that_still_arrives_in_time_is_not_a_disruption(factory):
    factory.execute("UPDATE purchase_orders SET expected_date = '2026-11-13' WHERE id = 'PO-9001'")
    factory.execute("UPDATE purchase_orders SET promised_date = '2026-11-12' WHERE id = 'PO-9001'")
    assert detect_disruption(factory, TODAY, kind="SUPPLIER_DELAY") is None


def test_options_are_ranked_and_explained(factory):
    options = build_options(factory, detect_disruption(factory, TODAY), TODAY)
    assert [o["id"] for o in options if o["feasible"]] == ["TRANSFER:WH-PUNE", "BUY:SUP-BETA"]
    by_id = {o["id"]: o for o in options}
    assert by_id["TRANSFER:WH-PUNE"]["immediate_cost_inr"] == 9000.0
    assert "from 80 to 20" in by_id["TRANSFER:WH-PUNE"]["side_effect"]
    assert by_id["BUY:SUP-BETA"]["immediate_cost_inr"] == 69000.0
    assert by_id["TRANSFER:WH-SURAT"]["problems"] == ["Still 45 short"]
    assert "40 extra units" in by_id["BUY:SUP-ACME"]["side_effect"]
    assert by_id["WAIT"]["feasible"] is False


# The crew working together


def test_an_agent_can_ask_another_crew_member_a_question():
    question = find_followup("Done.\nFOLLOWUP: inventory - any stock?", "supplier")
    assert question == {"from": "supplier", "to": "inventory", "question": "any stock?"}
    assert find_followup("FOLLOWUP: nobody - hi", "supplier") is None
    assert find_followup("FOLLOWUP: supplier - me?", "supplier") is None
    assert find_followup("No question here.", "supplier") is None


def test_supplier_first_questions_next_and_risk_last():
    question = {"from": "supplier", "to": "inventory", "question": "?"}
    assert allowed_agents([], question) == ["supplier"]
    assert allowed_agents(["supplier"], question) == ["inventory"]
    assert allowed_agents(["supplier"], None) == ["inventory", "production", "logistics", "quality"]
    middle_done = ["supplier", "inventory", "production", "logistics", "quality"]
    assert allowed_agents(middle_done, None) == ["risk"]
    assert allowed_agents([*middle_done, "risk"], question) == []


def test_inventory_receives_the_suppliers_report_and_question(factory, tmp_path):
    calls = []
    crew = build_crew(open_checkpointer(tmp_path / "r.db"), _team(calls), _recommend())
    start_run(crew, RUN)
    assert [name for name, _ in calls] == ["supplier", "inventory"]
    request = calls[1][1]
    assert "Report from supplier" in request
    assert "Beta is in time" in request
    assert "Question from supplier: any stock elsewhere?" in request


# The approval pause


def test_the_run_pauses_and_changes_nothing_before_approval(factory, crew):
    before = (_stock(factory), _counts(factory))
    start_run(crew, RUN)
    card = pending_approval(crew, RUN)
    assert card["recommendation"]["option_id"] == "TRANSFER:WH-PUNE"
    assert (_stock(factory), _counts(factory)) == before
    assert _status(factory) == "OPEN"


def test_an_approved_transfer_really_moves_stock_and_is_checked(factory, crew):
    start_run(crew, RUN)
    result = submit_decision(crew, RUN, _approve())
    assert result["status"] == "MITIGATED"
    assert result["execution"]["approver"] == "Priya Rao"
    assert result["verification"] == {"record_found": True, "shortage_now": 0, "confirmed": True}
    assert _stock(factory) == {"WH-NASHIK": 100, "WH-PUNE": 20, "WH-SURAT": 15}


def test_a_person_can_choose_a_different_feasible_option(factory, crew):
    start_run(crew, RUN)
    result = submit_decision(crew, RUN, _approve("BUY:SUP-BETA"))
    assert result["status"] == "MITIGATED"
    assert _stock(factory)["WH-PUNE"] == 80
    order = factory.execute(
        "SELECT * FROM purchase_orders WHERE id = ?", (result["execution"]["ref"],)
    ).fetchone()
    assert (order["supplier_id"], order["qty"]) == ("SUP-BETA", 60)
    assert order["approved_by"] == "Priya Rao"


def test_rejecting_changes_nothing(factory, crew):
    before = (_stock(factory), _counts(factory))
    start_run(crew, RUN)
    result = submit_decision(crew, RUN, {"decision": "reject", "approver": "Priya Rao"})
    assert result["status"] == "REJECTED"
    assert (_stock(factory), _counts(factory)) == before
    assert _status(factory) == "REJECTED"


@pytest.mark.parametrize(
    "decision",
    [
        {"decision": "approve", "option_id": "TRANSFER:WH-PUNE"},
        {"decision": "approve", "approver": "  ", "option_id": "TRANSFER:WH-PUNE"},
        {"decision": "approve", "approver": "A", "option_id": "BUY:SUP-MADE-UP"},
        {"decision": "approve", "approver": "A", "option_id": "TRANSFER:WH-SURAT"},
        {"decision": "approve", "approver": "A", "option_id": "WAIT"},
        {"decision": "maybe", "approver": "A", "option_id": "TRANSFER:WH-PUNE"},
        {"decision": "reject"},
        "yes",
    ],
)
def test_a_bad_decision_changes_nothing(factory, crew, decision):
    before = (_stock(factory), _counts(factory))
    start_run(crew, RUN)
    result = submit_decision(crew, RUN, decision)
    assert result["status"] == "INVALID_DECISION"
    assert result["execution"]["done"] is False
    assert (_stock(factory), _counts(factory)) == before


def test_an_approval_can_only_be_used_once(factory, crew):
    start_run(crew, RUN)
    submit_decision(crew, RUN, _approve())
    with pytest.raises(ValueError, match="isn't waiting"):
        submit_decision(crew, RUN, _approve())
    assert _stock(factory)["WH-PUNE"] == 20


def test_an_approval_survives_a_restart(factory, tmp_path):
    runs = tmp_path / "runs.db"
    start_run(build_crew(open_checkpointer(runs), _team(), _recommend()), RUN)
    # A brand new crew object stands in for the program having been closed and reopened.
    reopened = build_crew(open_checkpointer(runs), _team(), _recommend())
    assert pending_approval(reopened, RUN) is not None
    assert submit_decision(reopened, RUN, _approve())["status"] == "MITIGATED"


def test_facts_are_checked_again_after_the_wait(factory, crew):
    start_run(crew, RUN)
    factory.execute("UPDATE inventory_lots SET qty = 10 WHERE lot_code = 'ST-2202'")
    factory.commit()
    before = _counts(factory)
    result = submit_decision(crew, RUN, _approve())
    assert result["status"] == "REPLAN_NEEDED"
    assert _counts(factory) == before
    assert _stock(factory)["WH-NASHIK"] == 40
    assert _status(factory) == "REPLAN_NEEDED"


def test_if_nothing_can_fix_it_a_person_is_told_and_no_approval_is_asked(factory, tmp_path):
    factory.execute("DELETE FROM warehouse_routes")
    factory.execute("DELETE FROM supplier_offers WHERE material_id = 'M-STEEL'")
    factory.commit()
    crew = build_crew(open_checkpointer(tmp_path / "r.db"), _team(), _recommend())
    result = start_run(crew, RUN)
    assert result["status"] == "ESCALATED"
    assert pending_approval(crew, RUN) is None
    assert _status(factory) == "ESCALATED"


# When the AI misbehaves or fails


def test_a_failed_agent_is_reported_and_the_rest_continue(factory, tmp_path):
    def broken(request):
        raise RuntimeError("503 model overloaded")

    team = {**_team(), "supplier": broken}
    crew = build_crew(open_checkpointer(tmp_path / "r.db"), team, _recommend())
    start_run(crew, RUN)
    card = pending_approval(crew, RUN)
    assert card["failed_agents"] == ["supplier"]
    assert card["options"][0]["id"] == "TRANSFER:WH-PUNE"


def _options(factory):
    return build_options(factory, detect_disruption(factory, TODAY), TODAY)


def test_the_ai_can_recommend_any_feasible_option(factory):
    result = choose_recommendation({}, _options(factory), {}, _recommend("BUY:SUP-BETA"))
    assert (result["option_id"], result["source"]) == ("BUY:SUP-BETA", "ai")
    assert result["rule_based_option_id"] == "TRANSFER:WH-PUNE"


@pytest.mark.parametrize("bad", ["WAIT", "TRANSFER:WH-SURAT", "BUY:SUP-MADE-UP"])
def test_an_ai_choice_that_is_not_allowed_is_replaced_and_labelled(factory, bad):
    result = choose_recommendation({}, _options(factory), {}, _recommend(bad))
    assert (result["option_id"], result["source"]) == ("TRANSFER:WH-PUNE", "rule_fallback")
    assert bad in result["reason"]


@pytest.mark.parametrize("answer", [{}, {"option_id": "BUY:SUP-BETA"}, "text", None])
def test_a_badly_formed_ai_answer_uses_the_rule(factory, answer):
    result = choose_recommendation({}, _options(factory), {}, lambda *args: answer)
    assert result["source"] == "rule_fallback"


def test_an_ai_failure_uses_the_rule_and_says_so(factory):
    def fail(*args):
        raise TimeoutError

    result = choose_recommendation({}, _options(factory), {}, fail)
    assert result["source"] == "rule_fallback"
    assert "failed" in result["reason"]


def test_a_non_json_ai_reply_is_rejected(monkeypatch):
    import llm

    monkeypatch.setattr(llm, "complete", lambda *args, **kwargs: "I recommend Pune.")
    with pytest.raises(ValueError, match="JSON"):
        crew_graph.ai_recommendation({}, [], {})


# Checking that the problem is really solved


def test_a_transfer_is_resolved_only_once_it_has_arrived(factory, crew):
    start_run(crew, RUN)
    submit_decision(crew, RUN, _approve())
    assert monitor_disruption(factory, "D-PO-9001", TODAY)["status"] == "MITIGATED"
    assert monitor_disruption(factory, "D-PO-9001", "2026-11-11")["status"] == "RESOLVED"
    assert _status(factory) == "RESOLVED"


def test_a_purchase_is_resolved_only_once_the_goods_are_received(factory, crew):
    start_run(crew, RUN)
    ref = submit_decision(crew, RUN, _approve("BUY:SUP-BETA"))["execution"]["ref"]
    assert monitor_disruption(factory, "D-PO-9001", "2026-11-13")["status"] == "MITIGATED"
    late = monitor_disruption(factory, "D-PO-9001", "2026-11-14")
    assert late["status"] == "MITIGATED"
    assert late["overdue"] is True
    actions.receive_purchase_order(factory, po_id=ref, received_by="Priya Rao",
                                   today="2026-11-14")
    assert monitor_disruption(factory, "D-PO-9001", "2026-11-14")["status"] == "RESOLVED"


def test_receiving_goods_adds_stock_once_and_needs_a_name(factory):
    with pytest.raises(actions.ActionRejected):
        actions.receive_purchase_order(factory, po_id="PO-9002", received_by="", today=TODAY)
    before = queries.stock_by_warehouse(factory, "PKG-CARTON")[0]["qty"]
    actions.receive_purchase_order(factory, po_id="PO-9002", received_by="A", today=TODAY)
    second = actions.receive_purchase_order(factory, po_id="PO-9002", received_by="A", today=TODAY)
    assert second["replayed"] is True
    assert queries.stock_by_warehouse(factory, "PKG-CARTON")[0]["qty"] == before + 500


def test_once_fixed_the_same_problem_is_not_raised_again(factory, crew):
    start_run(crew, RUN)
    submit_decision(crew, RUN, _approve())
    second = start_run(crew, "run-2")
    assert second["disruption"]["id"] != "D-PO-9001"  # the machine breakdown is next
    factory.execute("UPDATE machines SET status = 'RUNNING' WHERE id = 'MC-2'")
    factory.commit()
    assert start_run(crew, "run-3")["status"] == "NO_DISRUPTION"


def test_the_record_shows_who_did_what(factory, crew):
    start_run(crew, RUN)
    submit_decision(crew, RUN, _approve())
    log = [
        (row["actor"], row["action"])
        for row in factory.execute("SELECT actor, action FROM action_log ORDER BY id")
    ]
    assert log == [
        ("manager-agent", "DISRUPTION_DETECTED"),
        ("manager-agent", "RECOMMENDED"),
        ("Priya Rao", "TRANSFER_STOCK"),
        ("manager-agent", "ACTION_VERIFIED"),
    ]
