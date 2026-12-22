import json
import threading

import httpx
import openai
import pytest
from langchain_core.messages import AIMessage
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.checkpoint.sqlite import SqliteSaver

from dag_agent.agents import Planner, _verdict
from dag_agent.demo import DEMO_REQUEST, PLAN, ScriptedModel, demo_models
from dag_agent.graph import ask_for_change, build_graph, run
from dag_agent.llm import AllModelsStopped, ModelChain, error_code, load_models, per_minute, plain_history
from dag_agent.models import PlanError, as_planner_wrote, parse_plan
from dag_agent.templates import load_templates
from dag_agent.tools import Toolbox, Workspace
from dag_agent.trace import Trace


def plan(*tasks, **extra):
    """tasks: (id, deps, files)"""
    return json.dumps({"tasks": [
        {"id": i, "title": i, "deps": d, "files": f, "prompt": "p", **extra,
         "subagent": {"name": i, "system_prompt": "s", "tools": ["write_file"], "model": "fast-model"}}
        for i, d, f in tasks]})


@pytest.mark.parametrize("text, message", [
    (plan(("A", ["B"], []), ("B", ["A"], [])), "cycle"),
    (plan(("A", ["Z"], [])), "unknown tasks"),
    (plan(("A", [], []), ("A", [], [])), "Duplicate"),
    (plan(("A", [], ["x.py"]), ("B", [], ["x.py"])), "parallel"),
    ('{"tasks": []}', "no tasks"),
    ("sorry, I can't", "No JSON"),
])
def test_bad_plans_are_rejected(text, message):
    with pytest.raises(PlanError, match=message):
        parse_plan(text)


def test_same_file_is_fine_when_tasks_are_ordered():
    parse_plan(plan(("A", [], ["x.py"]), ("B", ["A"], []), ("C", ["B"], ["x.py"])))


def spec(**subagent):
    task = {"id": "A", "title": "A", "prompt": "p", "subagent": subagent}
    return parse_plan(json.dumps({"tasks": [task]}), templates=load_templates()).tasks[0].subagent


def test_template_becomes_a_spec_for_this_task():
    s = spec(template="backend-worker", name="orders-api", system_prompt="Know about orders.", model="smart-model")
    base = load_templates()["backend-worker"]
    assert s.name == "orders-api" and s.model == "smart-model" and s.tools == base["tools"]
    assert s.system_prompt.startswith(base["system_prompt"]) and s.system_prompt.endswith("Know about orders.")
    assert s.source == "template: backend-worker"


def test_spec_can_be_invented_but_must_be_complete():
    assert spec(name="sql", system_prompt="s", tools=["read_file"], model="fast-model").source == "invented"
    with pytest.raises(PlanError, match="tools"):
        spec(name="sql", system_prompt="s")
    with pytest.raises(PlanError, match="backend-worker"):
        spec(template="ghost", name="x", system_prompt="s")


@pytest.mark.parametrize("answer, approved", [
    ("OK", True), ("**OK.**", True), ("ok", True), ("OK, but add CSRF checks", False), ("", False)])
def test_critic_verdict(answer, approved):
    assert (_verdict(answer) == "") is approved


def test_planner_gets_its_error_back_and_corrects_it(tmp_path):
    class Fake:
        answers = ["<think>{hm}</think>not json", "```json\n" + json.dumps(PLAN) + "\n```"]

        def invoke(self, messages):
            return AIMessage(self.answers.pop(0))

    result = Planner(Fake(), Trace(tmp_path, quiet=True), load_templates()).create("x")
    assert [t.id for t in result.tasks] == ["T1", "T2", "T3"]


def test_worker_is_confined(tmp_path):
    box = Toolbox(Workspace(tmp_path / "ws"), ["write_file", "read_file"], ["mine.py"])
    assert [t.name for t in box.as_langchain_tools()] == ["write_file", "read_file", "edit_file"]
    assert box.call("write_file", {"path": "mine.py", "content": "x = 1"}).startswith("Wrote")
    assert "do not own" in box.call("write_file", {"path": "other.py", "content": ""})
    assert "outside" in box.call("write_file", {"path": "../evil.py", "content": ""})
    assert "outside" in box.call("read_file", {"path": "/etc/passwd"})
    assert "do not have" in box.call("run_tests", {})


