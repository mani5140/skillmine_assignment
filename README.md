# Multi-Agent Research Assistant

A full-stack application powered by a reliable multi-agent system. An orchestrator coordinates three specialist agents — Gatherer, Analyser, and Writer — to produce research briefings from natural language goals. The system emphasises **coordination** and **reliability**: context survives every handoff, the system always terminates, and it degrades gracefully under failure.

---

## Setup Instructions

### Prerequisites

- Python 3.11+
- Node.js 18+
- Groq API key (free at https://console.groq.com)

### Backend (5 steps)

```bash
cd backend
python -m venv venv
venv\Scripts\activate        # Windows (use source venv/bin/activate on Mac/Linux)
pip install -r requirements.txt
copy .env.example .env       # Then edit .env and add your GROQ_API_KEY
```

### Frontend

```bash
cd frontend
npm install
```

### Run the Application

**Terminal 1 — Backend:**
```bash
cd backend
venv\Scripts\activate
uvicorn app.main:app --reload --port 8000
```

**Terminal 2 — Frontend:**
```bash
cd frontend
npm run dev
```

Open http://localhost:3000 in your browser.

---

## Architecture Overview

```
┌─────────────────────────────────────────────────────────────────┐
│                         USER (Browser)                           │
│                    React + Vite Frontend                         │
│         TaskInput → TaskRunner (SSE) → TaskHistory              │
└──────────────────────────┬──────────────────────────────────────┘
                           │ HTTP + SSE
┌──────────────────────────▼──────────────────────────────────────┐
│                     FastAPI Backend                             │
│  ┌─────────────────────────────────────────────────────────┐    │
│  │                    Orchestrator                         │    │
│  │  • Decomposes goal into sub-tasks via LLM               │    │
│  │  • Delegates to specialist agents                       │    │
│  │  • Manages bounded context (ContextPayload)             │    │
│  │  • Enforces max steps, token budget, timeouts           │    │
│  │  • Emits trace events via callback → SSE to frontend    │    │
│  └───────┬─────────────────┬─────────────────┬─────────────┘    │
│          │                 │                 │                  |
│  ┌───────▼───────┐  ┌──────▼──────┐ ┌───────▼───────┐           │
│  │   Gatherer    │  │  Analyser   │ │    Writer     │           │
│  │  Collects     │  │  Evaluates  │ │  Produces     │           │
│  │  information  │  │  & synth.   │ │  final doc    │           │
│  └───────────────┘  └─────────────┘ └───────────────┘           │
│                                                                  │
│  ┌──────────────────────────────────────────────────────────┐   │
│  │  LLM Client (Groq) — retry, backoff, timeout, tokens     │   │
│  └──────────────────────────────────────────────────────────┘   │
│  ┌──────────────────────────────────────────────────────────┐   │
│  │  SQLite Persistence — tasks, trace, results              │   │
│  └──────────────────────────────────────────────────────────┘   │
└─────────────────────────────────────────────────────────────────┘
```

### Request Flow

1. User enters a research goal in the frontend
2. Frontend POSTs to `/api/tasks` → creates a task in SQLite
3. Frontend connects to `/api/tasks/{id}/stream` (SSE)
4. Backend starts the Orchestrator which:
   - Calls the LLM to decompose the goal into 2-4 sub-tasks
   - Delegates each sub-task to the appropriate specialist agent
   - Passes bounded context between agents at each handoff
   - Emits trace events through the SSE stream in real-time
5. Each specialist agent receives context, calls the LLM, returns its result
6. Orchestrator assembles the final result and persists the completed task
7. Frontend displays coordination trace, sub-task status, and final briefing

---

## Agents: Design & Roles

### Orchestrator
- **Role**: Central coordinator — decomposes goals, delegates work, manages state
- **Why**: A single point of control prevents confusion about task ownership and enables enforcement of global limits (steps, tokens, timeouts)
- **Capabilities**: Goal decomposition via LLM, dynamic delegation based on task content, context management, trace emission

### Gatherer Agent
- **Role**: Information collector — finds relevant facts, data, and perspectives on a topic
- **Why**: Separating collection from analysis lets each agent focus on a single cognitive task, producing better results
- **Prompt design**: Instructed to be factual and comprehensive, avoid analysis, provide 4-8 key pieces of information

### Analyser Agent
- **Role**: Evaluator — synthesizes gathered information, identifies patterns, draws conclusions
- **Why**: Analysis on pre-gathered data is more focused than trying to gather and analyse simultaneously
- **Prompt design**: Instructed to find patterns, assess reliability, produce bullet-point findings

### Writer Agent
- **Role**: Content producer — transforms analysis into a polished, readable briefing
- **Why**: A dedicated writing step produces consistently better-structured output than asking an analyst to also write well
- **Prompt design**: Instructed to produce a self-contained 300-600 word markdown document

---

## Context & State Strategy

### The Problem
When one agent's output becomes another's input, information can be lost, corrupted, or grow unboundedly. This is the most common failure in multi-agent systems.

### Our Approach: Bounded ContextPayload

The `ContextPayload` is a structured object passed between agents at each handoff:

```python
class ContextPayload:
    goal: str               # The original user goal (immutable)
    sub_task: str           # Current agent's specific task
    gathered_info: list     # Gatherer outputs (bounded, trimmed FIFO)
    analysis: str           # Analyser output (truncated if over budget)
    key_findings: list      # Extracted bullet points (max 5)
    constraints: list       # Any constraints from the goal
    token_count: int        # Current estimated token size
```

### Key Design Decisions

1. **Bounded by construction**: The `trim_to_budget()` method ensures context never exceeds the remaining token budget. Oldest gathered info is dropped first (FIFO), then analysis is truncated.

2. **Structured, not freeform**: Each field has a specific purpose. Agents receive only what they need — the Writer doesn't see raw gathered info if analysis is available.

3. **Token accounting**: Every context payload tracks its estimated size. The orchestrator checks this before each handoff.

4. **Handoff transparency**: Every context handoff emits a trace event showing what was passed (item counts, token size), making it auditable.

### What Each Agent Receives

| Agent | Receives | Doesn't Receive |
|-------|----------|-----------------|
| Gatherer | goal, sub_task, constraints | Prior gathered info, analysis |
| Analyser | goal, sub_task, gathered_info (last 3), constraints | — |
| Writer | goal, sub_task, analysis, key_findings, gathered_info (bounded) | Raw constraints |

---

## Reliability Strategy

### Guaranteed Termination

The system **cannot** run forever. Three hard limits enforce this:

1. **Max Steps (default 10)**: Each LLM call counts as a step. Once reached, remaining sub-tasks are skipped.
2. **Token Budget (default 8000)**: Total tokens across all agents. Once exhausted, remaining sub-tasks are skipped.
3. **Per-call Timeout (default 60s)**: Each individual LLM call times out after 60 seconds.

### Loop Prevention

- Sub-tasks are assigned **exactly once** to **one agent** — no task ping-pong.
- The orchestrator runs sub-tasks sequentially in a fixed order. An agent cannot delegate back to the orchestrator or to another agent.
- Each sub-task has a clear owner; the orchestrator never re-assigns a completed task.

### Bounded Cost

- Token budget is set per task (configurable via `TOKEN_BUDGET` env var)
- Each agent call's tokens are tracked and subtracted from the budget
- The orchestrator checks the budget before each delegation — if exhausted, it stops

### Progress Guarantee

- Every sub-task transitions through: `pending → running → completed/failed/skipped`
- No sub-task can stay in `running` indefinitely (timeout enforces this)
- After all sub-tasks are processed (completed, failed, or skipped), the orchestrator always assembles whatever result is available

---

## Failure Handling

### Retry with Exponential Backoff

Each specialist agent gets up to 3 retry attempts (configurable):
- Attempt 1: immediate
- Attempt 2: wait 4 seconds
- Attempt 3: wait 8 seconds

### Rate Limit Handling

The LLM client specifically catches `RateLimitError` from OpenAI and backs off exponentially (2s, 4s, 8s). This prevents hammering a rate-limited API and gives it time to recover.

### Failure Classification

| Error Type | Retryable? | Behaviour |
|------------|-----------|-----------|
| Rate limit (429) | Yes | Backoff 2^(attempt+1) seconds |
| Server error (5xx) | Yes | Backoff 2^(attempt+1) seconds |
| Timeout | Yes | Backoff 2^attempt seconds |
| Client error (4xx) | No | Fail immediately |
| JSON parse error | No | Fail immediately |
| Unexpected exception | No | Fail immediately |

### Graceful Degradation

When a specialist fails permanently:
- Its sub-task is marked `failed` with the error message
- The orchestrator **continues** with remaining sub-tasks
- If the Writer fails but Gatherer/Analyser succeeded → status `partial`, user gets raw findings
- If all agents fail → status `failed`, honest error message explaining what went wrong
- The system **never fabricates** a result or silently drops failures

### Honest Reporting

The final result always tells the user:
- How many sub-tasks completed vs. failed vs. skipped
- Why something failed (timeout, rate limit, budget exhausted)
- Whether the result may be incomplete

---

## Prompt Design Strategy

### Principles

1. **Single responsibility**: Each agent prompt focuses on one cognitive task (gather OR analyse OR write)
2. **Clear output format**: Each prompt specifies exactly what format to produce (bullet points, word limits, JSON)
3. **Role boundaries**: Each prompt explicitly says what NOT to do ("do not analyze" for Gatherer)
4. **Bounded output**: Max token limits on each LLM call prevent runaway generation
5. **Low temperature for structure**: Decomposition uses temp=0.3 for predictability; writing uses temp=0.6 for quality

### Decomposition Prompt Design

The orchestrator's decomposition prompt:
- Lists available agents with their capabilities
- Gives rules (2-4 sub-tasks, logical ordering, final task = writer)
- Specifies JSON output format with example
- Uses low temperature (0.3) for consistent, parseable output

### Agent Prompt Design

Each specialist's system prompt includes:
- Role identity and responsibilities
- Output format specification (word limits, structure)
- Explicit boundaries (what to do and what NOT to do)
- Temperature tuned to task (0.5 for gathering, 0.4 for analysis, 0.6 for writing)

---

## Coordination Transparency

The system provides full visibility into the coordination process:

1. **Trace Timeline**: Every significant event is logged with timestamp, agent, event type, and message
2. **Context Snapshots**: At each handoff, the trace shows what was passed (item counts, token sizes)
3. **Sub-task Status**: Each sub-task shows its status, assigned agent, retries, and any errors
4. **Token Tracking**: Running total of tokens used, visible in the trace and header
5. **Real-time Streaming**: Events appear as they happen via SSE, not after the fact

---

## API Reference

| Method | Endpoint | Description |
|--------|----------|-------------|
| POST | `/api/tasks` | Create a new task |
| GET | `/api/tasks` | List all tasks (history) |
| GET | `/api/tasks/{id}` | Get task details |
| GET | `/api/tasks/{id}/stream` | SSE stream of coordination events |
| POST | `/api/tasks/{id}/cancel` | Cancel a running task |
| DELETE | `/api/tasks/{id}` | Delete a task from history |
| GET | `/health` | Health check |

---

## Configuration

All configuration is via environment variables (see `.env.example`):

| Variable | Default | Description |
|----------|---------|-------------|
| `GROQ_API_KEY` | — | Your Groq API key (required) |
| `MODEL_NAME` | `llama-3.1-8b-instant` | Model to use for all agents |
| `MAX_STEPS` | `10` | Maximum LLM calls per task |
| `MAX_RETRIES` | `3` | Retry attempts per agent |
| `TOKEN_BUDGET` | `8000` | Total token budget per task |
| `TIMEOUT_SECONDS` | `60` | Timeout per LLM call |

---

## Assumptions

- Users have a Groq API key with access to the configured model
- The system runs on a single machine (no distributed coordination needed)
- Tasks are independent — no cross-task state sharing
- The LLM's training knowledge is sufficient for research (no live web search)
- SQLite is adequate for persistence (no concurrent multi-user writes expected)

---

## Improvements (Given More Time)

- **Live web search**: Integrate search APIs so the Gatherer can access current information
- **Parallel delegation**: Run independent sub-tasks concurrently for faster completion
- **Human-in-the-loop**: Let users approve/reject individual sub-task results before proceeding
- **Shared scratchpad**: Allow agents to write to and read from a shared memory
- **Resumable tasks**: Persist mid-execution state so tasks survive server restarts
- **Cost dashboard**: Live per-task and aggregate cost tracking with alerts
- **Dynamic routing**: Let the Analyser request more gathering if information is insufficient
- **Evaluation suite**: Automated tests on fixed goals measuring completion rate, step count, and recovery
- **WebSocket upgrade**: Replace SSE with WebSocket for bidirectional communication
- **Multi-model support**: Use different models for different agents (cheaper model for gathering, stronger for analysis)
- **Authentication**: Add user accounts and task ownership
- **Rate limit pooling**: Share rate limit state across tasks to prevent global exhaustion

---

## Tech Stack

- **Backend**: Python 3.11, FastAPI, Groq SDK, aiosqlite, Pydantic v2
- **Frontend**: React 18, Vite 5, react-markdown
- **Database**: SQLite (file-based, zero config)
- **Streaming**: Server-Sent Events (SSE)
- **Styling**: Custom CSS (no framework dependency)
