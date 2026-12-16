"""Checks the Inventory agent and its calculations without using any AI quota."""
import pytest
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage

from agents.inventory import run_inventory_agent
from agents.runner import AgentDidNotFinish
from scm import actions, queries
from scm.db import connect
from scm.seed import SCENARIO_TODAY, seed
from tools import inventory_tools

TODAY = SCENARIO_TODAY
NEED_BY = "2026-11-13"


class ScriptedModel(GenericFakeChatModel):
    def bind_tools(self, tools, **kwargs):
        return self


@pytest.fixture
def conn():
    connection = connect(":memory:")
    seed(connection)
    yield connection
    connection.close()


@pytest.fixture
def factory(tmp_path, monkeypatch):
    path = tmp_path / "factory.db"
    monkeypatch.setenv("SCM_DB_PATH", str(path))
    monkeypatch.delenv("SCM_TODAY", raising=False)
    connection = connect(str(path))
    seed(connection)
    connection.close()


def _options(conn, qty=60, need_by=NEED_BY):
    return queries.compare_transfers(conn, "M-STEEL", qty, "WH-NASHIK", need_by, TODAY)


def test_pune_is_the_best_transfer_and_surat_only_partly_covers(conn):
    pune, surat = _options(conn)
    assert pune["from_warehouse_id"] == "WH-PUNE"
    assert (pune["transfer_qty"], pune["transport_cost_inr"]) == (60, 9000.0)
    assert (pune["arrival_date"], pune["arrives_in_time"]) == ("2026-11-11", True)
    assert pune["covers_full_need"] is True
    assert surat["from_warehouse_id"] == "WH-SURAT"
    assert (surat["transfer_qty"], surat["still_short_by"]) == (15, 45)
    assert surat["covers_full_need"] is False


def test_a_warehouse_keeps_what_its_own_production_needs(conn):
    conn.execute(
        "INSERT INTO production_orders (id, product_id, machine_id, warehouse_id, qty, "
        "start_date, due_date, status) VALUES "
        "('MO-900', 'P-FRAME', 'MC-3', 'WH-PUNE', 50, '2026-11-11', '2026-11-16', 'PLANNED')"
    )
    pune = next(o for o in _options(conn) if o["from_warehouse_id"] == "WH-PUNE")
    assert pune["needed_by_its_own_production"] == 50
    assert pune["spare_qty"] == 30
    assert pune["transfer_qty"] == 30
    assert pune["still_short_by"] == 30


def test_a_warehouse_with_nothing_spare_is_not_offered(conn):
    conn.execute("UPDATE inventory_lots SET qty = 0 WHERE lot_code = 'ST-2203'")
    assert [o["from_warehouse_id"] for o in _options(conn)] == ["WH-PUNE"]


def test_a_transfer_that_would_arrive_late_is_marked(conn):
    pune = next(o for o in _options(conn, need_by=TODAY) if o["from_warehouse_id"] == "WH-PUNE")
    assert pune["arrives_in_time"] is False


def test_a_full_destination_is_flagged(conn):
    conn.execute("UPDATE warehouses SET capacity_units = 500 WHERE id = 'WH-NASHIK'")
    pune = next(o for o in _options(conn) if o["from_warehouse_id"] == "WH-PUNE")
    assert pune["fits_in_destination"] is False


def test_bad_comparison_input_is_rejected(conn):
    with pytest.raises(ValueError):
        _options(conn, qty=0)
    with pytest.raises(ValueError, match="Unknown warehouse"):
        queries.compare_transfers(conn, "M-STEEL", 1, "WH-MOON", NEED_BY, TODAY)


def test_expired_stock_is_not_counted_as_usable(conn):
    after_expiry = "2026-11-20"
    stock = {
        row["warehouse_id"]: row["qty"]
        for row in queries.stock_by_warehouse(conn, "M-GLUE", after_expiry)
    }
    assert stock["WH-NASHIK"] == 0
    assert stock["WH-PUNE"] == 60
    shortage = queries.material_shortage(conn, "M-GLUE", "WH-NASHIK", after_expiry)
    assert shortage["on_hand"] == 0


def test_expired_stock_cannot_be_transferred(conn):
    with pytest.raises(actions.ActionRejected, match="holds 0"):
        actions.transfer_stock(
            conn, material_id="M-GLUE", from_warehouse_id="WH-NASHIK",
            to_warehouse_id="WH-PUNE", qty=5, approved_by="Priya Rao",
            idempotency_key="expired", today="2026-11-20",
        )


