"""Checks the Production, Logistics, Quality and Risk agents and the six-member crew.

Scripted agents and routing are used, so these tests use no AI quota.
"""
import pytest

from crew import graph as crew_graph
from crew.graph import (
    choose_route,
    find_verdict,
    open_checkpointer,
    pending_approval,
    start_run,
    submit_decision,
)
from crew.options import build_options, detect_disruption
from scm import planning
from scm.db import connect
from scm.seed import SCENARIO_TODAY, seed
from tools import logistics_tools, production_tools, quality_tools, risk_tools

TODAY = SCENARIO_TODAY
RUN = "run-5"


@pytest.fixture
def factory(tmp_path, monkeypatch):
    path = tmp_path / "factory.db"
    monkeypatch.setenv("SCM_DB_PATH", str(path))
    monkeypatch.delenv("SCM_TODAY", raising=False)
    conn = connect(str(path))
    seed(conn)
    yield conn
    conn.close()


def _report(text):
    return lambda request: {"report": text, "tool_calls": []}


def _team(risk="VERDICT: PROCEED", calls=None):
    def member(name, text):
        def run(request):
            if calls is not None:
                calls.append(name)
            return {"report": text, "tool_calls": []}
        return run

    return {
        "supplier": member("supplier", "Acme is late."),
        "inventory": member("inventory", "Pune can send 60."),
        "production": member("production", "MO-501 is on time if steel arrives."),
        "logistics": member("logistics", "Sahyadri is on time if steel arrives."),
        "quality": member("quality", "Beta has a lower score."),
        "risk": member("risk", risk),
    }


def _crew(tmp_path, team=None, route=None):
    return crew_graph.build_crew(
        open_checkpointer(tmp_path / "runs.db"),
        team or _team(),
        lambda *args: {"option_id": "TRANSFER:WH-PUNE", "reason": "Cheapest, in time."},
        route=route or (lambda state, allowed: allowed[0]),
    )


# Production


def test_waiting_makes_production_late_and_arriving_in_time_does_not(factory):
    def finish(day):
        return planning.production_impact(factory, "M-STEEL", "WH-NASHIK", day)[0]

    on_time, waiting = finish("2026-11-13"), finish("2026-11-17")
    assert (on_time["finish_date"], on_time["days_late"]) == ("2026-11-16", 0)
    assert (waiting["finish_date"], waiting["days_late"]) == ("2026-11-20", 2)
    assert on_time["production_days"] == 4


def test_an_order_on_a_broken_machine_is_blocked(factory):
    blocked = planning.production_impact(factory, "M-ALU", "WH-NASHIK", TODAY)[0]
    assert blocked["production_order_id"] == "MO-502"
    assert blocked["blocked"] is True
    assert blocked["finish_date"] is None


def test_alternative_machines_show_how_busy_they_are(factory):
    alternatives = production_tools.find_alternative_machines.invoke({"machine_id": "MC-2"})
    by_id = {m["machine_id"]: m for m in alternatives["alternatives"]}
    assert set(by_id) == {"MC-1", "MC-3"}
    assert by_id["MC-1"]["its_own_open_orders"] == ["MO-501"]
    assert by_id["MC-3"]["its_own_open_orders"] == []
    assert by_id["MC-3"]["days_for_its_open_order"] == 3


# Logistics


def test_customer_delivery_depends_on_when_material_arrives(factory):
    def deliver(day):
        return logistics_tools.estimate_customer_delivery.invoke(
            {"material_id": "M-STEEL", "warehouse_id": "WH-NASHIK",
             "material_available_date": day}
        )["deliveries"][0]

    assert (deliver("2026-11-13")["delivery_date"], deliver("2026-11-13")["days_late"]) == (
        "2026-11-17", 0,
    )
    assert (deliver("2026-11-17")["delivery_date"], deliver("2026-11-17")["days_late"]) == (
        "2026-11-21", 1,
    )


def test_delayed_and_damaged_shipments_are_reported(factory):
    shipments = logistics_tools.check_shipments.invoke({})["shipments"]
    delayed = next(s for s in shipments if s["id"] == "SH-7002")
    assert (delayed["status"], delayed["damaged_qty"], delayed["days_after_promise"]) == (
        "DELAYED", 3, 3,
    )
    assert "SH-6999" not in {s["id"] for s in shipments}


# Quality


