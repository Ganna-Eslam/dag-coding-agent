"""Runs the agent in a run folder. Both the terminal (main.py) and the web UI (ui.py) use this."""
import json
import shutil
from datetime import datetime
from pathlib import Path

from langgraph.checkpoint.sqlite import SqliteSaver

from .graph import THREAD, ask_for_change, build_graph, run
from .llm import AllModelsStopped, load_env, load_models
from .tools import Workspace
from .trace import Trace

ROOT = Path(__file__).resolve().parent.parent
NOT_COPIED = shutil.ignore_patterns("runs", ".env", ".git", ".venv", "venv", "node_modules", "__pycache__",
                                    ".pytest_cache", "*.db", "*.sqlite")


class CannotStart(ValueError):
    """The run was not started. The message tells the user why."""


def new_run_dir(runs: Path = Path("runs")) -> Path:
    name = datetime.now().strftime("%Y%m%d-%H%M%S")
    path, n = runs / name, 2
    while path.exists():
        path, n = runs / f"{name}-{n}", n + 1
    return path


def saved_runs(runs: Path = Path("runs")) -> list[Path]:
    """Every run that can be continued or changed, newest first."""
    return sorted((p.parent for p in runs.glob("*/checkpoint.sqlite")), reverse=True)


def is_demo(run_dir: Path) -> bool:
    try:
        with open(run_dir / "trace.jsonl", encoding="utf-8") as f:
            return json.loads(f.readline()).get("demo") is True
    except (OSError, ValueError):
        return False


def execute(run_dir: Path, ask_user, *, request: str | None = None, demo: bool = False, change: str = "",
            project: Path | None = None, parallel: int = 4, quiet: bool = False, on_trace=None):
    """Start a run, or continue the one in run_dir when it already exists.

    Returns (status, message, trace); status is "success", "failed" or "paused".
    """
    resume = (run_dir / "checkpoint.sqlite").exists()
    trace: Trace | None = None
    if demo or (resume and is_demo(run_dir)):
        from .demo import DEMO_REQUEST, demo_models

        demo, models, request = True, demo_models(), DEMO_REQUEST
    else:
        load_env(ROOT / "models.env")  # first, so it wins over an older .env
        load_env(ROOT / ".env")
        models = load_models(lambda event, **data: trace.log(event, **data))
    if project and not resume:  # work on a copy, so the original stays as it is
        shutil.copytree(project, run_dir / "workspace", ignore=NOT_COPIED)
    trace, ws = Trace(run_dir, quiet), Workspace(run_dir / "workspace")
    if on_trace:
        on_trace(trace)

    with SqliteSaver.from_conn_string(str(run_dir / "checkpoint.sqlite")) as checkpointer:
        graph = build_graph(models, trace, ws, max_fixes=1 if demo else 2, checkpointer=checkpointer)
        if resume:
            state = graph.get_state(THREAD)
            if change and "tasks" not in state.values:
                raise CannotStart("This run has no plan yet. Continue it first.")
            if not change and not state.next:
                raise CannotStart("This run has already ended. Start a new one, or ask for a change.")
        if change:
            ask_for_change(graph, change)
            trace.log("change", text=change)
        elif resume:
            trace.log("continued")
        else:
            trace.log("request", text=request, **({"demo": True} if demo else {}))
        try:
            ok, message = run(graph, None if resume else request, ask_user, parallel)
            status = "success" if ok else "failed"
        except (KeyboardInterrupt, EOFError):
            status, message = "paused", "Stopped by the user."
        except Exception as e:
            status, message = "paused", f"{type(e).__name__}: {e}"
            if isinstance(e, AllModelsStopped):
                message = "Stopped by the user." if trace.stopping else (
                    f"No model could answer (free limit, API key or outage).\n{e}")
        trace.log("finished", status=status, message=message)
        trace.write_markdown(status == "success", message, graph.get_graph().draw_mermaid())
    return status, message, trace
