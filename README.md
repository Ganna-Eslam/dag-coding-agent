# DAG Coding Agent

**An autonomous multi-agent coding system that builds its own team for every task**

DAG Coding Agent turns a software request into a structured, executable workflow. It is built with LangGraph, LangChain and LLMs.

Many multi-agent systems rely on predefined agents and a fixed workflow. This one analyzes each request, creates a custom team of specialized subagents, and organizes their work into a Directed Acyclic Graph (DAG). It then manages the dependencies, runs independent tasks in parallel, validates the generated code, and adapts the plan when something goes wrong.

> **The goal:** an AI system that doesn't just write code, but plans, delegates, coordinates, reviews and repairs.

<p align="center">
  <img src="docs/images/build.png" alt="Subagents running in parallel in the web UI" width="850"/>
</p>

**Contents:** [Key features](#key-features) | [Architecture](#system-architecture) | [How it works](#how-it-works) | [Dynamic subagents](#dynamic-subagent-generation) | [Recovery](#recovery-and-execution-management) | [Web interface](#interactive-web-interface) | [Getting started](#getting-started) | [Testing](#testing) | [Demonstration](#real-world-demonstration-a-course-website)

## Key features

- **Dynamic agent generation:** creates subagents at runtime, each with its own role, system prompt, tools and model.
- **DAG planning:** breaks a request into tasks and determines their dependencies.
- **Parallel execution:** runs independent tasks at the same time.
- **Human in the loop:** you inspect, approve, change or cancel the plan before any code is written.
- **Multi-level review:** critics evaluate the plan, sensitive code and the generated tests.
- **Self-recovery:** retries failed tasks, identifies blockers and repairs the plan while keeping completed work.
- **Persistent execution:** saves checkpoints, so a run can pause and continue later.
- **Multi-provider LLM support:** Gemini, OpenRouter, Groq, OpenAI and Ollama, with automatic fallback.
- **Web interface:** live DAG, activity log and file viewer, in English and Arabic.
- **Terminal interface:** the same agent from the command line.

## System architecture

```mermaid
flowchart TD
    start([Your request]) --> planner[planner]
    planner --> plan_critic[plan_critic]
    plan_critic -- "needs a fix (max 2)" --> planner
    plan_critic -- ok --> approve{{approve: you decide}}
    approve -- change --> planner
    approve -- cancel --> stop([End])
    approve -- yes --> scheduler[scheduler]
    scheduler -- "one Send per ready task" --> worker[["worker × N, in parallel"]]
    worker --> scheduler
    scheduler -- "all tasks done" --> verify[verify]
    scheduler -- "a task failed" --> repair[repair]
    verify -- problem --> repair
    repair -- "new tasks (max 2 repairs)" --> scheduler
    repair -- "gave up" --> stop
    verify -- ok --> done([Working code])
```

| Component | Technology | Responsibility |
|---|---|---|
| **Orchestrator** | LangGraph `StateGraph` | Controls the workflow, shared state, checkpoints and user approval |
| **Planner** | LLM | Analyzes the request, writes the DAG and the subagent specifications |
| **DAG validator** | Python `graphlib` | Validates dependencies, detects cycles, checks task and file constraints |
| **Plan critic** | LLM | Reviews the plan and requests corrections |
| **Scheduler** | Python, LangGraph `Send` | Finds the ready tasks and starts them in parallel |
| **Dynamic workers** | LangChain `create_agent` | Execute the tasks with task-specific tools and context |
| **Code and test critic** | LLM | Reviews sensitive code and the quality of generated tests |
| **Verifier** | pytest, page checks, LLM | Runs the tests, requests the pages of the generated Flask app, reviews the result |
| **Model manager** | Multiple LLM providers | Handles model order, rate limits and fallback |
| **Persistence** | SQLite checkpoints | Preserves the workflow state for recovery |
| **Web interface** | Flask, JavaScript, SVG | Plan approval, visualization and monitoring |

### Multi-agent orchestration patterns

| Pattern | Implementation |
|---|---|
| Dynamic delegation | A specialized agent is generated for each task |
| Parallel fan-out | LangGraph `Send` starts all ready tasks |
| Critic-revision loop | Critics review plans and outputs, with a fixed maximum of corrections |
| Shared blackboard | Completed workers publish notes for dependent tasks |
| Human in the loop | LangGraph `interrupt` waits for the user's decision |
| Checkpoint-based recovery | The saved state supports pause and continue |

## How it works

The sequence below is the built-in demo. It includes a planned bug, to show how the agent repairs its own plan.

```mermaid
sequenceDiagram
    actor You
    participant P as Planner
    participant C as Critic
    participant S as Scheduler
    participant W1 as Worker T1
    participant W2 as Worker T2
    participant W3 as Worker T3
    participant V as Verifier

    You->>P: Build a to-do app with tests
    P->>C: DAG and subagent specs
    C-->>P: T3 must also test toggling twice
    P->>C: Corrected plan
    C-->>You: Plan, assumptions and questions
    You->>S: Approve
    S->>W1: API (no dependencies)
    W1-->>S: Note: routes and functions
    par T2 and T3 depend only on T1
        S->>W2: Web page + notes
        W2-->>S: Done
    and
        S->>W3: Tests + notes
        W3-->>S: The tests found a bug in app.py
    end
    S->>P: T3 failed, repair the plan
    P->>S: New tasks: T4 fixes the bug, T5 tests again
    S->>V: All tasks are done
    V->>V: Run tests, open the pages, review the files
    V-->>You: Working code
```

1. **Request analysis and planning.** The planner splits the request into tasks with dependencies, files and subagent configurations. It also lists its assumptions and questions.
2. **Plan validation and review.** The validator checks the structure of the graph, and the plan critic can ask for corrections.
3. **Human approval.** You approve, change or cancel the plan. No code is written before approval.
4. **Agent creation and execution.** Each task gets its own subagent. A task starts when its dependencies are complete, and independent tasks run together.
5. **Verification and repair.** The system runs the tests, checks the pages of the application and reviews the files. If something fails, it adds corrective tasks and keeps the completed ones.

### Inside a worker

```mermaid
flowchart LR
    spec([Subagent spec]) --> build["build: agent + tools"]
    build --> check["check: files, syntax, tests"]
    check -- problem --> build
    check -- "sensitive code or tests" --> critic[critic]
    check -- ok --> note([Note on the shared board])
    critic -- fix --> build
    critic -- ok --> note
    check -- "BLOCKED, or out of attempts" --> planner([Back to the planner])
```

## Dynamic subagent generation

Subagents are not predefined roles. The planner writes a specification for every task at runtime:

```json
{
  "id": "T4",
  "title": "Fix toggle",
  "deps": ["T1"],
  "files": ["app.py"],
  "review": true,
  "prompt": "In app.py, toggle must flip done, not always set it to True.",
  "subagent": {
    "name": "bugfix-worker",
    "system_prompt": "You are a debugging specialist. Make the smallest correct fix.",
    "tools": ["read_file", "write_file"],
    "model": "smart-model"
  }
}
```

It can start from a template (backend, frontend, authentication or testing) or invent an entirely new agent, as in this example.

### Controlled parallel execution

- A task starts only after its dependencies are complete.
- Independent tasks run at the same time.
- Workers receive the notes of completed tasks.
- Each worker can write only its own files, so parallel workers do not overwrite each other.

## Recovery and execution management

| Capability | Behavior |
|---|---|
| Automatic retry | Runs a failed task again with its error, up to 2 more times |
| Blocker detection | A worker that needs a change in another file reports it to the planner |
| Plan repair | The planner replaces unfinished tasks, up to 2 repairs |
| Completed work | Finished tasks are kept during a repair |
| Final verification | Problems become new corrective tasks |
| Model fallback | Moves to the next model at a limit or an error |
| Pause and continue | Saves the progress, so a stopped run can continue later |

## Interactive web interface

- Submit a request and see the generated DAG.
- Inspect every task, its subagent, and the planner's assumptions.
- Approve or change the plan.
- Follow the status of each task live, and pause or continue the run.
- Open the generated files, and request changes to a finished project.

| Planning and approval | Execution result |
|---|---|
| ![Plan waiting for approval](docs/images/plan.png) | ![Finished run](docs/images/done.png) |

## Technology stack

| Category | Technologies |
|---|---|
| Language | Python |
| Agent frameworks | LangGraph, LangChain |
| LLM providers | Gemini, OpenRouter, Groq, OpenAI, Ollama |
| Graph validation | Python `graphlib` |
| Backend | Flask |
| Frontend | HTML, CSS, JavaScript, SVG |
| Persistence | SQLite |
| Testing | pytest |

## Project structure

```text
.
├── ui.py                       # Web server for the UI
├── main.py                     # Terminal version
├── request.md                  # Default request for the terminal
├── models.env                  # Order of the models (no secrets)
├── .env.example                # Template for the API keys
├── requirements.txt
├── DESIGN.md                   # Design decisions and their reasons
├── dag_agent/
│   ├── graph.py                # Main graph: plan, approve, schedule, verify, repair
│   ├── worker.py               # Worker subgraph: build, check, critic
│   ├── agents.py               # Planner, critics and verifier, with their prompts
│   ├── models.py               # Task and subagent spec, DAG validation
│   ├── templates.json          # Starting points for subagents
│   ├── templates.py            # Loads and checks the templates
│   ├── tools.py                # File and test tools, limited to one workspace
│   ├── smoke.py                # Opens the pages of a generated Flask app
│   ├── llm.py                  # Providers, limits and model fallback
│   ├── runner.py               # Starts, pauses and continues runs
│   ├── trace.py                # Event log of every run
│   └── demo.py                 # Scripted model answers for the demo
├── ui/
│   ├── index.html
│   ├── style.css
│   └── app.js                  # Live SVG drawing of the DAG
├── tests/
│   ├── test_agent.py           # Graph, workers, recovery, models
│   └── test_ui.py              # Web server
├── examples/
│   ├── nti-site/               # A website built with the agent
│   ├── requests/               # Requests used for that website
│   └── example_trace.md        # Full history of one demo run
└── docs/images/
```

The design decisions and their reasons are in [DESIGN.md](DESIGN.md).

## Getting started

You need Python 3.10 or newer. The demo works without an API key. Your own requests need at least one.

### Installation

```bash
git clone https://github.com/Ganna-Eslam/dag-coding-agent.git
cd dag-coding-agent
pip install -r requirements.txt
```

### Configuration

```bash
cp .env.example .env
```

Add one or more keys to `.env`. Git ignores this file, so your keys stay on your computer.

| Variable | Provider |
|---|---|
| `GEMINI_API_KEY` | [Google AI Studio](https://aistudio.google.com/apikey) |
| `OPENROUTER_API_KEY` | [OpenRouter](https://openrouter.ai/settings/keys) |
| `GROQ_API_KEY` | [Groq](https://console.groq.com/keys) |
| `OPENAI_API_KEY` | [OpenAI](https://platform.openai.com/api-keys) |

`models.env` holds two model lists, tried in order: `SMART_MODELS` for planning, reviews and complex tasks, and `FAST_MODELS` for simpler ones. A provider without a key is skipped.

### Web interface

```bash
python ui.py
```

Open http://127.0.0.1:7860, then click **Try the demo**, or write your request and click **Make a plan**. Review the plan and click **Start coding**.

### Terminal

```bash
python main.py "Build a command-line expense tracker with CSV export and tests"
```

| Command | Description |
|---|---|
| `python main.py` | Builds what `request.md` describes |
| `python main.py --demo` | Runs the built-in demo |
| `python main.py --continue` | Continues the last run |
| `python main.py --change "make the buttons green"` | Changes the last project |
| `python main.py --project folder --file request.md` | Works on a copy of an existing project |

> [!NOTE]
> The agent runs the code it generates on your computer. For full isolation, run it in Docker or a virtual machine.

### Built-in demo

The demo uses scripted model responses, so it needs no API key. The graph, the file operations and the tests are real.

## Testing

```bash
python -m pytest tests
```

The tests need no API key. They cover:

- DAG validation, dependencies and plan correction
- Approval before any code is written
- Parallel execution of independent tasks
- Retries, blocked tasks and plan repair
- Code review and test quality checks
- File access limits and workspace isolation
- Shared notes between dependent tasks
- Model fallback, pause and continue
- Changes to an existing project
- The web interface, from request to result

## Real-world demonstration: a course website

I used DAG Coding Agent, with free models only, to develop an Arabic course website with registration, login, course enrollment and automated tests. The agent planned the work, assigned the subagents and coordinated the implementation. I then reviewed the result and refined it by hand.

<p align="center">
  <img src="docs/images/site.png" alt="Arabic course website" width="850"/>
</p>

Explore the project in [`examples/nti-site`](examples/nti-site). It is a training project, not the official website of the National Telecommunication Institute.

## Engineering highlights

1. **Planning before execution.** Dependencies and requirements are settled before any file changes.
2. **Dynamic agents.** Every task gets a configuration that fits it.
3. **Deterministic scheduling.** The LLM plans, and Python code enforces the order.
4. **Parallelism with file ownership.** Several workers build one project without conflicts.
5. **Independent verification.** The agent checks the pages of a generated Flask app itself, separately from the tests its workers wrote.
6. **Recovery without restarting.** Completed tasks are kept, and only unfinished work is planned again.
7. **Observable execution.** The live DAG and the log show every decision.

## Future work

- Run the generated code in a Docker sandbox
- Automated tests for languages other than Python
- Support for larger existing projects

---

[Ganna Eslam](https://github.com/Ganna-Eslam)
