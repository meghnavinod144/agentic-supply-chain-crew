"""Checks the online sign-in: an access code, a signed session, lockout, and that the
approver is always the signed-in person. Practice mode only, so no AI quota is used."""
import time

import pytest
from fastapi.testclient import TestClient

from crew import graph as crew_graph
from scm.db import connect
from scm.seed import seed

CODE = "test-code-123"


@pytest.fixture
def client(tmp_path, monkeypatch):
    database = tmp_path / "factory.db"
    monkeypatch.setenv("SCM_DB_PATH", str(database))
    monkeypatch.setenv("SCM_ACCESS_CODE", CODE)
    monkeypatch.setenv("SCM_SESSION_SECRET", "test-secret")
    monkeypatch.delenv("SCM_TODAY", raising=False)
    monkeypatch.setattr(crew_graph, "DEFAULT_CHECKPOINTS", tmp_path / "runs.db")
    conn = connect(str(database))
    seed(conn)
    conn.close()
    from webapp.control_api import auth, main

    main._running.clear()
    main._errors.clear()
    main._live_runs.clear()
    auth._failures.clear()
    return TestClient(main.app)


def _sign_in(client, name="Priya Rao", code=CODE):
    return client.post("/api/login", json={"name": name, "code": code})


def _wait(client, run_id):
    for _ in range(100):
        body = client.get(f"/api/runs/{run_id}").json()
        if not body["working"]:
            return body
        time.sleep(0.05)
    raise AssertionError("The run didn't finish")


def test_everything_is_closed_until_you_sign_in(client):
    assert client.get("/api/me").json() == {"sign_in_required": True, "name": None}
    for path in ["/api/overview", "/api/audit", "/api/runs/run-x"]:
        assert client.get(path).status_code == 401
    assert client.post("/api/runs", json={"mode": "practice"}).status_code == 401
    assert client.post("/api/reset").status_code == 401


def test_the_right_code_signs_you_in(client):
    assert _sign_in(client).status_code == 200
    assert client.get("/api/me").json()["name"] == "Priya Rao"
    assert client.get("/api/overview").status_code == 200


def test_a_wrong_code_is_refused(client):
    assert _sign_in(client, code="guess").status_code == 401
    assert client.get("/api/overview").status_code == 401


def test_a_bad_name_is_refused(client):
    assert _sign_in(client, name="x").status_code == 400
    assert _sign_in(client, name="a" * 61).status_code == 400


def test_too_many_wrong_codes_locks_you_out_even_with_the_right_one(client):
    for _ in range(5):
        _sign_in(client, code="guess")
    assert _sign_in(client).status_code == 429


def test_an_edited_session_cookie_is_refused(client):
    from webapp.control_api import auth

    _sign_in(client)
    token = client.cookies.get(auth.COOKIE)
    body, signature = token.rsplit(".", 1)
    client.cookies.clear()  # send only the edited cookie, not the real one as well
    client.cookies.set(auth.COOKIE, f"{body}.{'0' * len(signature)}")
    assert client.get("/api/overview").status_code == 401
    import base64

    other_name = base64.urlsafe_b64encode(b"Boss|9999999999").decode()
    client.cookies.clear()
    client.cookies.set(auth.COOKIE, f"{other_name}.{signature}")
    assert client.get("/api/overview").status_code == 401


def test_a_session_expires():
    from webapp.control_api import auth

    token = auth.make_session("Priya Rao", now=1000)
    assert auth.read_session(token, now=1000 + 60) == "Priya Rao"
    assert auth.read_session(token, now=1000 + auth.SESSION_SECONDS + 1) is None


def test_signing_out_closes_access(client):
    _sign_in(client)
    client.post("/api/logout")
    assert client.get("/api/overview").status_code == 401


def test_the_approver_is_always_the_signed_in_person(client):
    _sign_in(client, name="Priya Rao")
    run_id = client.post("/api/runs", json={"mode": "practice"}).json()["run_id"]
    _wait(client, run_id)
    result = client.post(f"/api/runs/{run_id}/decision", json={
        "decision": "approve", "approver": "Someone Else", "option_id": "TRANSFER:WH-PUNE",
    })
    assert result.json()["execution"]["approver"] == "Priya Rao"
    actors = [entry["actor"] for entry in client.get("/api/audit").json()]
    assert "Priya Rao" in actors
    assert "Someone Else" not in actors


def test_live_ai_runs_are_capped_per_day(client, monkeypatch):
    from webapp.control_api import main

    monkeypatch.setenv("SCM_MAX_LIVE_RUNS_PER_DAY", "1")
    _sign_in(client)
    main._live_runs[f"{main.datetime.now():%Y-%m-%d}"] = 1
    refused = client.post("/api/runs", json={"mode": "live"})
    assert refused.status_code == 429
    assert "Practice mode" in refused.json()["detail"]


def test_with_no_access_code_there_is_no_sign_in(client, monkeypatch):
    monkeypatch.delenv("SCM_ACCESS_CODE")
    assert client.get("/api/me").json() == {"sign_in_required": False, "name": None}
    assert client.get("/api/overview").status_code == 200
