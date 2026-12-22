"""The LLM roles that plan and judge: planner, critic, verifier."""
import json
import re

from langchain_core.messages import HumanMessage, SystemMessage

from .models import Plan, PlanError, Task, as_planner_wrote, extract_json, parse_plan
from .templates import describe
from .tools import Workspace

PLANNER_PROMPT = """You are the PLANNER of a coding agent. You do not write code.
Decide what must be built, split it into a small DAG of tasks, and write a subagent
spec for every task.

Answer with JSON only:
{"summary": "what will be built",
 "assumptions": ["each decision you made that the user did not state"],
 "questions": ["only what would really change the plan; usually empty"],
 "tasks": [{
  "id": "T1",
  "title": "short title",
  "deps": [],
  "files": ["app.py"],
  "review": false,
  "prompt": "exact instructions, including the interfaces other tasks rely on",
  "subagent": {
    "template": "backend-worker",
    "name": "todo-api-worker",
    "system_prompt": "what this specialist must know and care about for this task"
  }
}]}

Subagents:
- Start from a TEMPLATE when one fits: its prompt, tools and model are kept and your
  system_prompt is added to it. You may override "tools" and "model".
- When no template fits, leave "template" out and write "name", "system_prompt",
  "tools" and "model" yourself. Never force a poor match.
- tools: any of list_files, read_file, write_file, run_tests. Give the minimum.
- model: "fast-model" for simple work, "smart-model" for difficult work.

Tasks:
- Use 1 to 8 tasks. A small request deserves a small plan.
- Add a dependency only when a task needs another task's output, so that
  independent tasks can run in parallel.
- `files` lists every file the task may write. Tasks that can run in parallel
  must not share a file.
- When two tasks meet, write the exact shared names in both prompts. Example for Flask: the
  function name that url_for uses, the route, and the variables every template receives.
- Do not let several tasks rewrite one growing file such as app.py. Give every feature
  its own module (in Flask: one blueprint per feature), and let one task own app.py.
- "review": true for sensitive work such as authentication, permissions or payments.
- A worker sees only its own prompt and the shared board of finished tasks, so state
  function names, routes and data formats explicitly.
- If the code can be tested, include a task that writes pytest files
  (test_*.py) and runs them. Use the Python standard library unless told otherwise.
- Write summary, assumptions and questions in the language of the user's request."""

PLAN_CRITIC_PROMPT = """You are the PLAN CRITIC. Read the user's request and the plan.
Look for: a missing requirement, a missing dependency, or interfaces that do not match.
A detail that a competent developer would settle alone is not a problem.
Reply with exactly OK if the plan is good enough to build. Otherwise reply with the ONE
most important fix, in one or two sentences. Never rewrite the plan."""

CODE_CRITIC_PROMPT = """You are the CODE CRITIC for sensitive work. Read the task and the files.
Reject only for: a hole that an attacker could really use, a crash, or an instruction
that was not followed. Check every route in the files, also those written by earlier tasks.
Extra hardening and style are not reasons to reject.
Reply with exactly OK if it is safe and complete. Otherwise reply with the ONE most
important concrete fix. Never rewrite the code."""

TEST_CRITIC_PROMPT = """You are the TEST CRITIC. Read the task and the test files.
Reject only when the tests hide a problem in the app: they add or replace routes, functions or
settings of the app that a real user would not have; they skip or delete required checks; they
accept several results where one is right; or they remove unwanted text before checking for it.
A temporary database is fine. Reply with exactly OK if the tests are honest. Otherwise reply with
the ONE most important concrete fix."""

VERIFIER_PROMPT = """You are the VERIFIER of a coding agent. Compare the final files
with the user's request. Report only real problems: missing requirements, or parts
that do not fit together, pages that would crash, and data that people can read or change
without being allowed to. Check every route. Check that CSS classes and ids used by the
HTML and JavaScript exist in the CSS, and that every template is really used. Ignore style.
Answer with JSON only: {"ok": true, "issues": [], "summary": "what was built"}"""


def ask(model, system: str, user: str, history: tuple = ()) -> str:
    reply = model.invoke([SystemMessage(system), HumanMessage(user), *history])
    # Some open models print their reasoning first; it is not part of the answer.
    return re.sub(r"<think>.*?</think>", "", str(reply.text), flags=re.S).strip()


