# Design: DAG Coding Agent

## Goal

A fixed team (`subagents=[...]`) is chosen before the task is known. Here the planner invents the team at runtime: it plans a DAG and writes a subagent spec for every task. Planning finishes, and the user approves it, before any code is written.

## The graph

Printed by LangGraph itself:

```mermaid
---
config:
  flowchart:
    curve: linear
---
graph TD;
	__start__([<p>__start__</p>]):::first
	planner(planner)
	plan_critic(plan_critic)
	approve(approve)
	scheduler(scheduler)
	worker(worker)
	verify(verify)
	repair(repair)
	__end__([<p>__end__</p>]):::last
	__start__ --> planner;
	approve -.-> __end__;
	approve -.-> planner;
	approve -.-> scheduler;
	plan_critic -.-> approve;
	plan_critic -.-> planner;
	planner --> plan_critic;
	repair -.-> __end__;
	repair -.-> scheduler;
	scheduler -.-> repair;
	scheduler -.-> verify;
	scheduler -.-> worker;
	verify -.-> __end__;
	verify -.-> repair;
	worker --> scheduler;
	classDef default fill:#f2f0ff,line-height:1.2
	classDef first fill-opacity:0
	classDef last fill:#bfb6fc
```

Each `worker` is a subgraph: `build -> check -> critic`, looping back to `build` with the error.

## Patterns used

| Pattern | Where | LangGraph mechanism |
|---|---|---|
| Delegation | Each task runs in its own context and returns one note | `create_agent` built from the spec, inside a subgraph |
| Parallel fan-out | All ready tasks run together | One `Send` per task |
| Answer revision | A critic checks the plan, and the code of sensitive tasks | Conditional edges with a cap of 2 fixes |
| Blackboard | Finished tasks publish their interfaces to later tasks | An append-only list in the graph state |
| Human approval | The user accepts, changes or cancels the plan | `interrupt()` and `Command(resume=...)` |

Not used: a pipeline (the DAG already gives order), a router (it picks one lane; we need several workers), a hierarchy (an extra layer this size does not need), and judge, debate or voting (more calls, while tests judge code better).

## Execution rules

- **deps**: a task starts only after all its dependencies finish.
- **parallel**: ready tasks run at the same time. LangGraph works in steps, so the next group starts when the whole current group has finished.
- **blocked**: a worker that finds the problem in a file it does not own replies `BLOCKED` with the fix. The task goes straight back to the planner, without useless retries.
- **recover**: a rejected task is retried with its error, up to 2 fixes. If it still fails, the planner replaces the unfinished part of the DAG and finished tasks are kept. After 2 repairs the run stops and reports the problem. Repairs do not ask for approval again.

- **model fallback**: `fast-model` and `smart-model` are each an ordered list of real models. A model that reaches a limit rests, and the next one answers the same request.
- **pause and continue**: the state is saved after every step (`SqliteSaver`). When no model can answer, for example at a daily limit, the run pauses and `--continue` carries on without repeating finished tasks.

- **change**: `--change` sends a request to the planner on a paused or finished run. The planner writes a new DAG for it, and the user approves it first.

## Decisions

1. **The scheduler is code, not an LLM.** Ordering must be right every time, and code costs no tokens.
2. **Every task owns its files.** Parallel tasks may not share a file, so merging needs no conflict resolution. The verify step checks that the parts fit together.
3. **"Done" is checked.** Files must exist, Python must compile, and tests must pass before a note reaches the board.
   For a Flask app the agent also opens the pages itself, in a copy without the test files. We added this after a test worker made failing tests pass by registering a missing route inside the test file. A test critic now also rejects tests that hide problems.
4. **The critic is a gate.** Sensitive code that the critic never approves is not shipped.
5. **Templates are a starting point.** The planner writes a spec for every task; a template supplies a proven base prompt, tools and model. With no good match, it invents the whole spec.

## Limits

- Generated tests run on the host machine. This is not a full sandbox.
- `--project` gives the planner at most 120,000 characters of the existing code, so it suits small projects.
- Automated tests cover Python only. Other languages get only the LLM review.
- After a pause, a task that was interrupted halfway starts again from its beginning.