def test_generated_code_cannot_see_api_keys(tmp_path, monkeypatch):
    monkeypatch.setenv("LLM_API_KEY", "hidden")
    (tmp_path / "test_env.py").write_text("import os\ndef test(): assert 'LLM_API_KEY' not in os.environ\n")
    assert Workspace(tmp_path).run_tests()[0]


def start(tmp_path, models, ask_user=lambda plan: True, **limits):
    trace, ws = Trace(tmp_path, quiet=True), Workspace(tmp_path / "ws")
    ok, message = run(build_graph(models, trace, ws, **limits), DEMO_REQUEST, ask_user)
    return ok, message, trace, ws


def test_full_run(tmp_path):
    ok, message, trace, _ = start(tmp_path, demo_models(0.05), max_fixes=1)
    assert ok, message

    def when(event, task):
        return next(i for i, e in enumerate(trace.events) if e["event"] == event and e.get("task") == task)

    def count(event, task=None):
        return sum(e["event"] == event and (task is None or e.get("task") == task) for e in trace.events)

    assert count("plan_critic") == 2  # one fix, then OK
    assert when("task_done", "T1") < min(when("task_start", "T2"), when("task_start", "T3"))  # deps
    assert when("task_start", "T3") < when("task_done", "T2")  # parallel
    assert count("task_rejected", "T3") == 2 and count("repair") == 1  # retry, then repair
    assert count("code_critic", "T4") == 1  # only the sensitive task is reviewed
    assert when("task_done", "T4") < when("task_start", "T5")


def test_nothing_is_written_before_approval(tmp_path):
    seen = []

    def user(plan):
        seen.append((plan, list((tmp_path / "ws").iterdir())))
        return "Please use blue" if len(seen) == 1 else False

    ok, message, trace, _ = start(tmp_path, demo_models(0), user)
    assert not ok and "Cancelled" in message
    assert len(seen) == 2 and all(files == [] for _, files in seen)
    assert not any(e["event"] == "task_start" for e in trace.events)


def test_later_tasks_read_the_shared_board(tmp_path):
    prompts = []

    class Spy(ScriptedModel):
        def _answer(self, messages):
            if "TASK_ID: T5" in messages[1].text:
                prompts.append(messages[1].text)
            return super()._answer(messages)

    m = Spy(delay=0)
    assert start(tmp_path, {"fast-model": m, "smart-model": m}, max_fixes=1)[0]
    assert "[T1 todo-api-worker]" in prompts[0] and "[T2 todo-page-worker]" in prompts[0]


class Lazy(ScriptedModel):
    """Claims success without writing the file; its critic never approves."""
    write: bool = False

    def _answer(self, messages):
        system = messages[0].text
        if system.startswith("You are the PLANNER"):
            return AIMessage(plan(("A", [], ["a.py"]), review=True))
        if system.startswith("You are the PLAN CRITIC"):
            return AIMessage("OK")
        if system.startswith("You are the CODE CRITIC"):
            return AIMessage("Hash the password.")
        if self.write and len(messages) == 2:
            return AIMessage("", tool_calls=[{"id": "1", "name": "write_file", "args": {"path": "a.py", "content": ""}}])
        return AIMessage("done!")


@pytest.mark.parametrize("write, reason", [(False, "never written"), (True, "Hash the password")])
def test_gives_up_instead_of_looping_or_shipping(tmp_path, write, reason):
    m = Lazy(delay=0, write=write)
    ok, message, trace, _ = start(tmp_path, {"fast-model": m, "smart-model": m})
    assert not ok and reason in message
    assert sum(e["event"] == "task_start" for e in trace.events) == 9  # 3 attempts x (1 plan + 2 repairs)


def http_error(code, text="limit"):
    response = httpx.Response(code, request=httpx.Request("POST", "http://test"))
    return openai.APIStatusError(text, response=response, body=None)


class Broken(ScriptedModel):
    error: object = None
    calls: list = []

    def _answer(self, messages):
        self.calls.append(1)
        raise self.error


def chain(*models):
    return ModelChain.model_construct(names=[f"m{i}" for i in range(len(models))], models=list(models),
                                      on_event=None, resting={}, failures={}, lock=threading.Lock())


def test_next_model_takes_over_and_the_first_one_rests(tmp_path):
    first = Broken(delay=0, error=http_error(429, "free-models-per-day"), calls=[])
    models = {"fast-model": chain(first, ScriptedModel(delay=0)), "smart-model": ScriptedModel(delay=0)}
    ok, message, _, _ = start(tmp_path, models, max_fixes=1)
    assert ok, message
    assert len(first.calls) == 1  # not asked again on every call


