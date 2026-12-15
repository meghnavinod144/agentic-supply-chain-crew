"""Run the crew from the Terminal.

    python -m scm.seed
    python scripts/run_crew.py start run-1
    python scripts/run_crew.py approve run-1 "Your Name" TRANSFER:WH-PUNE
    python scripts/run_crew.py reject run-1 "Your Name"
    python scripts/run_crew.py monitor D-PO-9001 2026-11-11

Each command is a separate program, so a waiting approval survives a restart.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from crew.graph import (
    build_crew,
    open_checkpointer,
    pending_approval,
    start_run,
    submit_decision,
)
from crew.options import monitor_disruption
from scm.db import connect


def show_events(result: dict) -> None:
    for event in result.get("events", []):
        if event["type"] == "route" and event["to"] != "plan":
            choices = event.get("allowed", [event["to"]])
            print(f"\n>>> MANAGER: next is {event['to']} "
                  f"(chosen by {event['source']} from {', '.join(choices)})")
        if event["type"] == "agent_report":
            tools = ", ".join(call["tool"] for call in event["tool_calls"])
            print(f"\n--- {event['agent'].upper()} (tools: {tools})\n{event['report']}")
        elif event["type"] == "agent_failed":
            print(f"\n--- {event['agent'].upper()} FAILED: {event['error']}")


def show_approval(card: dict) -> None:
    recommended = card["recommendation"]
    print("\n=== YOUR APPROVAL IS NEEDED ===")
    print(f"Run paused. Recommendation ({recommended['source']}): {recommended['option_id']}")
    print(recommended["reason"])
    print(f"Risk agent's verdict: {card['risk_verdict']}")
    if card["failed_agents"]:
        print(f"WARNING: missing input from {', '.join(card['failed_agents'])}")
    print("\nOptions:")
    for option in card["options"]:
        state = "OK     " if option["feasible"] else "NOT OK "
        print(f"  {state}{option['id']:<20} Rs {option['immediate_cost_inr']:>9,.0f}  "
              f"arrives {option['arrival_date']}  {option['side_effect']}")
        for problem in option["problems"]:
            print(f"         problem: {problem}")
        for item in option.get("customer_impact") or []:
            print(f"         customer: {item['customer_name']} receives {item['delivery_date']}"
                  f" ({item['days_late']} day(s) late)")
        for flag in option.get("risk_flags", []):
            print(f"         risk: {flag}")


def main(argv: list[str]) -> None:
    command = argv[0] if argv else ""
    if command == "monitor":
        conn = connect()
        print(monitor_disruption(conn, argv[1], argv[2]))
        conn.close()
        return

    graph = build_crew(open_checkpointer())
    if command == "start":
        result = start_run(graph, argv[1])
        show_events(result)
        card = pending_approval(graph, argv[1])
        if card:
            show_approval(card)
        else:
            print(f"\nStatus: {result['status']}")
    elif command == "approve":
        result = submit_decision(graph, argv[1], {
            "decision": "approve", "approver": argv[2], "option_id": argv[3],
        })
        print(f"Status: {result['status']}")
        print(f"Result: {result.get('execution')}")
        print(f"Checked: {result.get('verification')}")
    elif command == "reject":
        result = submit_decision(graph, argv[1], {"decision": "reject", "approver": argv[2]})
        print(f"Status: {result['status']}")
    else:
        print(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
