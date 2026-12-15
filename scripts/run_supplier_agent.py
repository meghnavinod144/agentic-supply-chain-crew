"""Run the Supplier agent with a real AI model on the sample factory.

    python -m scm.seed
    python scripts/run_supplier_agent.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from agents.supplier import run_supplier_agent

REQUEST = "Check for supplier problems and tell me what we should do."


def main() -> None:
    result = run_supplier_agent(REQUEST)
    print("TOOLS THE AGENT CHOSE")
    for number, call in enumerate(result["tool_calls"], 1):
        print(f"  {number}. {call['tool']}({call['args']})")
    print("\nREPORT\n")
    print(result["report"])


if __name__ == "__main__":
    main()
