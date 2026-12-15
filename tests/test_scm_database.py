"""Checks the database rules and the late-supplier story. No AI model is involved."""
import sqlite3

import pytest

from scm import actions, queries
from scm.db import connect
from scm.seed import SCENARIO_TODAY, seed

TODAY = SCENARIO_TODAY


@pytest.fixture
def conn():
    connection = connect(":memory:")
    seed(connection)
    yield connection
    connection.close()


def _po_count(conn):
    return conn.execute("SELECT COUNT(*) FROM purchase_orders").fetchone()[0]


def _log_count(conn):
    return conn.execute("SELECT COUNT(*) FROM action_log").fetchone()[0]


def _transfer(conn, **overrides):
    args = {
        "material_id": "M-STEEL",
        "from_warehouse_id": "WH-PUNE",
        "to_warehouse_id": "WH-NASHIK",
        "qty": 60,
        "approved_by": "Priya Rao",
        "idempotency_key": "test-transfer",
        "today": TODAY,
    }
    return actions.transfer_stock(conn, **{**args, **overrides})


def _order(conn, **overrides):
    args = {
        "supplier_id": "SUP-BETA",
        "material_id": "M-STEEL",
        "warehouse_id": "WH-NASHIK",
        "qty": 60,
        "approved_by": "Priya Rao",
        "idempotency_key": "test-order",
        "today": TODAY,
    }
    return actions.create_purchase_order(conn, **{**args, **overrides})


def test_the_late_supplier_is_found(conn):
    delayed = queries.delayed_purchase_orders(conn, TODAY)
    assert [po["id"] for po in delayed] == ["PO-9001"]
    assert delayed[0]["days_late"] == 5


def test_an_overdue_order_counts_as_delayed_even_with_no_new_date(conn):
    delayed = queries.delayed_purchase_orders(conn, "2026-11-15")
    by_id = {po["id"]: po for po in delayed}
    assert by_id["PO-9002"]["days_late"] == 2


def test_shortage_matches_the_story(conn):
    result = queries.material_shortage(conn, "M-STEEL", "WH-NASHIK")
    assert result == {
        "material_id": "M-STEEL",
        "warehouse_id": "WH-NASHIK",
        "needed": 100,
        "on_hand": 40,
        "shortage": 60,
    }


def test_stock_is_visible_across_warehouses(conn):
    stock = {row["warehouse_id"]: row["qty"] for row in queries.stock_by_warehouse(conn, "M-STEEL")}
    assert stock == {"WH-NASHIK": 40, "WH-PUNE": 80, "WH-SURAT": 15}


def test_delay_traces_through_to_production_and_the_customer(conn):
    production = queries.affected_production_orders(conn, "M-STEEL")
    assert [p["id"] for p in production] == ["MO-501"]
    assert production[0]["material_needed"] == 100
    customers = queries.affected_sales_orders(conn, "M-STEEL")
    assert [(s["id"], s["customer_name"]) for s in customers] == [("SO-1042", "Sahyadri Motors")]


def test_suppliers_are_listed_fastest_first(conn):
    options = queries.supplier_options(conn, "M-STEEL")
    assert [o["supplier_id"] for o in options] == ["SUP-BETA", "SUP-GAMMA", "SUP-ACME"]


def test_inactive_suppliers_are_not_offered(conn):
    conn.execute("UPDATE suppliers SET active = 0 WHERE id = 'SUP-BETA'")
    options = queries.supplier_options(conn, "M-STEEL")
    assert "SUP-BETA" not in [o["supplier_id"] for o in options]
    with pytest.raises(actions.ActionRejected):
        _order(conn)


def test_expiring_stock_is_found(conn):
    lots = queries.expiring_lots(conn, TODAY, within_days=10)
    assert [lot["lot_code"] for lot in lots] == ["GL-4101"]


def test_transfer_moves_stock_and_keeps_the_total(conn):
    result = _transfer(conn)
    assert result["replayed"] is False
    assert result["arrival_date"] == "2026-11-11"
    stock = {row["warehouse_id"]: row["qty"] for row in queries.stock_by_warehouse(conn, "M-STEEL")}
    assert stock == {"WH-NASHIK": 100, "WH-PUNE": 20, "WH-SURAT": 15}
    assert queries.material_shortage(conn, "M-STEEL", "WH-NASHIK")["shortage"] == 0
    assert _log_count(conn) == 1


