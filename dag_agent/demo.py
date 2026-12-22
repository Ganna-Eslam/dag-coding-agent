"""Offline demo. The model's answers are SCRIPTED here; everything else is real:
the LangGraph graph, the DAG validation, the parallel workers, the files written and the tests run.

The scripted backend has a bug on purpose (done tasks can't be reopened), so you
can watch the tests catch it, the retry fail, and the planner repair the DAG.
"""
import json
import time

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatGeneration, ChatResult

DEMO_REQUEST = "Build a small to-do web app in Python: a JSON API, a web page, and tests."

APP = '''"""Tiny to-do app. Run: python app.py, then open http://localhost:8000"""
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


class TodoStore:
    def __init__(self):
        self.items = []

    def add(self, title):
        title = title.strip()
        if not title:
            raise ValueError("title is required")
        item = {"id": len(self.items) + 1, "title": title, "done": False}
        self.items.append(item)
        return item

    def toggle(self, item_id):
        for item in self.items:
            if item["id"] == item_id:
                item["done"] = __TOGGLE__
                return item
        raise KeyError(item_id)


store = TodoStore()


class Handler(BaseHTTPRequestHandler):
    def reply(self, body, status=200, kind="application/json"):
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", kind + "; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path == "/":
            self.reply(Path(__file__).with_name("index.html").read_bytes(), kind="text/html")
        elif self.path == "/api/todos":
            self.reply(store.items)
        else:
            self.reply({"error": "not found"}, 404)

    def do_POST(self):
        try:
            body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
            if self.path == "/api/todos":
                self.reply(store.add(body["title"]), 201)
            elif self.path == "/api/toggle":
                self.reply(store.toggle(body["id"]))
            else:
                self.reply({"error": "not found"}, 404)
        except (ValueError, KeyError, TypeError, AttributeError) as e:
            self.reply({"error": str(e)}, 400)


if __name__ == "__main__":
    print("Open http://localhost:8000")
    ThreadingHTTPServer(("127.0.0.1", 8000), Handler).serve_forever()
'''
BUGGY_APP = APP.replace("__TOGGLE__", "True")
FIXED_APP = APP.replace("__TOGGLE__", 'not item["done"]')

PAGE = '''<!doctype html>
<html lang="en">
<meta charset="utf-8">
<meta name="viewport" content="width=device-width">
<title>To-do</title>
<style>
  body { font: 18px system-ui; max-width: 480px; margin: 48px auto; padding: 0 16px; }
  form { display: flex; gap: 8px; }
  input { flex: 1; font: inherit; padding: 8px; }
  button { font: inherit; padding: 8px 16px; }
  ul { list-style: none; padding: 0; }
  li { padding: 12px 0; border-bottom: 1px solid #ddd; }
  label.done { text-decoration: line-through; color: #666; }
</style>
<h1>To-do</h1>
<form><input aria-label="New task" placeholder="What needs doing?" required><button>Add</button></form>
<ul></ul>
<script>
const list = document.querySelector("ul"), input = document.querySelector("form input");
const post = (url, body) => fetch(url, { method: "POST", body: JSON.stringify(body) });
async function refresh() {
  const todos = await (await fetch("/api/todos")).json();
  list.replaceChildren(...todos.map(todo => {
    const li = document.createElement("li"), label = document.createElement("label");
    const box = Object.assign(document.createElement("input"), { type: "checkbox", checked: todo.done });
    box.onchange = async () => { await post("/api/toggle", { id: todo.id }); refresh(); };
    label.className = todo.done ? "done" : "";
    label.append(box, " " + todo.title);
    li.append(label);
    return li;
  }));
}
document.querySelector("form").onsubmit = async event => {
  event.preventDefault();
  await post("/api/todos", { title: input.value });
  input.value = "";
  refresh();
};
refresh();
</script>
</html>
'''

TESTS = '''import pytest
from app import TodoStore


def test_add():
    assert TodoStore().add(" milk ") == {"id": 1, "title": "milk", "done": False}


def test_empty_title_is_rejected():
    with pytest.raises(ValueError):
        TodoStore().add("  ")


def test_toggle_twice_reopens_the_task():
    store = TodoStore()
    store.add("milk")
    assert store.toggle(1)["done"] is True
    assert store.toggle(1)["done"] is False
'''


def _task(id, title, deps, files, prompt, subagent, review=False):
    return {"id": id, "title": title, "deps": deps, "files": files, "review": review,
            "prompt": prompt, "subagent": subagent}