def test_high_reject_rates_and_recurring_defects_are_found(factory):
    results = {r["production_order_id"]: r
               for r in quality_tools.check_quality_results.invoke({})["orders"]}
    assert (results["MO-502"]["reject_rate"], results["MO-502"]["above_limit"]) == (0.2, True)
    assert results["MO-499"]["above_limit"] is False
    recurring = quality_tools.find_recurring_defects.invoke({})["recurring"]
    assert [(d["defect"], d["inspections"]) for d in recurring] == [("Surface scratch", 2)]


# Risk


def test_supplier_risk_warnings(factory):
    acme = risk_tools.check_supplier_risk.invoke({"supplier_id": "SUP-ACME"})
    assert acme["warnings"] == ["Often late: on time 78% of the time",
                                "1 open order(s) running late"]
    delta = risk_tools.check_supplier_risk.invoke({"supplier_id": "SUP-DELTA"})
    assert "Only active source of PKG-CARTON" in delta["warnings"]
    assert "error" in risk_tools.check_supplier_risk.invoke({"supplier_id": "SUP-NOBODY"})


def test_every_option_shows_customer_dates_and_risks(factory):
    options = {o["id"]: o for o in build_options(factory, detect_disruption(factory, TODAY), TODAY)}
    assert options["TRANSFER:WH-PUNE"]["risk_flags"] == [
        "Leaves WH-PUNE with only 20 (the factory-wide reorder point is 50)"
    ]
    assert options["BUY:SUP-BETA"]["risk_flags"] == ["Lower quality score: 91%"]
    assert options["TRANSFER:WH-SURAT"]["customer_impact"] is None
    assert options["WAIT"]["customer_impact"][0]["days_late"] == 1
    assert options["WAIT"]["risk_flags"] == ["Sahyadri Motors gets order SO-1042 1 day(s) late"]


def test_the_risk_tool_sees_the_same_options_as_the_crew(factory):
    reviewed = risk_tools.review_recovery_options.invoke({})
    assert reviewed["disruption"]["id"] == "D-PO-9001"
    assert reviewed["options"][0]["id"] == "TRANSFER:WH-PUNE"


@pytest.mark.parametrize(
    ("report", "verdict"),
    [("ok\nVERDICT: PROCEED", "PROCEED"), ("VERDICT: CAUTION", "CAUTION"),
     ("VERDICT: HALT", "HALT"), ("I think it's fine", "MISSING")],
)
def test_the_risk_verdict_is_read_from_the_report(report, verdict):
    assert find_verdict(report) == verdict


# Every agent's tools only read


@pytest.mark.parametrize(
    "tools",
    [production_tools.PRODUCTION_TOOLS, logistics_tools.LOGISTICS_TOOLS,
     quality_tools.QUALITY_TOOLS, risk_tools.RISK_TOOLS],
)
def test_no_new_agent_has_a_tool_that_changes_data(tools):
    words = ("create", "transfer_stock", "update", "delete", "approve", "execute", "receive")
    assert not [t.name for t in tools if any(w in t.name for w in words)]


@pytest.mark.parametrize(
    ("tool", "args"),
    [
        (production_tools.estimate_production_impact,
         {"material_id": "NOPE", "warehouse_id": "WH-NASHIK", "material_available_date": TODAY}),
        (production_tools.estimate_production_impact,
         {"material_id": "M-STEEL", "warehouse_id": "WH-NASHIK", "material_available_date": "x"}),
        (production_tools.find_alternative_machines, {"machine_id": "MC-99"}),
        (logistics_tools.estimate_customer_delivery,
         {"material_id": "M-STEEL", "warehouse_id": "WH-NASHIK", "material_available_date": "x"}),
        (logistics_tools.find_customer_orders_at_risk, {"material_id": "NOPE"}),
        (quality_tools.compare_supplier_quality, {"material_id": "NOPE"}),
    ],
)
def test_bad_tool_input_returns_a_clear_error(factory, tool, args):
    assert "error" in tool.invoke(args)


# The six-member crew


def test_all_six_work_once_supplier_first_and_risk_last(factory, tmp_path):
    calls = []
    start_run(_crew(tmp_path, _team(calls=calls)), RUN)
    assert calls[0] == "supplier"
    assert calls[-1] == "risk"
    assert sorted(calls) == sorted(crew_graph.CREW_ORDER)