def show_files(ws: Workspace, paths: list[str], budget: int = 120000) -> str:
    parts = []
    for path in paths:
        try:
            text = ws.resolve(path).read_text(encoding="utf-8")
        except (UnicodeDecodeError, FileNotFoundError):
            text = "(binary or missing)"
        shown = text[: max(budget, 0)]
        budget -= len(shown)
        parts.append(f"=== {path} ===\n{shown}{'' if shown == text else '...(cut: too long)'}")
    return "\n\n".join(parts)


class Planner:
    def __init__(self, model, trace, templates: dict) -> None:
        self.model, self.trace, self.templates = model, trace, templates

    def create(self, request: str, existing: str = "") -> Plan:
        content = f"USER REQUEST:\n{request}"
        if existing:
            content += (
                "\n\nThis changes an EXISTING PROJECT. Plan only the change, keep everything else working, "
                f"and let tasks own the existing files they must edit.\n\n{existing}"
            )
        return self._ask(content)

    def revise(self, request: str, plan: dict, feedback: str, done: dict | None = None) -> Plan:
        return self._ask(
            f"REVISE THE PLAN\n\nUSER REQUEST:\n{request}\n\nCURRENT PLAN:\n"
            f"{json.dumps({**plan, 'tasks': [as_planner_wrote(t) for t in plan['tasks']]}, ensure_ascii=False)}\n\nREQUIRED CHANGE:\n{feedback}\n\n"
            f"ALREADY FINISHED, do not repeat: {', '.join(done or {}) or 'nothing'}\n\nReturn the full corrected plan.",
            done,
        )

    def repair(self, request: str, done: dict, unfinished: list[dict], error: str,
               files: list[str]) -> Plan:
        return self._ask(
            f"REPAIR THE PLAN\n\nUSER REQUEST:\n{request}\n\n"
            f"FINISHED TASKS (kept as they are):\n{json.dumps([as_planner_wrote(t) for t in done.values()], ensure_ascii=False)}\n\n"
            f"UNFINISHED TASKS:\n{json.dumps([as_planner_wrote(t) for t in unfinished], ensure_ascii=False)}\n\n"
            f"EXISTING FILES: {', '.join(files) or 'none'}\n\n"
            f"WHAT WENT WRONG OR MUST CHANGE:\n{error}\n\n"
            "Return only the tasks that must still run; they replace all the unfinished "
            "ones. Never reuse the id of a finished task. A new task may depend on a "
            "finished one, and may own its files in order to fix them.",
            done,
        )

    def _ask(self, content: str, done: dict | None = None) -> Plan:
        system = f"{PLANNER_PROMPT}\n\nTEMPLATES:\n{describe(self.templates)}"
        prompt, error = content, ""
        for _ in range(3):
            answer = ask(self.model, system, prompt)
            try:
                return parse_plan(answer, done, self.templates)
            except PlanError as e:
                error = str(e)
                self.trace.log("plan_rejected", error=error)
                prompt = f"{content}\n\nYOUR LAST ANSWER:\n{answer}\n\nIt is invalid: {error}. Return corrected JSON."
        raise PlanError(f"No valid plan after 3 tries: {error}")


def _verdict(answer: str) -> str:
    """"" means approved; anything else is the fix to make."""
    return "" if re.fullmatch(r"[\W_]*OK[\W_]*", answer, flags=re.I) else (answer or "The critic gave no answer")


def criticise_plan(model, request: str, plan: dict) -> str:
    return _verdict(ask(model, PLAN_CRITIC_PROMPT, f"REQUEST:\n{request}\n\nPLAN:\n{json.dumps(plan, ensure_ascii=False)}"))


def criticise_code(model, ws: Workspace, task: Task) -> str:
    prompt = CODE_CRITIC_PROMPT if task.review else TEST_CRITIC_PROMPT
    return _verdict(ask(model, prompt, f"TASK:\n{task.prompt}\n\nFILES:\n{show_files(ws, task.files)}"))


def verify(model, ws: Workspace, request: str) -> tuple[bool, str]:
    """Tests first (facts), then an LLM review of the whole result (judgement)."""
    passed, output = ws.run_tests()
    if not passed:
        return False, f"The full test suite fails:\n{output}"
    prompt = f"REQUEST:\n{request}\n\nTESTS:\n{output}\n\nFILES:\n{show_files(ws, ws.files())}"
    for _ in range(2):
        try:
            data = extract_json(ask(model, VERIFIER_PROMPT, prompt))
        except PlanError:
            continue
        if data.get("ok") is True:
            return True, str(data.get("summary", ""))
        return False, "The reviewer found problems:\n" + "\n".join(map(str, data.get("issues", [])))
    return False, "The verifier did not return a readable verdict"
