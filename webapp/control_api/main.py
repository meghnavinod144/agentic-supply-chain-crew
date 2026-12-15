"""The control room's web server. The screen calls these addresses to read the factory,
start the crew, and send a person's decision.

Run from the repo root:
    python -m uvicorn webapp.control_api.main:app --port 8010

It has no login yet, so it only accepts connections from this computer.
"""
from __future__ import annotations

import os
import sys
import threading
from contextlib import closing
from datetime import datetime
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from crew.graph import (  # noqa: E402
    build_crew,
    open_checkpointer,
    pending_approval,
    run_config,
    start_run,
    submit_decision,
)
from crew.options import monitor_disruption  # noqa: E402
from scm import planning, queries  # noqa: E402
from scm.db import connect, init_db  # noqa: E402
from scm.seed import seed  # noqa: E402
from tools.scm_access import current_date  # noqa: E402

from . import accounts, auth  # noqa: E402
from .practice import PRACTICE_TEAM, practice_recommend, practice_route  # noqa: E402

app = FastAPI(title="Agentic Supply Chain Crew")
SCREEN = Path(__file__).resolve().parents[1] / "control-room" / "dist"
OPEN_PATHS = {"/api/login", "/api/signup", "/api/me", "/api/config"}


def current_account(request: Request) -> dict | None:
    email = auth.read_session(request.cookies.get(auth.COOKIE))
    return accounts.find(email) if email else None


def signed_in_name(request: Request) -> str | None:
    account = current_account(request)
    return account["name"] if account else None


@app.middleware("http")
async def require_sign_in(request: Request, call_next):
    """Every /api address except signing in and up needs a signed-in account."""
    path = request.url.path
    if auth.sign_in_required() and path.startswith("/api/") and path not in OPEN_PATHS:
        if current_account(request) is None:
            return JSONResponse({"detail": "Please sign in."}, status_code=401)
    return await call_next(request)


class SignUp(BaseModel):
    name: str
    email: str
    password: str


class SignIn(BaseModel):
    email: str
    password: str


