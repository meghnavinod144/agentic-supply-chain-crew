"""Checks the control room's web server in Practice mode, so no AI quota is used."""
import time

import pytest
from fastapi.testclient import TestClient

from crew import graph as crew_graph
from scm.db import connect
from scm.seed import seed


@pytest.fixture
def client(tmp_path, monkeypatch):
    database = tmp_path / "factory.db"
    monkeypatch.setenv("SCM_DB_PATH", str(database))
    monkeypatch.setenv("SCM_REQUIRE_LOGIN", "0")  # sign-in has its own tests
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


def _wait(client, run_id):
    for _ in range(100):
        body = client.get(f"/api/runs/{run_id}").json()
        if not body["working"]:
            return body
        time.sleep(0.05)
    raise AssertionError("The run didn't finish")


def _start(client):
    return client.post("/api/runs", json={"mode": "practice"}).json()["run_id"]


def test_overview_shows_the_factory(client):
    body = client.get("/api/overview").json()
    assert [o["id"] for o in body["late_orders"]] == ["PO-9001"]
    assert body["machines_down"][0]["machine_id"] == "MC-2"
    assert {s["warehouse_id"]: s["qty"] for s in body["steel"]}["WH-PUNE"] == 80


def test_a_practice_run_pauses_for_approval_and_is_labelled(client):
    body = _wait(client, _start(client))
    assert body["mode"] == "practice"
    assert body["status"] == "AWAITING_APPROVAL"
    assert body["approval"]["recommendation"]["source"] == "practice"
    reports = [e["report"] for e in body["events"] if e["type"] == "agent_report"]
    assert len(reports) == 6
    assert all(report.startswith("[Practice mode") for report in reports)
    sources = {e["source"] for e in body["events"] if e["type"] == "route"}
    assert "ai" not in sources
    assert "practice" in sources


def test_approving_from_the_screen_changes_the_database(client):
    run_id = _start(client)
    _wait(client, run_id)
    result = client.post(f"/api/runs/{run_id}/decision", json={
        "decision": "approve", "approver": "Meghna", "option_id": "TRANSFER:WH-PUNE",
    })
    assert result.status_code == 200
    assert result.json()["status"] == "MITIGATED"
    steel = {s["warehouse_id"]: s["qty"] for s in client.get("/api/overview").json()["steel"]}
    assert steel == {"WH-NASHIK": 100, "WH-PUNE": 20, "WH-SURAT": 15}
    assert client.get("/api/audit").json()[1]["actor"] == "Meghna"


def test_a_decision_without_a_name_is_refused(client):
    run_id = _start(client)
    _wait(client, run_id)
    result = client.post(f"/api/runs/{run_id}/decision", json={
        "decision": "approve", "approver": "  ", "option_id": "TRANSFER:WH-PUNE",
    })
    assert result.status_code == 400
    assert _wait(client, run_id)["approval"] is not None


def test_an_impossible_option_changes_nothing(client):
    run_id = _start(client)
    _wait(client, run_id)
    result = client.post(f"/api/runs/{run_id}/decision", json={
        "decision": "approve", "approver": "Meghna", "option_id": "WAIT",
    })
    assert result.json()["status"] == "INVALID_DECISION"
    steel = {s["warehouse_id"]: s["qty"] for s in client.get("/api/overview").json()["steel"]}
    assert steel["WH-PUNE"] == 80


def test_deciding_twice_is_refused(client):
    run_id = _start(client)
    _wait(client, run_id)
    decision = {"decision": "reject", "approver": "Meghna"}
    assert client.post(f"/api/runs/{run_id}/decision", json=decision).status_code == 200
    assert client.post(f"/api/runs/{run_id}/decision", json=decision).status_code == 409


def test_only_one_run_at_a_time(client):
    from webapp.control_api import main

    main._running["busy"] = None
    assert client.post("/api/runs", json={"mode": "practice"}).status_code == 409
    assert client.post("/api/reset").status_code == 409
    main._running.clear()


def test_unknown_mode_and_run_are_refused(client):
    assert client.post("/api/runs", json={"mode": "turbo"}).status_code == 400
    assert client.get("/api/runs/run-nope").status_code == 404


def test_monitoring_and_reset(client):
    run_id = _start(client)
    _wait(client, run_id)
    client.post(f"/api/runs/{run_id}/decision", json={
        "decision": "approve", "approver": "Meghna", "option_id": "TRANSFER:WH-PUNE",
    })
    checked = client.post("/api/disruptions/D-PO-9001/monitor", json={"date": "2026-11-11"})
    assert checked.json()["status"] == "RESOLVED"
    assert client.post("/api/disruptions/D-NOPE/monitor", json={"date": "2026-11-11"}).status_code == 404
    assert client.post("/api/reset").json() == {"reset": True}
    assert client.get("/api/overview").json()["disruptions"] == []


def test_the_public_demo_refuses_live_ai(client, monkeypatch):
    assert client.get("/api/config").json()["public_demo"] is False
    monkeypatch.setenv("SCM_PUBLIC_DEMO", "1")
    assert client.get("/api/config").json() == {"public_demo": True, "modes": ["practice"]}
    assert client.post("/api/runs", json={"mode": "live"}).status_code == 403
    assert client.post("/api/runs", json={"mode": "practice"}).status_code == 200