def test_a_request_that_is_too_long_only_skips_that_request():
    first = Broken(delay=0, error=http_error(413), calls=[])
    c = chain(first, Lazy(delay=0))
    c.invoke("hi"), c.invoke("hi")
    assert len(first.calls) == 2


def test_error_inside_a_normal_reply_and_no_model_left():
    with pytest.raises(AllModelsStopped, match="m1: 402"):
        chain(Broken(delay=0, error=ValueError({"code": 429, "message": "per day"}), calls=[]),
              Broken(delay=0, error=http_error(402), calls=[])).invoke("hi")


def test_waits_for_a_busy_model_instead_of_stopping(monkeypatch):
    monkeypatch.setattr("dag_agent.llm.FIRST_REST", 0.1)

    class Busy(Lazy):
        calls: list = []

        def _answer(self, messages):
            self.calls.append(1)
            if len(self.calls) < 3:
                raise http_error(503, "overloaded")
            return AIMessage("here")

    busy = Busy(delay=0, calls=[])
    daily = Broken(delay=0, error=http_error(429, "per day"), calls=[])
    too_long = Broken(delay=0, error=http_error(413), calls=[])
    assert chain(busy, daily, too_long).invoke("hi").text == "here"
    assert len(busy.calls) == 3 and len(daily.calls) == 1 and len(too_long.calls) == 1


def test_waiting_has_an_end(monkeypatch):
    monkeypatch.setattr("dag_agent.llm.FIRST_REST", 0.1)
    monkeypatch.setattr("dag_agent.llm.MAX_WAIT", 0.5)
    with pytest.raises(AllModelsStopped, match="503"):
        chain(Broken(delay=0, error=http_error(503), calls=[])).invoke("hi")


