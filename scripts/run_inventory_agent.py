"""Run the Inventory agent with a real AI model on the sample factory.

The request below is the question the Supplier agent asks after finding the shortage. In a
later phase, the manager will pass it across automatically.

    python -m scm.seed
    python scripts/run_inventory_agent.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from agents.inventory import run_inventory_agent

REQUEST = (
    "The Supplier agent reports that WH-NASHIK is 60 units short of M-STEEL, needed by "
    "2026-11-13. Can stock from another warehouse cover this?"
)


def main() -> None:
    result = run_inventory_agent(REQUEST)
    print("TOOLS THE AGENT CHOSE")
    for number, call in enumerate(result["tool_calls"], 1):
        print(f"  {number}. {call['tool']}({call['args']})")
    print("\nREPORT\n")
    print(result["report"])


if __name__ == "__main__":
    main()
