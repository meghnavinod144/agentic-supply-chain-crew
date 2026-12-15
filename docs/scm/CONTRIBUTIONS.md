# What this project adds to Titan

[Titan Operations Sentinel](https://github.com/ma731/titan-operations-sentinel) (MIT) responds
to a single machine-failure alert. Its agents run on JSON sample files, and an approval
produces plan text. This project reuses Titan's foundations and builds a supply chain crew
that acts on a real database.

## Reused from Titan

- The model setup (`llm.py`) that swaps AI providers through one setting
- The pattern of specialist ReAct agents with a supervisor (LangGraph)
- The `interrupt()` approval idea, and the habit of keeping guarantees in code, not prompts
- Its testing and evaluation style

## Changed in Titan's own code

| Change | Why |
|---|---|
| `llm.py`: replies given as a list of parts are turned into text | Newer Gemini models crashed Titan's routing |
| `llm.py`: default model changed | The old default was closed to new users |
| `graph.py`: agent reports read through the same helper | Reports were coming back empty |

## Added

| Area | What | Files |
|---|---|---|
| System of record | 19-table factory database with enforced rules, sample story, safe actions with idempotency keys | `scm/` |
| Crew | Six agents (Supplier, Inventory, Production, Logistics, Quality, Risk) with 21 read-only tools | `agents/`, `tools/*_tools.py`, `prompts/scm_*`, `prompts/supplier_*`, `prompts/inventory_*` |
| Manager | Rules for who may go next, AI ordering within them, agent-to-agent questions, AI recommendation checked by code | `crew/graph.py`, `prompts/manager_*` |
| Decision support | Options with cost, arrival, customer delivery date, side effects and risk warnings, all calculated in code | `crew/options.py`, `scm/planning.py` |
| Durable approval | Runs saved to disk (Titan's were in memory); approval works once; facts re-checked before acting | `crew/graph.py` |
| Real actions | Approved transfers and purchase orders change the database, are verified, and are monitored until resolved | `scm/actions.py`, `crew/options.py` |
| Risk veto | The Risk agent can stop an approval; if it fails, a person still decides, with a warning | `crew/graph.py` |
| Reliability | Retry with waiting on rate limits; a failed or looping agent is reported, never passed off as a report | `agents/runner.py` |
| Control room | Web server and screen: live crew progress, decision card, outcome, audit log, Practice mode | `webapp/control_api/`, `webapp/control-room/` |
| Evaluation | 11 scenarios with hand-worked answers, safety checks, baselines, live AI runs | `scm_eval/` |
| Tests | 148 new tests, run without AI | `tests/test_scm_*`, `test_*_agent.py`, `test_crew.py`, `test_phase5_crew.py`, `test_control_api.py`, `test_agent_retry.py`, `test_model_reply_format.py` |

## How it was built

It was built with an AI coding assistant (Claude Code) working from my requirements and
decisions, one phase at a time, with each phase tested before the next. Bugs found along the
way are recorded in `LEARNING.md` in the project folder.
