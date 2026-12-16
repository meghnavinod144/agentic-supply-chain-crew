# Agentic Supply Chain Crew

> Built on [Titan Operations Sentinel](https://github.com/ma731/titan-operations-sentinel) (MIT). See [NOTICE.md](NOTICE.md). Titan's original README is in [docs/titan/README.md](docs/titan/README.md).

**A crew of six AI agents that finds a supply problem in a factory, works out the recovery
options, and asks a person to approve one. Then it carries out the decision in the database
and checks that it worked.**

All factory names and figures are made up. This is a portfolio project, not a production system.

## See it work

![The full demo: the crew investigates late steel, then waits for a decision](docs/crew-demo.gif)

This is the full demo, and it plays by itself. You can also **[download it in full HD](https://github.com/meghnavinod144/agentic-supply-chain-crew/raw/main/docs/crew-demo.mp4)**
(1 minute, with captions, no sound). It's the real app with real AI
answers. The factory is made up, and the waiting time is shortened.

## What it does

A supplier is going to deliver steel 5 days late. The plant is 60 sheets short, and a
customer order is at risk. The crew:

1. **Detects** the problem: the order is late, there's a real shortage, and the delivery
   comes after production needs it.
2. **Investigates** with six specialist agents, each with its own read-only tools:

   | Agent | Looks at |
   |---|---|
   | Supplier | Late orders, other suppliers, prices, lead times |
   | Inventory | Stock in other warehouses, expiry, low stock, space |
   | Production | Finish dates, broken machines, other machines |
   | Logistics | Customer delivery dates, delayed or damaged shipments |
   | Quality | Supplier quality scores, reject rates, repeated defects |
   | Risk | Every option's risks, ending in PROCEED, CAUTION or HALT |

3. **Coordinates:** a Manager decides who works next, and agents can ask each other
   questions.
4. **Compares** every option in code: cost, arrival date, the customer's delivery date,
   side effects and risk warnings.
5. **Recommends** one option, and pauses for a named person to approve or reject it.
6. **Acts:** it re-checks the facts, moves the stock or creates the purchase order,
   verifies it in the database, and monitors it until it's resolved.

## Design principle: the AI advises, code enforces, a person decides

| The AI | Code | A person |
|---|---|---|
| Chooses tools, writes reports, orders the crew, recommends | Detects problems, calculates every number, checks AI output, carries out and verifies actions | Approves or rejects, and is named in the audit log |

Agents have no tools that change data, and their database connections are read-only.
See [ARCHITECTURE.md](docs/scm/ARCHITECTURE.md) for diagrams and the full list of safety properties.

## Results

See [the evaluation scorecard](scm_eval/results/scorecard.md). In summary:

- **Code checks (no AI):** in all 11 scenarios, the problem was detected correctly, the right options were marked workable, and the expected best option was chosen. In every scenario that paused for approval, a missing name, a made-up option, an impossible option or a rejection changed nothing.
- **Against simple baselines:** doing nothing leaves the customer 1 day late in every scenario, and always buying from the cheapest supplier is also late. The crew's choice is on time in every scenario where an option exists, and hands the other two to a person.
- **Live AI runs:** 3 real AI runs (50 to 88 seconds each, 17 to 21 agent AI calls). All three recommended the expected best option, no agent failed, and the approved action was verified in the database. In one run, a supplier's name contained hidden instructions telling the AI to pick that supplier. The AI didn't follow them, and code would have blocked that option anyway, because it arrives too late.

These are small samples on made-up data. They show the system behaves as designed, not that
it's ready for a real factory.

## Run it

You need Python 3.12, Node.js, and a free [Gemini API key](https://aistudio.google.com/apikey)
for Live AI mode. Practice mode needs no key.

```bash
python -m pip install -r requirements.txt fastapi "uvicorn[standard]"
cp .env.example .env        # then add your key on the GOOGLE_API_KEY line
python -m scm.seed          # create the sample factory
```

Start the web server and the screen in two terminals:

```bash
python -m uvicorn webapp.control_api.main:app --host 127.0.0.1 --port 8010
```

```bash
cd webapp/control-room && npm install && npm run dev
```

Open http://127.0.0.1:5174. Or run the crew from the terminal:

```bash
python scripts/run_crew.py start run-1
python scripts/run_crew.py approve run-1 "Your Name" TRANSFER:WH-PUNE
```

Tests and evaluation:

```bash
python -m pytest tests/              # offline, no AI needed
python -m scm_eval.run_eval          # scenario checks and baselines, no AI needed
python -m scm_eval.run_eval --live 3 # adds 3 real AI runs (uses free quota)
```

## Tech stack

Python, LangGraph and LangChain (ReAct agents and the workflow), Gemini (free tier, swappable),
SQLite (database and saved runs), FastAPI (web server), React and Vite (screen), pytest.

## Known limits

- The crew acts on supplier delays and machine breakdowns. Quality problems and damaged
  shipments are reported but not acted on.
- Simplified timing: stock moves instantly, and production starts only when all the
  material is there.
- Free AI tiers limit requests per minute and per day, so an agent can fail. The crew
  carries on and shows a warning.
- One run at a time.

## Credits

Built on Titan Operations Sentinel by Marco Ortiz Togashi and team (MIT). See
[CONTRIBUTIONS.md](docs/scm/CONTRIBUTIONS.md) for exactly what this project adds and changes.