def test_transfer_uses_soonest_expiring_stock_first(conn):
    conn.execute(
        "INSERT INTO inventory_lots (warehouse_id, material_id, lot_code, qty, expiry_date) "
        "VALUES ('WH-NASHIK', 'M-GLUE', 'GL-OLD', 5, '2026-11-12')"
    )
    _transfer(
        conn, material_id="M-GLUE", from_warehouse_id="WH-NASHIK", to_warehouse_id="WH-PUNE",
        qty=7,
    )
    lots = conn.execute(
        "SELECT lot_code, qty FROM inventory_lots "
        "WHERE warehouse_id = 'WH-PUNE' AND material_id = 'M-GLUE' ORDER BY lot_code"
    ).fetchall()
    assert [(lot["lot_code"], lot["qty"]) for lot in lots] == [
        ("GL-4101", 2), ("GL-4102", 60), ("GL-OLD", 5),
    ]


def test_transfer_with_too_little_stock_changes_nothing(conn):
    before = queries.stock_by_warehouse(conn, "M-STEEL")
    with pytest.raises(actions.ActionRejected, match="holds 80"):
        _transfer(conn, qty=81)
    assert queries.stock_by_warehouse(conn, "M-STEEL") == before
    assert _log_count(conn) == 0


def test_a_failure_part_way_undoes_the_whole_transfer(conn, monkeypatch):
    before = queries.stock_by_warehouse(conn, "M-STEEL")

    def fail(*args):
        raise RuntimeError("power cut")

    monkeypatch.setattr(actions, "_log", fail)
    with pytest.raises(RuntimeError):
        _transfer(conn)
    assert queries.stock_by_warehouse(conn, "M-STEEL") == before
    assert conn.execute("SELECT COUNT(*) FROM stock_transfers").fetchone()[0] == 0


@pytest.mark.parametrize("approver", ["", "   ", None])
def test_no_action_runs_without_a_human_approver(conn, approver):
    with pytest.raises(actions.ActionRejected, match="approver"):
        _transfer(conn, approved_by=approver)
    with pytest.raises(actions.ActionRejected, match="approver"):
        _order(conn, approved_by=approver)
    assert _log_count(conn) == 0


def test_retrying_an_approved_order_does_not_create_a_second_one(conn):
    before = _po_count(conn)
    first = _order(conn)
    second = _order(conn)
    assert first["replayed"] is False
    assert second["replayed"] is True
    assert second["id"] == first["id"]
    assert _po_count(conn) == before + 1
    assert _log_count(conn) == 1


def test_retrying_a_transfer_does_not_move_stock_twice(conn):
    _transfer(conn)
    assert _transfer(conn)["replayed"] is True
    stock = {row["warehouse_id"]: row["qty"] for row in queries.stock_by_warehouse(conn, "M-STEEL")}
    assert stock["WH-PUNE"] == 20


def test_order_uses_the_stored_price_and_lead_time(conn):
    order = _order(conn)
    assert order["unit_price_inr"] == 1150.0
    assert order["expected_date"] == "2026-11-13"
    assert order["approved_by"] == "Priya Rao"


def test_order_below_the_supplier_minimum_is_rejected(conn):
    with pytest.raises(actions.ActionRejected, match="at least 50"):
        _order(conn, qty=49)


def test_the_database_itself_refuses_negative_stock(conn):
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("UPDATE inventory_lots SET qty = -1 WHERE lot_code = 'ST-2201'")


def test_the_database_refuses_records_that_point_at_nothing(conn):
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(
            "INSERT INTO inventory_lots (warehouse_id, material_id, lot_code, qty) "
            "VALUES ('WH-NOWHERE', 'M-STEEL', 'X', 1)"
        )


def test_seeding_again_restores_the_starting_story(conn):
    _transfer(conn)
    seed(conn)
    assert queries.material_shortage(conn, "M-STEEL", "WH-NASHIK")["shortage"] == 60
    assert _log_count(conn) == 0
