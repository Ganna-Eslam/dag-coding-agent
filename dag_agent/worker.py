"""One dynamic subagent, as a LangGraph subgraph: build -> check -> critic -> (fix) build."""
from typing import TypedDict

from langchain.agents import create_agent
from langgraph.errors import GraphRecursionError
from langgraph.graph import END, START, StateGraph

from .agents import criticise_code
from .llm import AllModelsStopped
from .models import Task
from .tools import Toolbox, Workspace

BASE_STEPS, STEPS_PER_FILE, MAX_STEPS = 40, 8, 120  # LangGraph steps; one model turn uses 2


class WorkerState(TypedDict, total=False):
    board: list[dict]
    attempt: int
    error: str
    summary: str
    blocked: bool


def build_worker(models: dict, trace, ws: Workspace, task: Task, max_fixes: int = 2):
    """Create the subagent from the spec the planner wrote for this task."""
    spec = task.subagent

    def stop_if_asked() -> None:
        if trace.stopping:
            raise AllModelsStopped("Stopped by the user")

    def on_call(name: str, args: dict, result: str) -> None:
        stop_if_asked()
        trace.log("tool", task=task.id, agent=spec.name, tool=name, path=args.get("path", ""),
                  result=result.splitlines()[0] if result else "")

    steps = min(BASE_STEPS + STEPS_PER_FILE * len(task.files), MAX_STEPS)

    def last_rejection() -> str:
        """After a pause, go on from the last review instead of starting blind."""
        for e in reversed(trace.events):
            if e.get("task") == task.id and e["event"] in ("code_critic", "task_rejected"):
                text = e.get("verdict", e.get("error", ""))
                return "" if text == "OK" else text
        return ""

    box = Toolbox(ws, spec.tools, task.files, on_call)
    agent = create_agent(models[spec.model], box.as_langchain_tools(), system_prompt=spec.system_prompt)

    def build(state: WorkerState) -> dict:
        stop_if_asked()
        attempt = state.get("attempt", 0) + 1
        if attempt == 1:
            state = {**state, "error": last_rejection()}
        trace.log("task_start", task=task.id, agent=spec.name, model=spec.model, attempt=attempt)
        board = "\n".join(f"- [{n['task']} {n['agent']}] {n['note']}" for n in state["board"]) or "(empty)"
        content = (
            f"TASK_ID: {task.id}\nTASK: {task.title}\n\n{task.prompt}\n\n"
            f"Files you own: {', '.join(task.files) or 'none'}. You cannot write any other file, "
            "so do not create tests or helper scripts unless they are listed here.\n"
            "If the real problem is in a file you do not own, do not work around it. Stop and reply "
            "with BLOCKED: then the file, the problem and the exact fix it needs.\n\n"
            f"SHARED BOARD (notes from finished tasks):\n{board}\n\n"
            "Do the work with your tools. Then reply with a short note for the shared board: what "
            "you built and the exact interfaces it exposes (routes, functions, fields)."
        )
        if error := state.get("error"):
            content += (
                "\n\nYour files already exist from a previous attempt, which was rejected. Read them, "
                f"make only this change with edit_file, then finish:\n{error}"
            )
        elif existing := [f for f in task.files if ws.resolve(f).is_file()]:
            content += (
                f"\n\nThese files already exist: {', '.join(existing)}. Read them first: part of the work may "
                "be done already. Change only what is still needed, with edit_file."
            )
        box.last_tests = None
        try:
            out = agent.invoke({"messages": [("user", content)]}, {"recursion_limit": steps})
            summary = str(out["messages"][-1].text)
            if summary.lstrip("*# \n").upper().startswith("BLOCKED"):
                return {"attempt": attempt, "error": summary, "blocked": True}
            return {"attempt": attempt, "error": "", "summary": summary}
        except GraphRecursionError:
            if box.last_tests and box.last_tests[0]:  # the work is done, only the note is missing
                return {"attempt": attempt, "error": "", "summary": f"Finished: {task.title}"}
            tests = f" The last test run said:\n{box.last_tests[1]}" if box.last_tests else ""
            return {"attempt": attempt, "error": f"You used all your steps without finishing.{tests}"}
        except AllModelsStopped:
            raise  # pause the whole run; --continue starts this task again
        except Exception as e:  # for example the step limit: can be retried
            return {"attempt": attempt, "error": f"{type(e).__name__}: {e}"}

    def check(state: WorkerState) -> dict:
        """Never trust "done": check it."""
        error = state["error"] or find_problem(task, box, ws)
        if error:
            trace.log("task_rejected", task=task.id, agent=spec.name, attempt=state["attempt"], error=error)
        return {"error": error}

    def critic(state: WorkerState) -> dict:
        try:
            fix = criticise_code(models["smart-model"], ws, task)
        except AllModelsStopped:
            raise
        except Exception as e:
            fix = f"The critic could not run: {type(e).__name__}: {e}"
        trace.log("code_critic", task=task.id, verdict=fix or "OK")
        return {"error": fix}

    def retry_or_stop(state: WorkerState) -> str:
        return "build" if state["attempt"] <= max_fixes and not state.get("blocked") else END

    def after_check(state: WorkerState) -> str:
        if state["error"]:
            return retry_or_stop(state)
        return "critic" if task.review or "run_tests" in spec.tools else END

    def after_critic(state: WorkerState) -> str:
        return retry_or_stop(state) if state["error"] else END

    g = StateGraph(WorkerState)
    g.add_node("build", build)
    g.add_node("check", check)
    g.add_node("critic", critic)
    g.add_edge(START, "build")
    g.add_edge("build", "check")
    g.add_conditional_edges("check", after_check, ["build", "critic", END])
    g.add_conditional_edges("critic", after_critic, ["build", END])
    return g.compile(checkpointer=False)


def find_problem(task: Task, box: Toolbox, ws: Workspace) -> str:
    if missing := [f for f in task.files if not ws.resolve(f).is_file()]:
        return f"These files were never written: {missing}"
    for f in task.files:
        if f.endswith(".py"):
            try:
                compile(ws.resolve(f).read_text(encoding="utf-8"), f, "exec")
            except (SyntaxError, ValueError) as e:
                return f"{f} does not compile: {e}"
    if box.last_tests and not box.last_tests[0]:
        return f"Tests still fail:\n{box.last_tests[1]}"
    return ""
