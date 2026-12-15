"""Checks the Supplier agent without using any AI quota.

A scripted fake model stands in for the AI. This tests the tools and the agent loop, but it
can't tell us whether a real model makes good decisions.
"""
import sqlite3

import pytest
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage

from agents.runner import AgentDidNotFinish
from agents.supplier import run_supplier_agent
from scm import queries
from scm.db import connect
from scm.seed import SCENARIO_TODAY, seed
from tools import supplier_tools


class ScriptedModel(GenericFakeChatModel):
    def bind_tools(self, tools, **kwargs):
        return self


def _tool_call(name, args, call_id):
    return AIMessage(content="", tool_calls=[{"name": name, "args": args, "id": call_id}])


@pytest.fixture
def factory(tmp_path, monkeypatch):
    path = tmp_path / "factory.db"
    monkeypatch.setenv("SCM_DB_PATH", str(path))
    monkeypatch.delenv("SCM_TODAY", raising=False)
    conn = connect(str(path))
    seed(conn)
    conn.close()
    return path


@pytest.fixture
def conn():
    connection = connect(":memory:")
    seed(connection)
    yield connection
    connection.close()


def test_comparison_puts_the_supplier_who_arrives_in_time_first(conn):
    options = queries.compare_suppliers(conn, "M-STEEL", 60, "2026-11-13", SCENARIO_TODAY)
    assert [o["supplier_id"] for o in options] == ["SUP-BETA", "SUP-GAMMA", "SUP-ACME"]
    beta, gamma, acme = options
    assert (beta["total_cost_inr"], beta["arrival_date"], beta["arrives_in_time"]) == (
        69000.0, "2026-11-13", True,
    )
    assert (gamma["total_cost_inr"], gamma["days_after_need_by"]) == (63000.0, 4)
    assert (acme["order_qty"], acme["extra_units_due_to_minimum"]) == (100, 40)
    assert acme["total_cost_inr"] == 90000.0


def test_when_every_supplier_is_on_time_the_cheapest_is_first(conn):
    options = queries.compare_suppliers(conn, "M-STEEL", 100, "2026-12-31", SCENARIO_TODAY)
    assert options[0]["supplier_id"] == "SUP-ACME"


def test_comparison_rejects_bad_input(conn):
    with pytest.raises(ValueError):
        queries.compare_suppliers(conn, "M-STEEL", 0, "2026-11-13", SCENARIO_TODAY)
    with pytest.raises(ValueError):
        queries.compare_suppliers(conn, "M-STEEL", 10, "next week", SCENARIO_TODAY)


def test_the_tools_find_the_late_supplier_and_its_impact(factory):
    delayed = supplier_tools.find_delayed_purchase_orders.invoke({})
    assert delayed["delayed"][0]["id"] == "PO-9001"
    shortage = supplier_tools.check_material_shortage.invoke(
        {"material_id": "M-STEEL", "warehouse_id": "WH-NASHIK"}
    )
    assert shortage["shortage"] == 60
    affected = supplier_tools.find_affected_orders.invoke({"material_id": "M-STEEL"})
    assert affected["production_orders"][0]["start_date"] == "2026-11-13"
    assert affected["customer_orders"][0]["id"] == "SO-1042"


@pytest.mark.parametrize(
    ("tool", "args"),
    [
        (supplier_tools.check_material_shortage,
         {"material_id": "NOPE", "warehouse_id": "WH-NASHIK"}),
        (supplier_tools.find_affected_orders, {"material_id": "NOPE"}),
        (supplier_tools.compare_supplier_options,
         {"material_id": "NOPE", "qty": 1, "need_by": "2026-11-13"}),
        (supplier_tools.compare_supplier_options,
         {"material_id": "M-STEEL", "qty": 1, "need_by": "soon"}),
    ],
)
def test_bad_tool_input_returns_a_clear_error(factory, tool, args):
    assert "error" in tool.invoke(args)


def test_the_agent_has_no_tool_that_can_place_an_order():
    names = {tool.name for tool in supplier_tools.SUPPLIER_TOOLS}
    assert names == {
        "find_delayed_purchase_orders",
        "check_material_shortage",
        "find_affected_orders",
        "compare_supplier_options",
    }


def test_the_tools_connection_cannot_change_data(factory):
    conn = supplier_tools.read_only_connection()
    with pytest.raises(sqlite3.OperationalError, match="readonly"):
        conn.execute("UPDATE inventory_lots SET qty = 0")
    conn.close()


def test_the_agent_uses_tools_then_reports(factory):
    model = ScriptedModel(messages=iter([
        _tool_call("find_delayed_purchase_orders", {}, "1"),
        _tool_call("compare_supplier_options",
                   {"material_id": "M-STEEL", "qty": 60, "need_by": "2026-11-13"}, "2"),
        AIMessage(content=[{"type": "text", "text": "Recommendation: buy from Beta Metals."}]),
    ]))
    result = run_supplier_agent("Check suppliers", model=model)
    assert [call["tool"] for call in result["tool_calls"]] == [
        "find_delayed_purchase_orders",
        "compare_supplier_options",
    ]
    assert result["report"] == "Recommendation: buy from Beta Metals."


def test_a_model_stuck_in_a_loop_is_stopped(factory):
    def endless():
        number = 0
        while True:
            number += 1
            yield _tool_call("find_delayed_purchase_orders", {}, str(number))

    with pytest.raises(AgentDidNotFinish, match="without a report"):
        run_supplier_agent("Check suppliers", model=ScriptedModel(messages=endless()))


def test_an_empty_reply_is_not_accepted_as_a_report(factory):
    model = ScriptedModel(messages=iter([AIMessage(content="")]))
    with pytest.raises(AgentDidNotFinish, match="empty"):
        run_supplier_agent("Check suppliers", model=model)
