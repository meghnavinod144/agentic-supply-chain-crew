"""Checks notifications from the crew and the Manager's reports. Practice mode, no AI quota."""
import time

import pytest
from fastapi.testclient import TestClient

from crew import graph as crew_graph
from scm import reports
from scm.db import connect
from scm.seed import seed


@pytest.fixture
def client(tmp_path, monkeypatch):
    database = tmp_path / "factory.db"
    monkeypatch.setenv("SCM_DB_PATH", str(database))
    monkeypatch.setenv("SCM_REQUIRE_LOGIN", "0")
    monkeypatch.setenv("SCM_ACCOUNTS_DB", str(tmp_path / "accounts.db"))
    monkeypatch.delenv("SCM_TODAY", raising=False)
    monkeypatch.setattr(crew_graph, "DEFAULT_CHECKPOINTS", tmp_path / "runs.db")
    conn = connect(str(database))
    seed(conn)
    conn.close()
    from webapp.control_api import main

    main._running.clear()
    main._errors.clear()
    return TestClient(main.app)


def _run_and_approve(client):
    run_id = client.post("/api/runs", json={"mode": "practice"}).json()["run_id"]
    for _ in range(100):
        if not client.get(f"/api/runs/{run_id}").json()["working"]:
            break
        time.sleep(0.05)
    client.post(f"/api/runs/{run_id}/decision", json={
        "decision": "approve", "approver": "Priya Rao", "option_id": "TRANSFER:WH-PUNE"})
    return run_id


def _titles(client):
    return [item["title"] for item in client.get("/api/notifications").json()["items"]]


def test_each_agent_reports_problems_in_its_own_area(client):
    items = client.get("/api/notifications").json()["items"]
    by_agent = {}
    for item in items:
        by_agent.setdefault(item["agent"], []).append(item["title"])
    assert "Acme Steel order PO-9001 is 5 days late" in by_agent["supplier"]
    assert "Press line 2 is down" in by_agent["production"]
    assert any("SH-7002" in t for t in by_agent["logistics"])
    assert "MO-502 has 20% rejects" in by_agent["quality"]
    assert {"Fastening bolt is running low"} <= set(by_agent["inventory"])
    assert all("passed on by the Manager" in i["body"] for i in items)


def test_the_same_problem_is_not_reported_twice(client):
    first = len(client.get("/api/notifications").json()["items"])
    assert len(client.get("/api/notifications").json()["items"]) == first


def test_crew_steps_send_updates_through_the_manager(client):
    _run_and_approve(client)
    titles = _titles(client)
    assert "Supply problem: 60 M-STEEL short" in titles
    for agent in ["Supplier", "Inventory", "Production", "Logistics", "Quality", "Risk"]:
        assert f"{agent} reported to the Manager" in titles
    assert "Your decision is needed" in titles
    assert "Done: Transfer 60 from WH-PUNE" in titles


def test_resolving_a_problem_sends_an_update(client):
    _run_and_approve(client)
    client.post("/api/disruptions/D-PO-9001/monitor", json={"date": "2026-11-11"})
    assert "Resolved: D-PO-9001" in _titles(client)


def test_reading_notifications(client):
    body = client.get("/api/notifications").json()
    assert body["unread"] == len(body["items"]) > 0
    first = body["items"][0]["id"]
    assert client.post(f"/api/notifications/{first}/read").json()["unread"] == body["unread"] - 1
    assert client.get("/api/notifications/unread").json()["unread"] == body["unread"] - 1
    client.post("/api/notifications/read-all")
    assert client.get("/api/notifications/unread").json()["unread"] == 0
    assert client.post("/api/notifications/999999/read").status_code == 404


def test_the_decision_records_savings_and_delay_avoided(client):
    _run_and_approve(client)
    report = client.post("/api/reports", json={"period": "weekly"}).json()
    manager = report["data"]["manager"]
    assert manager["decisions_carried_out"] == 1
    assert manager["total_cost_inr"] == 9000.0
    assert manager["total_saving_inr"] == 60000.0  # Beta Metals ₹69,000 minus ₹9,000 transport
    assert manager["customer_days_late_avoided"] == 1
    assert "saving ₹60,000" in report["summary"]


def test_the_manager_creates_the_scheduled_report_automatically(client):
    body = client.get("/api/reports").json()
    assert body["schedule"] == "weekly"
    weekly = body["items"][0]
    assert (weekly["period"], weekly["start_date"], weekly["end_date"]) == (
        "weekly", "2026-11-09", "2026-11-15")
    assert weekly["summary_source"] == "written by code"


def test_switching_to_a_monthly_schedule(client):
    assert client.put("/api/reports/schedule", json={"schedule": "monthly"}).json() == {
        "schedule": "monthly"}
    periods = {item["period"] for item in client.get("/api/reports").json()["items"]}
    assert "monthly" in periods
    assert client.put("/api/reports/schedule", json={"schedule": "daily"}).status_code == 400


def test_reports_can_be_found_by_type_year_and_date(client):
    client.post("/api/reports", json={"period": "yearly", "date": "2026-03-01"})
    client.post("/api/reports", json={"period": "monthly", "date": "2026-10-05"})
    assert [r["period"] for r in client.get("/api/reports?period=yearly").json()["items"]] == [
        "yearly"]
    october = client.get("/api/reports?covering=2026-10-20").json()["items"]
    assert {r["period"] for r in october} == {"monthly", "yearly"}
    assert client.get("/api/reports?year=2025").json()["items"] == []


def test_a_report_has_every_agents_section(client):
    report_id = client.get("/api/reports").json()["items"][0]["id"]
    data = client.get(f"/api/reports/{report_id}").json()["data"]
    assert set(data) == {"manager", "supplier", "inventory", "production", "logistics", "quality"}
    assert data["quality"]["passed"] == 84
    assert data["production"]["machines_down"] == ["Press line 2"]


def test_a_live_ai_summary_falls_back_safely(client, monkeypatch):
    import llm

    monkeypatch.setattr(llm, "complete", lambda *args, **kwargs: "")
    report = client.post("/api/reports", json={"period": "weekly", "mode": "live"}).json()
    assert report["summary_source"] == "written by code (the AI summary wasn't available)"


def test_bad_report_requests_are_refused(client):
    assert client.post("/api/reports", json={"period": "daily"}).status_code == 400
    assert client.post("/api/reports", json={"period": "weekly", "date": "soon"}).status_code == 400
    assert client.get("/api/reports/999999").status_code == 404


@pytest.mark.parametrize(
    ("period", "day", "bounds"),
    [("weekly", "2026-11-10", ("2026-11-09", "2026-11-15")),
     ("monthly", "2026-02-10", ("2026-02-01", "2026-02-28")),
     ("yearly", "2026-11-10", ("2026-01-01", "2026-12-31"))],
)
def test_period_dates(period, day, bounds):
    assert reports.period_bounds(period, day) == bounds