def _client(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def _start_session(response: Response, account: dict) -> dict:
    response.set_cookie(
        auth.COOKIE, auth.make_session(account["email"]), max_age=auth.SESSION_SECONDS,
        httponly=True, samesite="lax", secure=os.getenv("SCM_COOKIE_SECURE") == "1",
    )
    return {"name": account["name"], "email": account["email"], "role": account["role"]}


@app.post("/api/signup")
def signup(details: SignUp, request: Request, response: Response) -> dict:
    client = _client(request)
    if auth.locked_out(client):
        raise HTTPException(429, "Too many attempts. Wait 15 minutes and try again.")
    try:
        account = accounts.create_account(details.name, details.email, details.password)
    except accounts.AccountError as exc:
        auth.record_failure(client)
        raise HTTPException(400, str(exc)) from exc
    return _start_session(response, account)


@app.post("/api/login")
def login(details: SignIn, request: Request, response: Response) -> dict:
    client = _client(request)
    if auth.locked_out(client):
        raise HTTPException(429, "Too many attempts. Wait 15 minutes and try again.")
    account = accounts.sign_in(details.email, details.password)
    if account is None:
        auth.record_failure(client)
        # The same message for a wrong email and a wrong password, so it can't be used to
        # find out who has an account.
        raise HTTPException(401, "That email and password don't match an account.")
    auth.clear_failures(client)
    return _start_session(response, account)


@app.post("/api/logout")
def logout(response: Response) -> dict:
    response.delete_cookie(auth.COOKIE)
    return {"signed_out": True}


@app.get("/api/me")
def me(request: Request) -> dict:
    account = current_account(request)
    return {"sign_in_required": auth.sign_in_required(),
            "name": account["name"] if account else None,
            "email": account["email"] if account else None}


def live_runs_per_day() -> int:
    """0 means no limit. Online, a small limit protects the free AI quota."""
    try:
        return max(0, int(os.getenv("SCM_MAX_LIVE_RUNS_PER_DAY", "0")))
    except ValueError:
        return 0


_live_runs: dict[str, int] = {}  # counted since the server started, by calendar day

# Runs happening right now. A run's progress is saved to disk after every step, so the
# screen reads progress from there. This only records which runs are still working.
_running: dict[str, threading.Thread] = {}
_errors: dict[str, str] = {}
_lock = threading.Lock()


class StartRequest(BaseModel):
    mode: str = "practice"


class Decision(BaseModel):
    decision: str
    approver: str = ""
    option_id: str | None = None


class MonitorRequest(BaseModel):
    date: str


def public_demo() -> bool:
    """On a public website, only Practice mode runs: no AI quota or key can be used up."""
    return os.getenv("SCM_PUBLIC_DEMO") == "1"


@app.get("/api/config")
def config() -> dict:
    return {"public_demo": public_demo(), "modes": ["practice"] if public_demo()
            else ["practice", "live"]}


def _crew(mode: str = "live"):
    if mode == "practice":
        return build_crew(open_checkpointer(), PRACTICE_TEAM, practice_recommend,
                          route=practice_route, route_label="practice")
    return build_crew(open_checkpointer())


def _db():
    conn = connect()
    init_db(conn)
    return conn


@app.get("/api/overview")
def overview() -> dict:
    """Everything the dashboard shows about the factory right now."""
    today = current_date()
    with closing(_db()) as conn:
        schedule = planning.production_schedule(conn)
        disruptions = [dict(row) for row in conn.execute(
            "SELECT * FROM disruptions ORDER BY detected_on DESC, id"
        )]
        return {
            "today": today,
            "late_orders": queries.delayed_purchase_orders(conn, today),
            "disruptions": disruptions,
            "machines_down": [o for o in schedule if o["machine_status"] == "DOWN"],
            "shipments": planning.shipment_status(conn, today),
            "quality": planning.quality_results(conn),
            "low_stock": queries.low_stock_materials(conn, today),
            "expiring": queries.expiring_lots(conn, today, 14),
            "warehouses": queries.warehouse_usage(conn),
            "steel": queries.stock_by_warehouse(conn, "M-STEEL", today),
        }


@app.get("/api/audit")
def audit() -> list[dict]:
    with closing(_db()) as conn:
        return [dict(row) for row in conn.execute(
            "SELECT * FROM action_log ORDER BY id DESC LIMIT 50"
        )]


def _work(run_id: str, mode: str) -> None:
    try:
        start_run(_crew(mode), run_id, mode=mode)
    except Exception as exc:  # noqa: BLE001 - shown on screen instead of being lost
        _errors[run_id] = f"{type(exc).__name__}: {exc}"[:300]
    finally:
        with _lock:
            _running.pop(run_id, None)


@app.post("/api/runs")
def start(request: StartRequest) -> dict:
    """Start the crew in the background. The screen then asks for progress."""
    if request.mode not in ("practice", "live"):
        raise HTTPException(400, "Mode must be practice or live.")
    if request.mode == "live" and public_demo():
        raise HTTPException(403, "This public demo runs in Practice mode only.")
    today = f"{datetime.now():%Y-%m-%d}"
    with _lock:
        if _running:
            raise HTTPException(409, "The crew is already working on a run.")
        limit = live_runs_per_day()
        if request.mode == "live" and limit and _live_runs.get(today, 0) >= limit:
            raise HTTPException(
                429, f"Today's {limit} Live AI runs are used up. Try Practice mode."
            )
        if request.mode == "live":
            _live_runs[today] = _live_runs.get(today, 0) + 1
        run_id = f"run-{datetime.now():%Y%m%d-%H%M%S}-{request.mode}"
        worker = threading.Thread(target=_work, args=(run_id, request.mode), daemon=True)
        _running[run_id] = worker
    worker.start()
    return {"run_id": run_id, "mode": request.mode}


@app.get("/api/runs/{run_id}")
def progress(run_id: str) -> dict:
    """Where a run is: its events so far, and the approval card if it's waiting."""
    graph = _crew()
    values = graph.get_state(run_config(run_id)).values
    working = run_id in _running
    if not values and not working and run_id not in _errors:
        raise HTTPException(404, "Unknown run.")
    return {
        "run_id": run_id,
        "mode": values.get("mode"),
        "working": working,
        "error": _errors.get(run_id),
        "status": values.get("status", "STARTING"),
        "visited": values.get("visited", []),
        "events": values.get("events", []),
        "approval": None if working else pending_approval(graph, run_id),
        "execution": values.get("execution"),
        "verification": values.get("verification"),
    }


@app.post("/api/runs/{run_id}/decision")
def decide(run_id: str, decision: Decision, request: Request) -> dict:
    """Send a person's decision. Bad decisions are refused here and inside the crew.

    Online, the approver is always the signed-in person, whatever name the request sends.
    """
    details = decision.model_dump()
    if auth.sign_in_required():
        details["approver"] = signed_in_name(request)
    if not str(details["approver"] or "").strip():
        raise HTTPException(400, "Enter your name to approve or reject.")
    graph = _crew()
    try:
        result = submit_decision(graph, run_id, details)
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    return {"status": result["status"], "execution": result.get("execution"),
            "verification": result.get("verification")}


@app.post("/api/disruptions/{disruption_id}/monitor")
def monitor(disruption_id: str, request: MonitorRequest) -> dict:
    with closing(_db()) as conn:
        try:
            return monitor_disruption(conn, disruption_id, request.date)
        except ValueError as exc:
            raise HTTPException(404, str(exc)) from exc


@app.post("/api/reset")
def reset() -> dict:
    """Put the sample factory back to its starting story."""
    if os.getenv("SCM_ALLOW_RESET", "1") != "1":
        raise HTTPException(403, "Resetting is switched off.")
    with _lock:
        if _running:
            raise HTTPException(409, "Wait for the crew to finish first.")
    with closing(_db()) as conn:
        seed(conn)
    return {"reset": True}


# The built screen is served from the same address as the server, so one link opens it.
if SCREEN.is_dir():
    app.mount("/", StaticFiles(directory=SCREEN, html=True), name="screen")
