"""The web UI: python ui.py, then open http://127.0.0.1:7860

It runs only on this computer. The agent executes generated code, so never expose it to a network.
"""
import argparse
import json
import re
import threading
import webbrowser
from pathlib import Path

from flask import Flask, abort, jsonify, request, send_from_directory

from dag_agent.runner import CannotStart, execute, new_run_dir, saved_runs

RUNS = Path("runs")
app = Flask(__name__, static_folder=None)


class Job:
    """The one run that is active now, in a background thread."""

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.thread: threading.Thread | None = None
        self.run_id = ""
        self.trace = None
        self.plan: dict | None = None  # waiting for the user's approval
        self.answer = None
        self.answered = threading.Event()
        self.error = ""

    @property
    def active(self) -> bool:
        return self.thread is not None and self.thread.is_alive()

    def ask_user(self, plan: dict):
        self.answered.clear()
        self.plan = plan
        self.answered.wait()
        self.plan = None
        if self.answer == "stop":
            raise KeyboardInterrupt
        return self.answer["value"]

    def start(self, run_dir: Path, **options) -> str:
        with self.lock:
            if self.active:
                raise CannotStart("Another run is active. Pause it or wait for it to finish.")
            self.run_id, self.trace, self.plan, self.error = run_dir.name, None, None, ""
            self.thread = threading.Thread(target=self._work, args=(run_dir, options), daemon=True)
            self.thread.start()
        return run_dir.name

    def _work(self, run_dir: Path, options: dict) -> None:
        try:
            execute(run_dir, self.ask_user, on_trace=lambda t: setattr(self, "trace", t), **options)
        except (SystemExit, Exception) as e:  # for example a missing API key
            self.error = str(e)

    def stop(self) -> None:
        if self.trace:
            self.trace.stopping = True
        if self.plan:
            self.answer = "stop"
            self.answered.set()


job = Job()


@app.before_request
def only_this_computer():
    # Other web pages must not be able to use this server through the user's browser.
    if request.host.rsplit(":", 1)[0] not in ("127.0.0.1", "localhost"):
        abort(403)
    if request.method == "POST" and not (request.is_json and request.headers.get("X-Agent-UI") == "1"):
        abort(403)


@app.errorhandler(CannotStart)
def cannot_start(e):
    return jsonify(error=str(e)), 409


def run_folder(run_id: str) -> Path:
    folder = RUNS / run_id
    if not re.fullmatch(r"[\w-]+", run_id) or not folder.is_dir():
        abort(404)
    return folder


def read_events(folder: Path) -> list[dict]:
    try:
        lines = (folder / "trace.jsonl").read_text(encoding="utf-8").splitlines()
    except FileNotFoundError:
        return []
    events = []
    for line in lines:
        try:
            events.append(json.loads(line))
        except ValueError:
            break  # the last line is still being written
    return events


def status_of(run_id: str, events: list[dict]) -> str:
    if job.active and job.run_id == run_id:
        return "approval" if job.plan else "running"
    for e in reversed(events):
        if e["event"] == "finished":
            return e["status"]
        if e["event"] == "verify":  # runs made before the "finished" event existed
            return "success" if e["ok"] else "failed"
    return "paused"


def body() -> dict:
    data = request.get_json(silent=True)
    return data if isinstance(data, dict) else {}


@app.get("/")
def index():
    return send_from_directory(Path(__file__).with_name("ui"), "index.html")


@app.get("/ui/<path:name>")
def assets(name):
    return send_from_directory(Path(__file__).with_name("ui"), name)


@app.get("/api/runs")
def runs():
    result = []
    for folder in saved_runs(RUNS)[:50]:
        events = read_events(folder)
        text = events[0].get("text", "") if events else ""
        result.append({"id": folder.name, "title": " ".join(text.split())[:90], "status": status_of(folder.name, events)})
    return jsonify(runs=result, active=job.run_id if job.active else "")


@app.get("/api/runs/<run_id>")
def run_state(run_id):
    if run_id == job.run_id and job.error and not (RUNS / run_id / "trace.jsonl").exists():
        return jsonify(id=run_id, status="error", error=job.error, events=[], total=0, files=[], plan=None)
    if run_id == job.run_id and job.active and not (RUNS / run_id).is_dir():
        return jsonify(id=run_id, status="running", error="", events=[], total=0, files=[], plan=None)
    folder = run_folder(run_id)
    events = read_events(folder)
    after = request.args.get("after", 0, type=int)
    workspace = folder / "workspace"
    files = sorted(
        p.relative_to(workspace).as_posix() for p in workspace.rglob("*")
        if p.is_file() and "__pycache__" not in p.parts
    ) if workspace.is_dir() else []
    mine = job.active and job.run_id == run_id
    return jsonify(id=run_id, status=status_of(run_id, events), error=job.error if run_id == job.run_id else "",
                   events=events[after:], total=len(events), files=files, folder=str(workspace.resolve()),
                   plan=job.plan if mine else None)


@app.get("/api/runs/<run_id>/file")
def file_content(run_id):
    root = (run_folder(run_id) / "workspace").resolve()
    path = (root / request.args.get("path", "")).resolve()
    if not path.is_relative_to(root) or not path.is_file():
        abort(404)
    try:
        return jsonify(text=path.read_text(encoding="utf-8")[:200_000])
    except UnicodeDecodeError:
        return jsonify(text=None)


@app.post("/api/start")
def start():
    data = body()
    if data.get("demo") is True:
        return jsonify(id=job.start(new_run_dir(RUNS), demo=True))
    text, folder = str(data.get("request", "")).strip(), str(data.get("project", "")).strip().strip('"')
    if not text:
        raise CannotStart("Write what you want to build.")
    if folder and not Path(folder).is_dir():
        raise CannotStart(f"This folder does not exist: {folder}")
    return jsonify(id=job.start(new_run_dir(RUNS), request=text, project=Path(folder) if folder else None))


@app.post("/api/runs/<run_id>/continue")
def resume(run_id):
    return jsonify(id=job.start(run_folder(run_id)))


@app.post("/api/runs/<run_id>/change")
def change(run_id):
    text = str(body().get("text", "")).strip()
    if not text:
        raise CannotStart("Describe the change.")
    return jsonify(id=job.start(run_folder(run_id), change=text))


@app.post("/api/answer")
def answer():
    value = body().get("answer")
    if isinstance(value, str):
        value = value.strip()
    if not (isinstance(value, bool) or value):
        raise CannotStart("Describe the change.")
    if not job.plan:
        raise CannotStart("There is no plan waiting for approval.")
    job.answer = {"value": value}
    job.answered.set()
    return jsonify(ok=True)


@app.post("/api/stop")
def stop():
    job.stop()
    return jsonify(ok=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Web UI of the DAG coding agent.")
    parser.add_argument("--port", type=int, default=7860)
    parser.add_argument("--no-browser", action="store_true")
    options = parser.parse_args()
    address = f"http://127.0.0.1:{options.port}"
    print(f"Open {address}   (stop with Ctrl+C)")
    if not options.no_browser:
        threading.Timer(1, webbrowser.open, [address]).start()
    app.run("127.0.0.1", options.port, threaded=True)