def _plan(test_prompt):
    return {
        "summary": "A small to-do web app: a Python JSON API, one web page, and tests.",
        "assumptions": ["No login: it is for one person", "To-dos live in memory and disappear on restart"],
        "questions": [],
        "tasks": [
            _task("T1", "To-do API", [], ["app.py"],
                  "Write app.py with TodoStore.add(title), TodoStore.toggle(item_id) and an http.server API: "
                  "GET /api/todos, POST /api/todos, POST /api/toggle. Serve index.html at /.",
                  {"template": "backend-worker", "name": "todo-api-worker",
                   "system_prompt": "You build a tiny HTTP API with http.server only, no packages."}),
            _task("T2", "Web page", ["T1"], ["index.html"],
                  "Write index.html: list, add and toggle to-dos through the API.",
                  {"template": "frontend-worker", "name": "todo-page-worker",
                   "system_prompt": "You build one single-file page that never uses innerHTML for user text."}),
            _task("T3", "Tests", ["T1"], ["test_app.py"], test_prompt,
                  {"template": "test-worker", "name": "todo-test-worker",
                   "system_prompt": "You test TodoStore directly, without starting the server."}),
        ],
    }


FIRST_PLAN = _plan("Write pytest tests for TodoStore and run them.")
PLAN = _plan("Write pytest tests for TodoStore, including toggling twice, and run them.")
REPAIR = {"summary": "Fix toggle, then test again.", "tasks": [
    _task("T4", "Fix toggle", ["T1"], ["app.py"],
          "In app.py, toggle must flip done, not always set it to True.",
          {"name": "bugfix-worker", "system_prompt": "You are a debugging specialist. Make the smallest correct fix.",
           "tools": ["read_file", "write_file"], "model": "smart-model"}, review=True),
    _task("T5", "Test again", ["T4"], ["test_app.py"],
          "Make sure test_app.py exists and that every test passes.",
          {"template": "test-worker", "name": "todo-retest-worker",
           "system_prompt": "You confirm that the toggle bug is really gone."}),
]}

TURNS = {
    "T1": [("write_file", {"path": "app.py", "content": BUGGY_APP}),
           "app.py exposes TodoStore.add/toggle, GET+POST /api/todos and POST /api/toggle."],
    "T2": [("read_file", {"path": "app.py"}), ("write_file", {"path": "index.html", "content": PAGE}),
           "index.html lists, adds and toggles to-dos through the API."],
    "T3": [("read_file", {"path": "app.py"}), ("write_file", {"path": "test_app.py", "content": TESTS}),
           ("run_tests", {}), "The tests show a bug in app.py, which I do not own."],
    "T4": [("read_file", {"path": "app.py"}), ("write_file", {"path": "app.py", "content": FIXED_APP}),
           "toggle now flips the value of done."],
    "T5": [("read_file", {"path": "test_app.py"}), ("run_tests", {}), "All tests pass."],
}


class ScriptedModel(BaseChatModel):
    delay: float = 0.3

    @property
    def _llm_type(self) -> str:
        return "scripted-demo"

    def bind_tools(self, tools, **kwargs):
        return self

    def _generate(self, messages, stop=None, run_manager=None, **kwargs) -> ChatResult:
        time.sleep(self.delay)  # makes the parallel branches visible in the trace
        return ChatResult(generations=[ChatGeneration(message=self._answer(messages))])

    def _answer(self, messages) -> AIMessage:
        system, user = messages[0].text, messages[1].text
        if system.startswith("You are the PLANNER"):
            plan = REPAIR if user.startswith("REPAIR") else PLAN if user.startswith("REVISE") else FIRST_PLAN
            return AIMessage(json.dumps(plan))
        if system.startswith("You are the PLAN CRITIC"):
            return AIMessage("OK" if "toggling twice" in user else "T3 must also test toggling the same to-do twice.")
        if system.startswith(("You are the CODE CRITIC", "You are the TEST CRITIC")):
            return AIMessage("OK")
        if system.startswith("You are the VERIFIER"):
            return AIMessage(json.dumps({
                "ok": True, "issues": [], "summary": "A to-do app with a JSON API, a web page and passing tests."}))
        task_id = user.split("TASK_ID: ", 1)[1].split("\n", 1)[0]
        step = sum(isinstance(m, AIMessage) for m in messages)
        turn = TURNS[task_id][step]
        if isinstance(turn, str):
            return AIMessage(turn)
        return AIMessage("", tool_calls=[{"id": f"{task_id}-{step}", "name": turn[0], "args": turn[1]}])


def demo_models(delay: float = 0.3) -> dict:
    model = ScriptedModel(delay=delay)
    return {"fast-model": model, "smart-model": model}
