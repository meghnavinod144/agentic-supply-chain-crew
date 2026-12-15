# Architecture

The diagrams use Mermaid, which GitHub draws automatically.

## The whole system

```mermaid
flowchart LR
    person([Operations manager]) -->|watches, approves or rejects| screen[Control room<br/>React + Vite]
    screen -->|HTTP: /api/...| server[Web server<br/>FastAPI]
    server -->|starts and resumes runs| crew[Crew workflow<br/>LangGraph]
    crew -->|six specialists + manager| model[(AI model<br/>Gemini free tier,<br/>swappable)]
    crew -->|read-only tools| db[(Factory database<br/>SQLite)]
    crew -->|approved actions only| actions[Actions<br/>plain code]
    actions --> db
    crew -->|saves every step| checkpoints[(Saved runs<br/>SQLite checkpointer)]
```

## One supply problem, start to finish

```mermaid
flowchart TD
    detect[Detect: code<br/>late order + real shortage + too late] --> manager{Manager<br/>rules decide who may go next,<br/>AI picks among them}
    manager --> supplier[Supplier agent]
    manager --> inventory[Inventory agent]
    manager --> production[Production agent]
    manager --> logistics[Logistics agent]
    manager --> quality[Quality agent]
    supplier --> manager
    inventory --> manager
    production --> manager
    logistics --> manager
    quality --> manager
    manager --> risk[Risk agent<br/>always last]
    risk --> plan[Options: code<br/>cost, dates, customer impact, risk warnings]
    plan -->|Risk said HALT, or nothing works| escalate[Escalate to a person<br/>nothing changes]
    plan --> recommend[Manager recommends: AI<br/>checked by code]
    recommend --> pause[[Pause for a person<br/>saved to disk]]
    pause -->|reject or bad decision| stop[Nothing changes]
    pause -->|approve| recheck[Re-check the facts: code]
    recheck -->|changed| replan[Needs a new plan<br/>nothing changes]
    recheck --> execute[Transfer stock or create purchase order: code]
    execute --> verify[Read the database again: code]
    verify --> monitor[Monitor until resolved: code]
```

## Who decides what

| Decision | Made by | Why |
|---|---|---|
| Is there a real problem? | Code | Must be right every time |
| Which tools an agent uses, and what its report says | AI | Judgement and explanation |
| Who works next, among the allowed crew members | AI, within rules | Rules guarantee every member runs once, Supplier first and Risk last |
| Costs, dates, feasibility, risk warnings | Code | Arithmetic must never be invented |
| Which option to recommend | AI, checked by code | An option that isn't allowed is replaced by the rule-based choice and labelled |
| Stop before approval (HALT) | AI (Risk agent) | A cautious final check; it can only stop, never act |
| Approve or reject | A named person | Accountability |
| Carry out and verify the action | Code | Transactions, re-checks and an audit trail |

## How the agents communicate

- **Shared reports:** each agent's report is passed to every agent after it.
- **Direct questions:** an agent can end its report with `FOLLOWUP: <crew member> - <question>`,
  and that crew member is sent next, with the question.
- **The Manager** reads the reports so far when choosing who works next, and reads them all
  when recommending.

## Database design

```mermaid
erDiagram
    warehouses ||--o{ inventory_lots : holds
    warehouses ||--o{ warehouse_routes : "connected by"
    materials ||--o{ inventory_lots : "stored as"
    suppliers ||--o{ supplier_offers : makes
    materials ||--o{ supplier_offers : "offered in"
    suppliers ||--o{ purchase_orders : receives
    products ||--o{ bom_lines : "recipe"
    materials ||--o{ bom_lines : "used in"
    machines ||--o{ production_orders : runs
    sales_orders ||--o{ production_orders : "made for"
    customers ||--o{ sales_orders : places
    production_orders ||--o{ quality_inspections : "checked by"
    sales_orders ||--o{ shipments : "delivered by"
    materials ||--o{ waste_records : "wasted as"
    materials ||--o{ stock_transfers : "moved in"
    disruptions }o--|| materials : "short of"
    action_log }o--o{ disruptions : "records"
```

Rules the database enforces itself, even if the code had a bug:

- Stock can't go negative, and quantities must be positive (`CHECK`).
- Records can't point at something that doesn't exist (foreign keys).
- A retried action can't run twice (`UNIQUE` idempotency keys).
- A transfer can't go from a warehouse to itself.

## Safety properties, and where they are tested

| Property | Where it's enforced | Tested in |
|---|---|---|
| Agents can't change data | Read-only connections (`PRAGMA query_only`), and no action tools | `test_supplier_agent.py`, `test_inventory_agent.py`, `test_phase5_crew.py` |
| No change without a named approver | `scm/actions.py`, `crew/graph.py` | `test_scm_database.py`, `test_crew.py` |
| An approval survives a restart | SQLite checkpointer | `test_crew.py`, and a live two-program test |
| An approval works once | `submit_decision` | `test_crew.py`, `test_control_api.py` |
| Facts are re-checked before acting | `execute` node | `test_crew.py` |
| All or nothing | Transactions | `test_scm_database.py` |
| AI output that isn't allowed is replaced and labelled | `choose_recommendation`, `choose_route` | `test_crew.py`, `test_phase5_crew.py` |
| A failed agent doesn't hide the rest | `specialist` node | `test_crew.py`, `test_phase5_crew.py` |
