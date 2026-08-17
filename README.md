# Multi-Agent Research Assistant

A full-stack app where a small team of AI agents collaborates to produce research briefings. You give it a goal in plain English, and behind the scenes an orchestrator breaks that goal into pieces, hands each piece to the right specialist, and stitches the results together — all while showing you exactly what's happening.

The point isn't just that multiple agents exist. It's that they **work together reliably**: context doesn't get lost between handoffs, the system always finishes (no infinite loops), and when something breaks it tells you honestly instead of hanging or making things up.

---

## Quick Start

### What you need

- Python 3.11+
- Node.js 18+
- A Groq API key (free at https://console.groq.com)

### Setup

```bash
# 1. Backend
cd backend
python -m venv venv
venv\Scripts\activate          # on Mac/Linux: source venv/bin/activate
pip install -r requirements.txt

# 2. Create your .env
copy .env.example .env
# Open .env and paste your GROQ_API_KEY

# 3. Frontend
cd ../frontend
npm install
```

### Run

```bash
# Terminal 1
cd backend
venv\Scripts\activate
uvicorn app.main:app --reload --port 8000

# Terminal 2
cd frontend
npm run dev
```

Open **http://localhost:3000** and you're good to go.

---

## How It Works (Architecture)

Here's what happens when you type a research goal and hit "Start":

```
You type: "What's happening with AI regulation globally?"
                            │
                            ▼
┌──────────────────────────────────────────────────────────┐
│                      Frontend (React)                      │
│  Shows real-time trace of which agent is doing what       │
└─────────────────────────────┬────────────────────────────┘
                              │ SSE stream
                              ▼
┌──────────────────────────────────────────────────────────┐
│                    FastAPI Backend                         │
│                                                           │
│   ┌─────────────────────────────────────────────────┐    │
│   │               ORCHESTRATOR                       │    │
│   │                                                  │    │
│   │  1. Calls LLM to decompose goal into steps      │    │
│   │  2. Delegates each step to the right agent       │    │
│   │  3. Passes context between them (bounded)        │    │
│   │  4. Enforces limits so it can't run forever      │    │
│   │  5. Assembles final result                       │    │
│   └──────┬────────────────┬───────────────┬──────────┘    │
│          │                │               │               │
│    ┌─────▼─────┐   ┌─────▼─────┐   ┌─────▼─────┐       │
│    │ GATHERER  │   │ ANALYSER  │   │  WRITER   │       │
│    │           │   │           │   │           │       │
│    │ Finds     │   │ Makes     │   │ Writes    │       │
│    │ facts     │   │ sense of  │   │ the final │       │
│    │ & data    │   │ the data  │   │ briefing  │       │
│    └───────────┘   └───────────┘   └───────────┘       │
│                                                           │
│   ┌─────────────────────────────────────────────────┐    │
│   │  Groq LLM Client — with retry & backoff         │    │
│   └─────────────────────────────────────────────────┘    │
│   ┌─────────────────────────────────────────────────┐    │
│   │  SQLite — persists tasks so history survives     │    │
│   └─────────────────────────────────────────────────┘    │
└──────────────────────────────────────────────────────────┘
```

The frontend connects via Server-Sent Events so you see each step as it happens — not after the whole thing finishes.

---

## The Agents

### Why these three?

Research naturally breaks into three cognitive tasks that are better done separately:

1. **Collecting information** is different from analyzing it — a good researcher separates these.
2. **Analysis** requires looking at everything together and finding patterns, which is a different skill.
3. **Writing clearly** is its own thing — taking messy analysis and making it readable.

So that's what the agents do:

### Orchestrator

The coordinator. It doesn't do any "research" itself — it figures out the plan, decides who does what, passes information between agents, and makes sure everything finishes.

If an agent fails, the orchestrator handles it (retry, skip, or stop honestly). It also enforces hard limits so a single task can't run forever or burn infinite tokens.

### Gatherer

Collects raw information about the topic. Told to be comprehensive and factual — not to analyze or draw conclusions (that's someone else's job). Usually the first to run.

### Analyser

Takes what the Gatherer found and makes sense of it — identifies key themes, evaluates importance, spots contradictions. Its output is structured (bullet points, findings) so the Writer can work with it easily.

### Writer

Takes the analysis and produces the actual human-readable briefing. This is what the user ultimately reads. It's told to make the document self-contained so someone can read it cold and come away informed.

---

## Context & State Strategy

This is where multi-agent systems usually break. One agent produces output, the next one needs it as input, and somewhere in between things get lost, duplicated, or the context grows until it overflows.

### How we handle it

There's a `ContextPayload` object that travels between agents. It's structured, not freeform:

```
ContextPayload:
  goal          → the original user request (never changes)
  sub_task      → what this specific agent should do right now
  gathered_info → list of info the Gatherer produced
  analysis      → the Analyser's output
  key_findings  → extracted bullet points (max 5)
```

### Keeping it bounded

The context has a `trim_to_budget()` method. Before every handoff, the orchestrator checks: "Is this context too big for what we have left?" If yes, it trims — oldest gathered info gets dropped first, then analysis gets truncated.

This means the system **cannot** overflow its context window. It might lose some older information, but it will always stay within limits.

### What each agent actually sees

- **Gatherer** gets: the goal + its specific task. It doesn't need prior outputs (it's first).
- **Analyser** gets: the goal + task + gathered info (last 3 items max).
- **Writer** gets: goal + task + analysis + key findings. It doesn't see raw gathered info if analysis is available.

Every handoff is logged in the trace so you can see exactly what was passed.

---

## Reliability Strategy

