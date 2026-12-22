"""The main LangGraph graph.

planner <-> plan_critic -> approve (you) -> scheduler -> worker x N -> scheduler ... -> verify
                                               ^------------ repair <---------------------|
"""
import operator
from typing import Annotated, TypedDict

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, Send, interrupt

from .agents import Planner, criticise_plan, show_files, verify
from .models import Plan, Task
from .templates import load_templates
from .tools import Workspace
from .worker import build_worker


def add_or_clear(old: list, new: list | None) -> list:
    return [] if new is None else old + new


class State(TypedDict, total=False):
    request: str
    plan: dict  # summary, assumptions, questions
    tasks: list[dict]  # the current DAG
    feedback: str  # what the critic or the user wants changed
    reviews: int
    repairs: int
    user_change: bool  # a change asked for later: show the new plan before working
    # Parallel workers write to these three, so each one needs a reducer.
    done: Annotated[dict, operator.or_]
    board: Annotated[list, operator.add]  # the blackboard: append only
    failures: Annotated[list, add_or_clear]
    ok: bool
    message: str


def build_graph(models: dict, trace, ws: Workspace, templates: dict | None = None,
                max_plan_fixes: int = 2, max_fixes: int = 2, max_repairs: int = 2,
                checkpointer=None):
    smart = models["smart-model"]
    planner_agent = Planner(smart, trace, load_templates() if templates is None else templates)

    def save(plan: Plan) -> dict:
        trace.plan(plan.tasks)
        return {
            "plan": {"summary": plan.summary, "assumptions": plan.assumptions, "questions": plan.questions},
            "tasks": [t.to_dict() for t in plan.tasks],
        }

    def full_plan(state: State) -> dict:
        return {**state["plan"], "tasks": state["tasks"]}

    # ---- planning -------------------------------------------------------
    def planner(state: State) -> dict:
        if state.get("feedback"):
            return save(planner_agent.revise(state["request"], full_plan(state), state["feedback"], state.get("done")))
        files = ws.files()  # not empty when the run started from an existing project
        return save(planner_agent.create(state["request"], show_files(ws, files) if files else ""))

    def plan_critic(state: State) -> dict:
        fix = criticise_plan(smart, state["request"], full_plan(state))
        trace.log("plan_critic", verdict=fix or "OK")
        return {"feedback": fix, "reviews": state.get("reviews", 0) + 1}

    def after_plan_critic(state: State) -> str:
        return "planner" if state["feedback"] and state["reviews"] <= max_plan_fixes else "approve"

    def approve(state: State) -> Command:
        """Pause the graph. Resume with True, False, or a text describing the change."""
        answer = interrupt({**full_plan(state), "open_issue": state["feedback"]})
        if answer is True:
            trace.log("approved")
            return Command(goto="scheduler", update={"feedback": ""})
        if answer is False:
            return Command(goto=END, update={"ok": False, "message": "Cancelled. The planned tasks were not started."})
        trace.log("user_change", text=answer)
        return Command(goto="planner", update={"feedback": answer, "reviews": 0})

    # ---- execution ------------------------------------------------------
    def scheduler(state: State) -> dict:
        return {}  # the decision is in dispatch(), which reads the merged state

    def dispatch(state: State):
        if state.get("failures"):
            return "repair"
        done = state.get("done", {})
        waiting = [t for t in state["tasks"] if t["id"] not in done]
        ready = [t for t in waiting if all(d in done for d in t["deps"])]
        if ready:  # one Send per task: LangGraph runs them in parallel
            return [Send("worker", {"task": t, "board": state.get("board", [])}) for t in ready]
        return "verify"

    def worker(job: dict) -> dict:
        task = Task.from_dict(job["task"])
        out = build_worker(models, trace, ws, task, max_fixes).invoke({"board": job["board"]})
        if out["error"]:
            trace.log("task_failed", task=task.id, agent=task.subagent.name)
            return {"failures": [f"{task.id} ({task.title}) failed: {out['error']}"]}
        trace.log("task_done", task=task.id, agent=task.subagent.name, note=out["summary"])
        note = {"task": task.id, "agent": task.subagent.name, "note": out["summary"]}
        return {"done": {task.id: job["task"]}, "board": [note]}

    def check_result(state: State) -> dict:
        ok, message = verify(smart, ws, state["request"])
        trace.log("verify", ok=ok, message=message)
        return {"ok": ok, "message": message, **({} if ok else {"failures": [message]})}

    def repair(state: State) -> Command:
        error, used = "\n\n".join(state["failures"]), state.get("repairs", 0)
        if used >= max_repairs:
            return Command(goto=END, update={"ok": False, "message": f"Gave up after {used} repairs:\n{error}"})
        trace.log("repair", round=used + 1)
        done = state.get("done", {})
        unfinished = [t for t in state["tasks"] if t["id"] not in done]
        plan = planner_agent.repair(state["request"], done, unfinished, error, ws.files())
        update = {**save(plan), "failures": None, "repairs": used + 1, "user_change": False, "feedback": ""}
        return Command(goto="approve" if state.get("user_change") else "scheduler", update=update)

    g = StateGraph(State)
    g.add_node("planner", planner)
    g.add_node("plan_critic", plan_critic)
    g.add_node("approve", approve, destinations=("planner", "scheduler", END))
    g.add_node("scheduler", scheduler)
    g.add_node("worker", worker)
    g.add_node("verify", check_result)
    g.add_node("repair", repair, destinations=("scheduler", "approve", END))
    g.add_edge(START, "planner")
    g.add_edge("planner", "plan_critic")
    g.add_conditional_edges("plan_critic", after_plan_critic, ["planner", "approve"])
    g.add_conditional_edges("scheduler", dispatch, ["worker", "verify", "repair"])
    g.add_edge("worker", "scheduler")
    g.add_conditional_edges("verify", lambda s: END if s["ok"] else "repair", ["repair", END])
    return g.compile(checkpointer=checkpointer or InMemorySaver())  # interrupt() needs one


THREAD = {"configurable": {"thread_id": "run"}}


def ask_for_change(graph, change: str) -> None:
    """Send a change to the planner in a paused or finished run. Continue with run(graph, None)."""
    request = graph.get_state(THREAD).values["request"]
    graph.update_state(THREAD, {"failures": None}, as_node="worker")
    graph.update_state(THREAD, {
        "failures": [f"The user asks for this change:\n{change}"],
        "request": f"{request}\n\nCHANGE REQUESTED LATER:\n{change}",
        "user_change": True,
        "repairs": -1,  # the change itself does not count as a repair
    }, as_node="worker")


def run(graph, request: str | None, ask_user, parallel: int = 4) -> tuple[bool, str]:
    """Run to the end. ask_user(plan) returns True, False, or a change request.

    request=None continues a paused run from its last checkpoint.
    """
    config = {**THREAD, "recursion_limit": 150, "max_concurrency": parallel}
    result = graph.invoke({"request": request} if request else None, config)
    while "__interrupt__" in result:
        answer = ask_user(result["__interrupt__"][0].value)
        result = graph.invoke(Command(resume=answer), config)
    return result["ok"], result["message"]