def test_a_transfer_needs_a_known_route_and_uses_its_time(conn):
    result = actions.transfer_stock(
        conn, material_id="M-STEEL", from_warehouse_id="WH-SURAT",
        to_warehouse_id="WH-NASHIK", qty=5, approved_by="Priya Rao",
        idempotency_key="route", today=TODAY,
    )
    assert result["arrival_date"] == "2026-11-12"
    conn.execute(
        "DELETE FROM warehouse_routes "
        "WHERE from_warehouse_id = 'WH-PUNE' AND to_warehouse_id = 'WH-NASHIK'"
    )
    with pytest.raises(actions.ActionRejected, match="No route"):
        actions.transfer_stock(
            conn, material_id="M-STEEL", from_warehouse_id="WH-PUNE",
            to_warehouse_id="WH-NASHIK", qty=5, approved_by="Priya Rao",
            idempotency_key="no-route", today=TODAY,
        )


def test_stock_reviews_find_the_seeded_problems(factory):
    low = inventory_tools.find_low_stock.invoke({})["low_stock"]
    assert [item["material_id"] for item in low] == ["M-BOLT"]
    lots = inventory_tools.find_expiring_stock.invoke({"within_days": 14})["lots"]
    assert [lot["lot_code"] for lot in lots] == ["GL-4101"]
    waste = inventory_tools.summarize_waste.invoke({})["waste"]
    assert (waste[0]["material_id"], waste[0]["total_qty"]) == ("PKG-CARTON", 12)
    capacity = inventory_tools.check_warehouse_capacity.invoke({})["warehouses"]
    nashik = next(w for w in capacity if w["warehouse_id"] == "WH-NASHIK")
    assert (nashik["units_stored"], nashik["free_units"]) == (485, 515)


@pytest.mark.parametrize(
    ("tool", "args"),
    [
        (inventory_tools.check_stock_across_warehouses, {"material_id": "NOPE"}),
        (inventory_tools.compare_transfer_options,
         {"material_id": "NOPE", "qty": 1, "to_warehouse_id": "WH-NASHIK", "need_by": NEED_BY}),
        (inventory_tools.compare_transfer_options,
         {"material_id": "M-STEEL", "qty": 1, "to_warehouse_id": "WH-MOON", "need_by": NEED_BY}),
        (inventory_tools.compare_transfer_options,
         {"material_id": "M-STEEL", "qty": 1, "to_warehouse_id": "WH-NASHIK", "need_by": "soon"}),
    ],
)
def test_bad_tool_input_returns_a_clear_error(factory, tool, args):
    assert "error" in tool.invoke(args)


def test_an_everyday_material_name_leads_the_agent_to_the_right_id(factory):
    answer = inventory_tools.check_stock_across_warehouses.invoke({"material_id": "steel"})
    assert answer["materials"]["M-STEEL"] == "Steel sheet"


def test_the_agent_has_no_tool_that_can_move_stock():
    names = {tool.name for tool in inventory_tools.INVENTORY_TOOLS}
    assert names == {
        "check_stock_across_warehouses",
        "compare_transfer_options",
        "find_low_stock",
        "find_expiring_stock",
        "check_warehouse_capacity",
        "summarize_waste",
    }


def test_the_agent_uses_tools_then_reports(factory):
    call = {
        "name": "compare_transfer_options",
        "args": {"material_id": "M-STEEL", "qty": 60, "to_warehouse_id": "WH-NASHIK",
                 "need_by": NEED_BY},
        "id": "1",
    }
    model = ScriptedModel(messages=iter([
        AIMessage(content="", tool_calls=[call]),
        AIMessage(content="Recommendation: transfer 60 units from Pune."),
    ]))
    result = run_inventory_agent("Cover the shortage", model=model)
    assert [c["tool"] for c in result["tool_calls"]] == ["compare_transfer_options"]
    assert "Pune" in result["report"]


def test_an_empty_reply_is_not_accepted_as_a_report(factory):
    model = ScriptedModel(messages=iter([AIMessage(content="")]))
    with pytest.raises(AgentDidNotFinish):
        run_inventory_agent("Cover the shortage", model=model)
