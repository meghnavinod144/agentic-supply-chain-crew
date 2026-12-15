"""Checks accounts and sign-in: secure password storage, sessions, lockout, and that the
approver is always the signed-in person. Practice mode only, so no AI quota is used."""
import base64
import sqlite3
import time

import pytest
from fastapi.testclient import TestClient

from crew import graph as crew_graph
from scm.db import connect
from scm.seed import seed

PASSWORD = "correct horse battery"


@pytest.fixture
def client(tmp_path, monkeypatch):
    database = tmp_path / "factory.db"
    monkeypatch.setenv("SCM_DB_PATH", str(database))
    monkeypatch.setenv("SCM_ACCOUNTS_DB", str(tmp_path / "accounts.db"))
    monkeypatch.setenv("SCM_SESSION_SECRET", "test-secret")
    monkeypatch.delenv("SCM_REQUIRE_LOGIN", raising=False)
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


def _sign_up(client, name="Priya Rao", email="priya@example.com", password=PASSWORD):
    return client.post("/api/signup", json={"name": name, "email": email, "password": password})


def _sign_in(client, email="priya@example.com", password=PASSWORD):
    return client.post("/api/login", json={"email": email, "password": password})


def _wait(client, run_id):
    for _ in range(100):
        body = client.get(f"/api/runs/{run_id}").json()
        if not body["working"]:
            return body
        time.sleep(0.05)
    raise AssertionError("The run didn't finish")


def test_everything_is_closed_until_you_sign_in(client):
    assert client.get("/api/me").json()["name"] is None
    for path in ["/api/overview", "/api/audit", "/api/runs/run-x"]:
        assert client.get(path).status_code == 401
    assert client.post("/api/runs", json={"mode": "practice"}).status_code == 401
    assert client.post("/api/reset").status_code == 401


def test_creating_an_account_signs_you_in(client):
    created = _sign_up(client)
    assert created.status_code == 200
    assert created.json()["role"] == "owner"
    assert client.get("/api/me").json()["name"] == "Priya Rao"
    assert client.get("/api/overview").status_code == 200


def test_you_can_sign_out_and_back_in(client):
    _sign_up(client)
    client.post("/api/logout")
    assert client.get("/api/overview").status_code == 401
    assert _sign_in(client).status_code == 200
    assert client.get("/api/overview").status_code == 200


def test_email_is_not_case_sensitive(client):
    _sign_up(client, email="Priya@Example.com")
    client.post("/api/logout")
    assert _sign_in(client, email="  PRIYA@example.COM ").status_code == 200


def test_the_second_account_is_a_member(client):
    _sign_up(client)
    client.post("/api/logout")
    assert _sign_up(client, "Ravi Kumar", "ravi@example.com").json()["role"] == "member"


@pytest.mark.parametrize(
    ("name", "email", "password", "message"),
    [
        ("Priya Rao", "not-an-email", PASSWORD, "valid email"),
        ("P", "p@example.com", PASSWORD, "your name"),
        ("Priya Rao", "p@example.com", "short", "at least 10"),
        ("Priya Rao", "p@example.com", "aaaaaaaaaaaa", "harder to guess"),
        ("Priya Rao", "p@example.com", "p@example.com", "harder to guess"),
    ],
)
def test_bad_sign_up_details_are_refused_with_a_clear_reason(client, name, email, password,
                                                            message):
    refused = _sign_up(client, name, email, password)
    assert refused.status_code == 400
    assert message in refused.json()["detail"]


def test_the_same_email_cannot_register_twice(client):
    _sign_up(client)
    client.post("/api/logout")
    again = _sign_up(client, "Someone Else")
    assert again.status_code == 400
    assert "already exists" in again.json()["detail"]


def test_wrong_password_and_unknown_email_get_the_same_answer(client):
    _sign_up(client)
    client.post("/api/logout")
    wrong_password = _sign_in(client, password="wrong password!")
    unknown_email = _sign_in(client, email="nobody@example.com")
    assert wrong_password.status_code == unknown_email.status_code == 401
    assert wrong_password.json() == unknown_email.json()


def test_passwords_are_stored_as_salted_hashes_never_as_text(client, tmp_path):
    _sign_up(client)
    _sign_up(client, "Ravi Kumar", "ravi@example.com")
    rows = sqlite3.connect(tmp_path / "accounts.db").execute(
        "SELECT password_hash FROM users").fetchall()
    stored = [row[0] for row in rows]
    assert all(PASSWORD not in value and value.startswith("scrypt$") for value in stored)
    assert stored[0] != stored[1]  # same password, different salt, different hash


def test_too_many_failed_sign_ins_lock_you_out_even_with_the_right_password(client):
    _sign_up(client)
    client.post("/api/logout")
    for _ in range(8):
        _sign_in(client, password="wrong password!")
    assert _sign_in(client).status_code == 429


def test_an_edited_session_cookie_is_refused(client):
    from webapp.control_api import auth

    _sign_up(client)
    token = client.cookies.get(auth.COOKIE)
    body, signature = token.rsplit(".", 1)
    for forged in [
        f"{body}.{'0' * len(signature)}",
        base64.urlsafe_b64encode(b"boss@example.com|9999999999").decode() + "." + signature,
    ]:
        client.cookies.clear()
        client.cookies.set(auth.COOKIE, forged)
        assert client.get("/api/overview").status_code == 401


def test_a_session_expires():
    from webapp.control_api import auth

    token = auth.make_session("priya@example.com", now=1000)
    assert auth.read_session(token, now=1060) == "priya@example.com"
    assert auth.read_session(token, now=1000 + auth.SESSION_SECONDS + 1) is None


def test_the_approver_is_always_the_signed_in_person(client):
    _sign_up(client)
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
    _sign_up(client)
    main._live_runs[f"{main.datetime.now():%Y-%m-%d}"] = 1
    refused = client.post("/api/runs", json={"mode": "live"})
    assert refused.status_code == 429
    assert "Practice mode" in refused.json()["detail"]


def test_sign_in_can_be_switched_off_for_local_testing(client, monkeypatch):
    monkeypatch.setenv("SCM_REQUIRE_LOGIN", "0")
    assert client.get("/api/me").json()["sign_in_required"] is False
    assert client.get("/api/overview").status_code == 200
