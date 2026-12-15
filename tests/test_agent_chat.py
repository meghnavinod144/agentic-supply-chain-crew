"""Checks chatting with crew members. Practice mode and a scripted model, so no AI quota."""
import pytest
from fastapi.testclient import TestClient
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage

from agents import chat as chat_module
from crew import graph as crew_graph
from scm.db import connect
from scm.seed import seed


class ScriptedModel(GenericFakeChatModel):
    def bind_tools(self, tools, **kwargs):
        return self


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

    main._live_chats.clear()
    return TestClient(main.app)


def _ask(client, member, message="Hello", **extra):
    return client.post(f"/api/agents/{member}/chat", json={"message": message, **extra})


def test_every_crew_member_is_listed_with_example_questions(client):
    cards = client.get("/api/agents").json()
    assert [c["id"] for c in cards] == [
        "manager", "supplier", "inventory", "production", "logistics", "quality", "risk"]
    assert all(card["examples"] for card in cards)


@pytest.mark.parametrize(
    ("member", "expected"),
    [
        ("quality", "84 of 90 inspected products passed (6 rejected)"),
        ("risk", "6 recovery options: 2 workable, 4 not workable"),
        ("supplier", "1 supplier order(s) are late"),
        ("inventory", "Pune: 80"),
        ("production", "Machines down"),
        ("logistics", "SH-7002"),
        ("manager", "overall picture"),
    ],
)
def test_practice_answers_come_from_the_real_data(client, member, expected):
    reply = _ask(client, member, "How are things?").json()
    assert reply["mode"] == "practice"
    assert expected in reply["reply"]
    assert "Practice mode" in reply["reply"]


def test_an_unknown_crew_member_is_refused(client):
    assert _ask(client, "boss").status_code == 404


def test_an_empty_message_is_refused(client):
    assert _ask(client, "quality", "   ").status_code == 400


def test_a_data_file_can_be_attached(client):
    reply = _ask(client, "inventory", "Check this",
                 attachment={"name": "stock.csv", "text": "sku,qty\nA,1\nB,2\n"}).json()
    assert "stock.csv" in reply["reply"]
    assert "3 non-empty lines" in reply["reply"]


@pytest.mark.parametrize(
    ("name", "text"),
    [("photo.exe", "x"), ("big.csv", "x" * 200_001)],
)
def test_wrong_or_oversized_files_are_refused(client, name, text):
    assert _ask(client, "inventory", attachment={"name": name, "text": text}).status_code == 400


def test_live_chat_uses_the_crew_members_tools_and_history(client, monkeypatch):
    calls = []

    def scripted(member, model=None):
        calls.append(member)
        script = iter([
            AIMessage(content="", tool_calls=[{"name": "check_quality_results", "args": {},
                                               "id": "1"}]),
            AIMessage(content="84 of 90 passed."),
        ])
        from langgraph.prebuilt import create_react_agent

        from tools.quality_tools import QUALITY_TOOLS
        return create_react_agent(ScriptedModel(messages=script), QUALITY_TOOLS)

    monkeypatch.setattr(chat_module, "build_chat_agent", scripted)
    reply = _ask(client, "quality", "How many passed?", mode="live",
                 history=[{"role": "user", "text": "Hi"},
                          {"role": "assistant", "text": "Hello"}]).json()
    assert reply == {"reply": "84 of 90 passed.",
                     "tool_calls": [{"tool": "check_quality_results", "args": {}}],
                     "mode": "live"}
    assert calls == ["quality"]


def test_a_live_chat_failure_gives_a_plain_message(client, monkeypatch):
    def broken(*args, **kwargs):
        raise RuntimeError("503 overloaded")

    monkeypatch.setattr(chat_module, "chat", broken)
    failed = _ask(client, "quality", mode="live")
    assert failed.status_code == 503
    assert "Practice mode" in failed.json()["detail"]


def test_live_chats_are_capped_per_day(client, monkeypatch):
    from webapp.control_api import main

    monkeypatch.setenv("SCM_MAX_LIVE_CHATS_PER_DAY", "1")
    main._live_chats[f"{main.datetime.now():%Y-%m-%d}"] = 1
    assert _ask(client, "quality", mode="live").status_code == 429


def test_the_manager_can_use_every_tool_but_none_change_data():
    names = {tool.name for tool in chat_module.MEMBERS["manager"][2]}
    assert len(names) == 21
    assert not [n for n in names if any(w in n for w in ("create", "transfer_stock", "delete"))]


def test_factory_page_data(client):
    body = client.get("/api/factory").json()
    assert {s["name"] for s in body["suppliers"]} >= {"Acme Steel", "Beta Metals"}
    assert any(row["material_id"] == "M-STEEL" and row["warehouse_id"] == "WH-PUNE"
               and row["qty"] == 80 for row in body["stock"])