def test_providers_without_a_key_are_skipped(monkeypatch):
    for key in ("OPENAI_API_KEY", "GROQ_API_KEY", "GEMINI_API_KEY"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("OPENROUTER_API_KEY", "x")
    monkeypatch.setenv("FAST_MODELS", "groq:a, openrouter:nvidia/b:free")
    monkeypatch.setenv("SMART_MODELS", "openrouter:c")
    models = load_models()
    assert models["fast-model"].names == ["openrouter:nvidia/b:free"]
    assert models["fast-model"].models[0].model_name == "nvidia/b:free"
    monkeypatch.setenv("SMART_MODELS", "groq:a")
    with pytest.raises(SystemExit, match="SMART_MODELS"):
        load_models()


class Limited(ScriptedModel):
    """The daily limit is reached in the middle of T3."""
    def _answer(self, messages):
        if "TASK_ID: T3" in messages[1].text and len(messages) > 2:
            raise http_error(429, "free-models-per-day")
        return super()._answer(messages)


def test_pause_at_the_limit_and_continue_later(tmp_path):
    def session(model, request):
        trace = Trace(tmp_path, quiet=True)
        with SqliteSaver.from_conn_string(str(tmp_path / "c.sqlite")) as saver:
            graph = build_graph({"fast-model": model, "smart-model": model}, trace,
                                Workspace(tmp_path / "ws"), max_fixes=1, checkpointer=saver)
            return run(graph, request, lambda plan: True)

    with pytest.raises(AllModelsStopped):
        session(chain(Limited(delay=0)), DEMO_REQUEST)
    ok, message = session(ScriptedModel(delay=0), None)  # a new process, the next day
    assert ok, message
    events = Trace(tmp_path, quiet=True).events
    assert sum(e["event"] == "approved" for e in events) == 1
    assert sum(e["event"] == "task_done" and e["task"] == "T1" for e in events) == 1  # not repeated


def test_gemini_errors_and_limits_are_understood():
    from langchain_google_genai.chat_models import GoogleAuthenticationError, GoogleRateLimitError

    assert error_code(GoogleRateLimitError("quota")) == 429
    assert error_code(GoogleAuthenticationError("key")) == 401
    assert error_code(ValueError("a bug")) is None
    assert error_code(httpx.ConnectError("no internet")) == 503
    httpx2 = pytest.importorskip("httpx2")
    assert error_code(httpx2.RemoteProtocolError("disconnected")) == 503
    assert per_minute("gemini", "gemini-3.5-flash-lite") > per_minute("gemini", "gemini-3.8-flash")


def test_another_provider_can_continue_a_gemini_conversation():
    call = {"id": "1", "name": "read_file", "args": {"path": "a"}}
    m = AIMessage([{"type": "text", "text": "hi", "extras": {"signature": "s"}}], tool_calls=[call])
    fixed = plain_history([m])[0]
    assert fixed.content == "hi" and fixed.tool_calls[0]["name"] == "read_file"


def test_edit_file_and_repeated_writes(tmp_path):
    box = Toolbox(Workspace(tmp_path), ["write_file"], ["a.py"])
    box.call("write_file", {"path": "a.py", "content": "x = 1\ny = 1\n"})
    assert box.call("write_file", {"path": "a.py", "content": "x = 1\ny = 1\n"}).startswith("NO CHANGE")
    assert box.call("edit_file", {"path": "a.py", "old_text": "x = 1", "new_text": "x = 2"}) == "Edited a.py"
    assert (tmp_path / "a.py").read_text() == "x = 2\ny = 1\n"
    assert "0 times" in box.call("edit_file", {"path": "a.py", "old_text": "z", "new_text": ""})
    assert "do not own" in box.call("edit_file", {"path": "b.py", "old_text": "z", "new_text": ""})


def test_a_revision_keeps_the_template():
    task = {"id": "A", "title": "A", "prompt": "p", "subagent": {
        "template": "backend-worker", "name": "x", "system_prompt": "Only this."}}
    first = parse_plan(json.dumps({"tasks": [task]}), templates=load_templates()).tasks[0]
    shown = as_planner_wrote(first.to_dict())
    assert shown["subagent"]["template"] == "backend-worker" and shown["subagent"]["system_prompt"] == "Only this."
    assert parse_plan(json.dumps({"tasks": [shown]}), templates=load_templates()).tasks[0] == first


def test_after_a_pause_the_worker_knows_the_last_review(tmp_path):
    seen = []

    class Spy(ScriptedModel):
        def _answer(self, messages):
            if "TASK_ID: T1" in messages[1].text:
                seen.append(messages[1].text)
            return super()._answer(messages)

    trace = Trace(tmp_path, quiet=True)
    trace.log("code_critic", task="T1", verdict="Rotate the CSRF token.")
    m = Spy(delay=0)
    graph = build_graph({"fast-model": m, "smart-model": m}, trace, Workspace(tmp_path / "ws"), max_fixes=1)
    assert run(graph, DEMO_REQUEST, lambda plan: True)[0]
    assert "Rotate the CSRF token." in seen[0]


@pytest.mark.parametrize("stopped", [False, True])
def test_change_a_finished_or_paused_project(tmp_path, stopped):
    class Changer(ScriptedModel):
        def _answer(self, messages):
            if messages[1].text.startswith("REPAIR") and "make it blue" in messages[1].text:
                assert "app.py" in messages[1].text  # the planner knows the existing files
                return AIMessage(plan(("C1", ["T1"], ["blue.css"])))
            if "TASK_ID: C1" in messages[1].text and len(messages) == 2:
                return AIMessage("", tool_calls=[{"id": "1", "name": "write_file",
                                                  "args": {"path": "blue.css", "content": "a{}"}}])
            return AIMessage("done") if "TASK_ID: C1" in messages[1].text else super()._answer(messages)

    shown = []

    def user(p):
        shown.append([t["id"] for t in p["tasks"]])
        return True

    m, trace, ws = Changer(delay=0), Trace(tmp_path, quiet=True), Workspace(tmp_path / "ws")
    saver = InMemorySaver()
    first = chain(Limited(delay=0)) if stopped else m
    graph = build_graph({"fast-model": first, "smart-model": first}, trace, ws, max_fixes=1, checkpointer=saver)
    if stopped:
        with pytest.raises(AllModelsStopped):
            run(graph, DEMO_REQUEST, user)
    else:
        assert run(graph, DEMO_REQUEST, user)[0]
    graph = build_graph({"fast-model": m, "smart-model": m}, trace, ws, max_fixes=1, checkpointer=saver)
    ask_for_change(graph, "make it blue")
    ok, message = run(graph, None, user)
    assert ok, message
    assert shown[-1] == ["C1"] and "blue.css" in ws.files()
    assert sum(e["event"] == "task_done" and e["task"] == "T1" for e in trace.events) == 1


def test_start_from_a_copy_of_an_existing_project(tmp_path, monkeypatch):
    import main

    project = tmp_path / "site"
    project.mkdir()
    (project / "old.py").write_text("OLD = 1\n")
    (project / ".env").write_text("SECRET=1")
    (project / "data.db").write_text("x")
    prompts = []

    class Spy(ScriptedModel):
        def _answer(self, messages):
            if messages[0].text.startswith("You are the PLANNER"):
                prompts.append(messages[1].text)
            return super()._answer(messages)

    m = Spy(delay=0)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("dag_agent.runner.load_models", lambda on_event: {"fast-model": m, "smart-model": m})
    monkeypatch.setattr("sys.argv", ["main.py", "add a page", "--project", "site", "--yes"])
    monkeypatch.setattr("sys.stdout.reconfigure", lambda **k: None, raising=False)
    monkeypatch.setattr("sys.stderr.reconfigure", lambda **k: None, raising=False)
    assert main.main() == 0
    assert "EXISTING PROJECT" in prompts[0] and "OLD = 1" in prompts[0] and "SECRET" not in prompts[0]
    workspace = next((tmp_path / "runs").iterdir()) / "workspace"
    assert (workspace / "old.py").exists() and not (workspace / "data.db").exists()
    assert sorted(p.name for p in project.iterdir()) == [".env", "data.db", "old.py"]  # untouched


FLASK_APP = """from flask import Flask, render_template_string, url_for
app = Flask(__name__)
@app.route('/')
def index(): return render_template_string("{{ url_for('NAME') }}")
@app.route('/lang')
def set_lang(): return 'x'
"""
CHEATING_TEST = """from app import app
app.add_url_rule('/wrong', endpoint='wrong', view_func=lambda: 'x')
def test_home(): assert app.test_client().get('/').status_code == 200
"""


def test_tests_that_repair_the_app_themselves_do_not_pass(tmp_path):
    ws = Workspace(tmp_path / "ws")
    (ws.root / "test_app.py").write_text(CHEATING_TEST)
    (ws.root / "app.py").write_text(FLASK_APP.replace("NAME", "wrong"))
    passed, output = ws.run_tests()
    assert not passed and "1 passed" in output and "/ -> BuildError" in output
    (ws.root / "app.py").write_text(FLASK_APP.replace("NAME", "set_lang"))
    assert ws.run_tests()[0]


def test_blocked_worker_goes_to_the_planner_without_retries(tmp_path):
    class Blocks(ScriptedModel):
        def _answer(self, messages):
            if messages[1].text.startswith("REPAIR"):
                assert "BLOCKED: app.py toggle is wrong" in messages[1].text
            if "TASK_ID: T3" in messages[1].text and len(messages) > 6:
                return AIMessage("**BLOCKED:** app.py toggle is wrong".replace("**", ""))
            return super()._answer(messages)

    m = Blocks(delay=0)
    ok, message, trace, _ = start(tmp_path, {"fast-model": m, "smart-model": m})
    assert ok, message
    assert sum(e["event"] == "task_start" and e["task"] == "T3" for e in trace.events) == 1


class Slow(ScriptedModel):
    """Runs the tests again and again and never writes its note."""
    code: str = ""

    def _answer(self, messages):
        system, user = messages[0].text, messages[1].text
        if system.startswith("You are the PLANNER"):
            data = json.loads(plan(("A", [], ["test_a.py"])))
            data["tasks"][0]["subagent"]["tools"] = ["write_file", "run_tests"]
            return AIMessage(json.dumps(data))
        if "TASK_ID" not in user:
            return super()._answer(messages)
        first = len(messages) == 2
        args = {"path": "test_a.py", "content": self.code} if first else {}
        return AIMessage("", tool_calls=[{"id": str(len(messages)), "name": "write_file" if first else "run_tests", "args": args}])


def test_running_out_of_steps(tmp_path, monkeypatch):
    monkeypatch.setattr("dag_agent.worker.BASE_STEPS", 0)
    for name, code, good in (("a", "def test(): pass", True), ("b", "def test(): assert 1 == 2", False)):
        m = Slow(delay=0, code=code)
        ok, message, trace, _ = start(tmp_path / name, {"fast-model": m, "smart-model": m}, max_repairs=0, max_fixes=0)
        assert ok is good, message
        assert good or "assert 1 == 2" in message  # the reason is passed on, not only "out of steps"