The system **must** always terminate. This isn't a nice-to-have — it's a hard requirement. Here's how:

### Three hard limits (any one is enough to stop it)

1. **Max steps = 10** — every LLM call counts. Hit 10, remaining work gets skipped.
2. **Token budget = 8000** — total across all agents. Exhausted? Stop.
3. **Per-call timeout = 60s** — a single LLM call can't hang forever.

### No loops possible

The architecture makes loops structurally impossible:
- Sub-tasks run in a fixed sequence. An agent cannot delegate back to the orchestrator.
- Each sub-task has exactly one owner. It either completes, fails, or gets skipped.
- Nothing can re-queue a task that's already been attempted.

### Cancellation

Users can cancel a running task at any time. The orchestrator has a `_cancelled` flag — once set, it skips all remaining steps and saves whatever it has so far.

### Human-in-the-loop (optional)

You can enable "Approve each step" when creating a task. The orchestrator will pause before each agent runs and wait for you to approve or skip. There's a 5-minute timeout on this — if you walk away, it doesn't hang forever.

---

## Failure Handling

Things will go wrong. The LLM will be slow, rate-limited, or return garbage. Here's how the system deals with it:

### Retries with backoff

Each agent gets 3 attempts. If it fails:
- Wait 4 seconds, try again.
- Wait 8 seconds, try again.
- If it still fails → mark as failed, move on.

### Rate limits specifically

Groq's API returns 429 when you hit rate limits. The client catches this and backs off exponentially. It doesn't just fail immediately — it waits and tries again.

### What happens when an agent fails permanently

The orchestrator **keeps going**. If the Gatherer fails but the Analyser and Writer can still run (maybe with less info), they will. The final result gets a note saying "some sub-tasks failed, result may be incomplete."

### Honest stopping

If nothing works — all agents fail, can't decompose the goal, etc. — the system stops and tells you exactly what went wrong. It never fabricates a result or pretends everything is fine.

### What it never does

- Never hangs silently
- Never loops between agents
- Never makes up a result when it couldn't actually produce one
- Never burns unlimited tokens

---

## Prompt Design

### One job per prompt

Each agent has a single, focused system prompt. The Gatherer isn't asked to analyze. The Analyser isn't asked to write beautifully. This separation produces better results than asking one model to do everything.

### Output format is specified

Each prompt tells the agent exactly what format to use — word limits, whether to use bullets, what to include and exclude. This makes the outputs predictable and easy for the next agent to consume.

### Temperature choices

- **Decomposition (Orchestrator)**: 0.3 — needs to be predictable, parseable JSON.
- **Gathering**: 0.5 — some variety in info, but mostly factual.
- **Analysis**: 0.4 — structured thinking, not too creative.
- **Writing**: 0.6 — readable prose needs a bit more creativity.

### The decomposition prompt

This is the most important one. It tells the orchestrator's LLM call about available agents, their capabilities, ordering rules, and output format (strict JSON). It includes an example so the model knows exactly what's expected.

---

## Assumptions

- **Single user at a time** — SQLite handles one writer at a time, which is fine for this use case.
- **LLM knowledge is sufficient** — the Gatherer uses model knowledge, not live web search. For many research topics this works; for breaking news it won't.
- **Groq free tier is adequate** — rate limits exist but the backoff handles them.
- **Tasks are independent** — no shared memory between different tasks.

---

## Improvements (Given More Time)

Here's what I'd add next, roughly in priority order:

1. **Web search integration** — let the Gatherer actually search the internet instead of relying on training data.
2. **Parallel execution** — if two sub-tasks don't depend on each other, run them simultaneously.
3. **Smarter context** — instead of naive truncation, use summarization to compress old context.
4. **Streaming agent output** — show each agent's response as it's generated, not just after it finishes.
5. **Cost tracking dashboard** — show cumulative cost per task with alerts.
6. **Evaluation suite** — automated tests with fixed goals to measure quality and recovery.
7. **Multiple models** — use a cheaper model for gathering, stronger one for analysis.
8. **Authentication** — user accounts, task ownership.
9. **Resumable tasks** — save mid-execution state so tasks survive server restarts.

---

## Tech Stack

| Layer | Tech |
|-------|------|
| Backend | Python, FastAPI, Groq SDK, Pydantic v2 |
| Frontend | React 18, Vite 5 |
| Database | SQLite (via aiosqlite) |
| Streaming | Server-Sent Events |
| Styling | Plain CSS (no framework) |

---

## API Endpoints

| Method | Path | Description |
|--------|------|-------------|
| POST | `/api/tasks` | Create a task |
| GET | `/api/tasks` | List all tasks |
| GET | `/api/tasks/{id}` | Get task details |
| GET | `/api/tasks/{id}/stream` | SSE stream (runs the task) |
| POST | `/api/tasks/{id}/cancel` | Cancel running task |
| POST | `/api/tasks/{id}/approve` | Approve pending step |
| POST | `/api/tasks/{id}/reject` | Skip pending step |
| POST | `/api/tasks/{id}/rerun` | Rerun with adjusted goal |
| DELETE | `/api/tasks/{id}` | Delete from history |

---

## Configuration

Set these in `backend/.env`:

| Variable | Default | What it does |
|----------|---------|--------------|
| `GROQ_API_KEY` | — | Your Groq key (required) |
| `MODEL_NAME` | `openai/gpt-oss-20b` | Which model to use |
| `MAX_STEPS` | `10` | Max LLM calls per task |
| `MAX_RETRIES` | `3` | Retries per agent |
| `TOKEN_BUDGET` | `8000` | Total token cap per task |
| `TIMEOUT_SECONDS` | `60` | Per-call timeout |