def test_the_manager_ai_chooses_the_middle_order(factory, tmp_path):
    calls = []
    start_run(_crew(tmp_path, _team(calls=calls), route=lambda state, allowed: allowed[-1]), RUN)
    assert calls == ["supplier", "quality", "logistics", "production", "inventory", "risk"]


@pytest.mark.parametrize("answer", ["the warehouse team", "risk", "", None])
def test_a_routing_answer_that_is_not_allowed_falls_back(answer):
    allowed = ["inventory", "production"]
    assert choose_route({}, allowed, lambda state, options: answer) == ("inventory",
                                                                        "rule_fallback")


def test_a_routing_failure_falls_back():
    def fail(state, allowed):
        raise TimeoutError

    assert choose_route({}, ["inventory", "quality"], fail) == ("inventory", "rule_fallback")


def test_a_routing_answer_with_extra_words_is_accepted():
    assert choose_route({}, ["inventory", "quality"], lambda s, a: "Quality.") == ("quality", "ai")


def test_with_one_choice_no_ai_is_asked():
    def never(state, allowed):
        raise AssertionError("The AI should not be asked")

    assert choose_route({}, ["risk"], never) == ("risk", "rule")


def test_the_approval_card_shows_the_risk_verdict(factory, tmp_path):
    crew = _crew(tmp_path, _team(risk="Beta's quality is lower.\nVERDICT: CAUTION"))
    start_run(crew, RUN)
    card = pending_approval(crew, RUN)
    assert card["risk_verdict"] == "CAUTION"
    assert "quality is lower" in card["risk_report"]


def test_a_risk_halt_stops_the_approval_and_changes_nothing(factory, tmp_path):
    before = factory.execute("SELECT COUNT(*) FROM stock_transfers").fetchone()[0]
    crew = _crew(tmp_path, _team(risk="Reports contradict the data.\nVERDICT: HALT"))
    result = start_run(crew, RUN)
    assert result["status"] == "ESCALATED"
    assert pending_approval(crew, RUN) is None
    assert factory.execute("SELECT COUNT(*) FROM stock_transfers").fetchone()[0] == before
    status = factory.execute("SELECT status FROM disruptions").fetchone()["status"]
    assert status == "ESCALATED"


def test_a_failed_risk_agent_still_lets_a_person_decide_with_a_warning(factory, tmp_path):
    def broken(request):
        raise RuntimeError("429 quota")

    crew = _crew(tmp_path, {**_team(), "risk": broken})
    start_run(crew, RUN)
    card = pending_approval(crew, RUN)
    assert card["risk_verdict"] == "FAILED"
    assert "risk" in card["failed_agents"]
    assert submit_decision(crew, RUN, {"decision": "approve", "approver": "A",
                                       "option_id": "TRANSFER:WH-PUNE"})["status"] == "MITIGATED"


def test_a_missing_verdict_is_shown_as_missing(factory, tmp_path):
    crew = _crew(tmp_path, _team(risk="Looks fine to me."))
    start_run(crew, RUN)
    assert pending_approval(crew, RUN)["risk_verdict"] == "MISSING"


def test_seeding_rebuilds_an_old_database_design(tmp_path):
    path = tmp_path / "old.db"
    conn = connect(str(path))
    conn.execute("CREATE TABLE customers (id TEXT PRIMARY KEY, name TEXT, city TEXT)")
    conn.commit()
    seed(conn)
    columns = [row["name"] for row in conn.execute("PRAGMA table_info(customers)")]
    assert "transit_days" in columns
    conn.close()


def test_a_purchase_into_a_full_warehouse_is_not_feasible(factory):
    # Nashik stores 485 units, so 60 more need a capacity of at least 545.
    factory.execute("UPDATE warehouses SET capacity_units = 545 WHERE id = 'WH-NASHIK'")
    options = {o["id"]: o for o in build_options(factory, detect_disruption(factory, TODAY), TODAY)}
    assert options["BUY:SUP-BETA"]["feasible"] is True
    factory.execute("UPDATE warehouses SET capacity_units = 544 WHERE id = 'WH-NASHIK'")
    options = {o["id"]: o for o in build_options(factory, detect_disruption(factory, TODAY), TODAY)}
    assert "Destination has too little space" in options["BUY:SUP-BETA"]["problems"]
    assert options["BUY:SUP-BETA"]["feasible"] is False
