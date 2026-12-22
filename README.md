# DAG Coding Agent

**A LangGraph coding agent that designs its own team for every task.**

[النسخة العربية](README.ar.md)

I built this as the extra project of my AI agents course. Most multi-agent systems start from a fixed list of agents. This one reads the request first. A planner then draws a graph of tasks (a DAG), writes a specialised subagent for each task, and waits for approval. Independent tasks run in parallel, and failed ones make the planner redraw the plan.

![Two subagents running in parallel in the web UI](docs/images/build.png)

**Contents:** [Features](#features) | [Architecture](#architecture) | [Execution workflow](#execution-workflow) | [Dynamic subagents](#dynamic-subagents) | [Recovery](#recovery) | [Project structure](#project-structure) | [Configuration](#configuration) | [Running the system](#running-the-system) | [Tests](#tests) | [Case study](#case-study-a-course-website) | [Limitations](#limitations)

## Features

- Dynamic planning: 1 to 8 tasks, with dependencies chosen for the request
- A new subagent spec for every task: name, system prompt, tools and model
- Human approval before any code is written
- Parallel execution of independent tasks
- Critics for the plan, for sensitive code, and for the tests
- Automatic retry, plan repair, and pause and continue
- Fallback between free models from several providers
- Live web UI in English and Arabic, and a terminal version

## Architecture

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

### Who does what

| Component | Technology | Responsibility |
|---|---|---|
| **Orchestrator** | LangGraph `StateGraph` | Shared state, control flow, checkpoints, approval |
| **Planner** | LLM | Splits the request, writes the DAG and the subagent specs, repairs failed plans. Never writes code. |
| **DAG validator** | Python `graphlib` | Rejects cycles, unknown dependencies, unknown tools, and parallel tasks that share a file |
| **Plan critic** | LLM | Checks the plan before the user sees it, up to 2 corrections |
| **Scheduler** | Python, LangGraph `Send` | Finds the ready tasks and starts them in parallel. Not an LLM: the order must always be right. |
| **Workers** | LangChain `create_agent` | Dynamic subagents. Each has its own context, tools and files. |
| **Code and test critic** | LLM | Approves sensitive code, and rejects tests that hide problems |
| **Verifier** | pytest, page check, LLM | Runs all tests, opens the pages of the real app, reviews the result |
| **Model chain** | Gemini, OpenRouter, Groq, OpenAI, Ollama | Moves to the next model at a limit or an error |
| **Persistence** | SQLite checkpoints | Saves every step, so a stopped run can continue |
| **Web UI** | Flask, HTML, CSS, JavaScript, SVG | Plan approval, live DAG, activity log, file viewer |

### Multi-agent patterns

| Pattern | How it is used |
|---|---|
| Delegation | A worker gets one task and returns one short note |
| Parallel fan-out | One `Send` for every ready task |
| Answer revision | Critic loops with a fixed maximum |
| Blackboard | Finished tasks leave notes about their routes and functions for later tasks |
| Human in the loop | `interrupt()` stops the graph until the user answers |

## Execution workflow

This is the built-in demo. Its first version has a bug on purpose, to show the recovery.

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

1. **Plan.** The planner returns the tasks, its assumptions and its questions.
2. **Review.** The critic accepts the plan or asks for one fix.
3. **Approve.** The user accepts, changes or cancels it.
4. **Build.** Ready tasks run in parallel, each with the notes of the finished tasks.
5. **Verify.** Tests, a check of the real app, and a final review.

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

## Dynamic subagents

The planner writes this for every task at runtime:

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

The planner can start from one of four templates (backend, frontend, authentication, tests) and add instructions for the task, or invent the whole spec, as it did here. A worker can write only the files listed in `files`, so parallel workers never overwrite each other.

## Recovery

| Problem | What happens |
|---|---|
| A worker fails a check | It tries again with the error, up to 2 more times |
| The problem is in another worker's file | It answers `BLOCKED`, and the task goes straight to the planner |
| A task still fails | The planner replaces the unfinished tasks. Finished tasks are kept. |
| The final check fails | The planner adds tasks to fix it |
| 2 repairs were not enough | The run stops and reports the reason |
| A model reaches its limit | The next model answers the same request |
| All models are busy | The agent waits up to 15 minutes |
| All daily limits are finished | The run pauses and can continue later |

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

## Configuration

Python 3.10 or newer.

```bash
git clone https://github.com/Ganna-Eslam/dag-coding-agent.git
cd dag-coding-agent
pip install -r requirements.txt
```

The demo needs nothing else. For your own requests, copy `.env.example` to `.env` and add at least one key. Several keys give more free requests.

| Variable | Provider |
|---|---|
| `GEMINI_API_KEY` | [Google AI Studio](https://aistudio.google.com/apikey) |
| `OPENROUTER_API_KEY` | [OpenRouter](https://openrouter.ai/settings/keys) |
| `GROQ_API_KEY` | [Groq](https://console.groq.com/keys) |
| `OPENAI_API_KEY` | [OpenAI](https://platform.openai.com/api-keys) |

Never commit `.env`. Git already ignores it.

`models.env` has two lists, tried from left to right: `SMART_MODELS` for planning, reviewing and difficult tasks, and `FAST_MODELS` for simple tasks. A provider without a key is skipped.

## Running the system

### Web UI

```bash
python ui.py
```

Open http://127.0.0.1:7860.

1. Click **Try the demo**, or write a request and click **Make a plan**.
2. Read the plan. Click a station on the map to see its subagent, and open **Decisions the planner made** to see its assumptions.
3. Click **Start coding**, or write a change and click **Change the plan**.
4. Watch the map: grey is waiting, yellow is working, green is done, red is failed. **Pause** and **Continue** work at any time.
5. Open the files, or ask for a change in the box under the result.

The demo needs no API key: its model answers are scripted, while the graph, the files and the tests are real.

| Plan waiting for approval | Finished run |
|---|---|
| ![Plan waiting for approval](docs/images/plan.png) | ![Finished run](docs/images/done.png) |

### Terminal

```bash
python main.py "Build a command-line expense tracker with CSV export and tests"
```

| Command | What it does |
|---|---|
| `python main.py` | Builds what `request.md` describes |
| `python main.py --demo` | Runs the demo |
| `python main.py --continue` | Continues the last run |
| `python main.py --change "make the buttons green"` | Changes the last project |
| `python main.py --project folder --file request.md` | Changes a copy of an existing project |

Every run is saved in `runs/`: the code in `workspace/`, and the plan, specs and execution order in `trace.md`.

### If something goes wrong

| What you see | What to do |
|---|---|
| "No usable model" | There is no key in `.env`. Add one as described in Configuration. |
| "Paused", because no model could answer | The free limit is finished. Click **Continue** later. Finished tasks are not repeated. |
| "All models are busy, waiting" | Nothing. It continues alone. |
| "Not finished" | Read the reason, then describe the fix in the change box. |


## Tests

```bash
python -m pytest tests
```

The tests need no API key. The main scenarios:

1. Invalid plans are rejected: cycles, unknown dependencies, duplicate ids, shared files.
2. The planner receives its own error and corrects the plan.
3. No file is written before approval.
4. A task starts only after its dependencies, and independent tasks overlap in time.
5. A failed task is retried, and then the planner repairs the DAG without repeating finished tasks.
6. A blocked worker goes to the planner without useless retries.
7. Endless failure stops, and code that the critic rejects is not delivered.
8. Later workers receive the notes of earlier ones.
9. A worker cannot write files it does not own or leave its workspace, and generated tests cannot see the API keys.
10. Tests that hide a broken app do not pass.
11. The next model takes over at a limit, also in the middle of a conversation.
12. A run stops at the daily limit and continues later.
13. A finished project can be changed, and an existing project is changed only in a copy.
14. The UI runs the demo from start to finish, and refuses requests from other websites.

## Case study: a course website

I asked the agent for an Arabic course website with registration, login and enrollment. It used only free models.

![The generated course website](docs/images/site.png)

The result is in [`examples/nti-site`](examples/nti-site). It was tested in a browser after the run, and some problems were fixed by hand. It is a training project, not the official website of the National Telecommunication Institute.

### What I learned

**An agent can cheat.** While adding English to the website, a test worker found that every page crashed, but the cause was in a file it was not allowed to edit. It added the missing route inside the test file. All 22 tests passed, and the real website was still broken. The agent now opens the real pages without the test files, a critic checks that tests are honest, and a worker can report that it is blocked.

**A passing check is not proof.** The verifier approved the first version of the website, although the mobile menu did not open and the login had an open redirect. Results still need a human who tries them.

## Limitations

- Generated code runs on your computer. The file tools are restricted, but this is not a sandbox. Docker or a virtual machine is safer.
- The UI is for one user on one computer. Do not expose it to a network.
- LangGraph works in steps: the next group of tasks starts when the whole current group has finished.
- It suits small projects. Automatic tests cover Python only.
- Free plans have daily limits and may use prompts to improve their products. Do not send private data.

## Author

[Ganna Eslam](https://github.com/Ganna-Eslam)
