"""Records every event: live on the console, trace.jsonl, and a readable trace.md."""
import json
import threading
import time
from pathlib import Path

from .models import Task


class Trace:
    def __init__(self, folder: Path, quiet: bool = False) -> None:
        folder.mkdir(parents=True, exist_ok=True)
        self.folder, self.quiet = folder, quiet
        self.start = time.perf_counter()
        self.lock = threading.Lock()
        self.stopping = False  # set by the UI; workers then stop at their next step
        self.events: list[dict] = []
        self.plans: list[list[Task]] = []
        log = folder / "trace.jsonl"
        if log.exists():  # a continued run adds to its old trace
            self.events = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]
            self.plans = [[Task.from_dict(t) for t in e["tasks"]] for e in self.events if e["event"] == "plan"]
            if self.events:
                self.start -= self.events[-1]["t"]

    def log(self, event: str, **data) -> None:
        with self.lock:
            entry = {"t": round(time.perf_counter() - self.start, 2), "event": event, **data}
            self.events.append(entry)
            with open(self.folder / "trace.jsonl", "a", encoding="utf-8") as f:
                f.write(json.dumps(entry, ensure_ascii=False) + "\n")
            if not self.quiet:
                line = f"[{entry['t']:7.2f}s] {event:<13} {self._detail(entry)}"
                print(line, flush=True)

    def plan(self, tasks: list[Task]) -> None:
        self.plans.append(tasks)
        self.log("plan", tasks=[t.to_dict() for t in tasks])

    @staticmethod
    def _detail(e: dict) -> str:
        if e["event"] == "plan":
            return "; ".join(
                f"{t['id']}={t['subagent']['name']} ({t['subagent']['source']}) after {','.join(t['deps']) or 'nothing'}" for t in e["tasks"]
            )
        text = " | ".join(str(v) for k, v in e.items() if k not in ("t", "event") and v != "")
        return " ".join(text.split())[:150]

    def write_markdown(self, ok: bool, message: str, graph: str) -> Path:
        out = [f"# Run trace: {'SUCCESS' if ok else 'FAILED'}", "", message, "",
               "## The LangGraph graph", "", "```mermaid", graph.strip(), "```", ""]
        for i, tasks in enumerate(self.plans):
            out += [f"## {f'Plan version {i + 1}'}", "", "```mermaid", "graph LR"]
            for t in tasks:
                out.append(f'  {t.id}["{t.id}: {t.subagent.name}"]')
                out += [f"  {d} --> {t.id}" for d in t.deps]
            out += ["```", ""]
            for t in tasks:
                out += [f"**{t.id}: {t.title}**", "", "```json",
                        json.dumps({**t.to_dict()["subagent"], "deps": t.deps, "files": t.files, "review": t.review},
                                   indent=2, ensure_ascii=False), "```", ""]
        out += ["## Execution order", "", "| Time (s) | Event | Detail |", "|---|---|---|"]
        out += [f"| {e['t']} | {e['event']} | {self._detail(e).replace('|', '/')} |" for e in self.events]
        path = self.folder / "trace.md"
        path.write_text("\n".join(out) + "\n", encoding="utf-8")
        return path
