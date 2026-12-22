"""The plan: tasks, the subagent spec written for each one, and DAG validation."""
import json
from dataclasses import asdict, dataclass, field
from graphlib import CycleError, TopologicalSorter

ALLOWED_TOOLS = {"list_files", "read_file", "write_file", "edit_file", "run_tests"}
ALLOWED_MODELS = {"fast-model", "smart-model"}


class PlanError(ValueError):
    """The planner produced something that is not a runnable DAG."""


@dataclass
class SubagentSpec:
    name: str
    system_prompt: str
    tools: list[str]
    model: str
    source: str = "invented"  # or "template: <name>"


@dataclass
class Task:
    id: str
    title: str
    prompt: str
    subagent: SubagentSpec
    deps: list[str] = field(default_factory=list)
    files: list[str] = field(default_factory=list)  # the only files it may write
    review: bool = False  # sensitive work: a critic must approve it

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "Task":
        return cls(**{**data, "subagent": SubagentSpec(**data["subagent"])})


def as_planner_wrote(task: dict) -> dict:
    """Show a spec made from a template as a template again, so that a revision keeps it."""
    spec = dict(task["subagent"])
    source = spec.pop("source")
    if source.startswith("template: "):
        spec["template"] = source.removeprefix("template: ")
        spec["system_prompt"] = spec["system_prompt"].split("\n\nFor this task: ", 1)[-1]
    return {**task, "subagent": spec}


@dataclass
class Plan:
    summary: str
    assumptions: list[str]
    questions: list[str]
    tasks: list[Task]


def extract_json(text: str) -> dict:
    """Models often wrap JSON in prose or ``` fences; take the outer object."""
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end <= start:
        raise PlanError("No JSON object found in the answer")
    try:
        return json.loads(text[start : end + 1])
    except json.JSONDecodeError as e:
        raise PlanError(f"Invalid JSON: {e}") from e


def build_spec(data: dict, templates: dict) -> SubagentSpec:
    """The planner writes a spec for every task, from a template or from scratch."""
    base = {}
    if name := data.get("template"):
        if name not in templates:
            raise PlanError(f"No template called {name!r}. Available: {sorted(templates)}")
        base = templates[name]
    prompt = data["system_prompt"]
    if base:
        prompt = f"{base['system_prompt']}\n\nFor this task: {prompt}"
    return SubagentSpec(
        name=data["name"],
        system_prompt=prompt,
        tools=list(data.get("tools") or base["tools"]),
        model=data.get("model") or base["model"],
        source=f"template: {name}" if base else "invented",
    )


def parse_plan(text: str, done: dict | None = None, templates: dict | None = None) -> Plan:
    """Parse and validate. `done` = tasks already finished (used in a repair)."""
    data = extract_json(text)
    try:
        tasks = [
            Task(
                id=str(t["id"]),
                title=t["title"],
                prompt=t["prompt"],
                deps=[str(d) for d in t.get("deps", [])],
                files=[f.replace("\\", "/") for f in t.get("files", [])],
                review=t.get("review") is True,
                subagent=build_spec(t["subagent"], templates or {}),
            )
            for t in data["tasks"]
        ]
    except (KeyError, TypeError, AttributeError) as e:
        raise PlanError(f"Missing or malformed field: {e!r}") from e
    validate(tasks, done or {})
    return Plan(
        summary=str(data.get("summary", "")),
        assumptions=[str(a) for a in data.get("assumptions") or []],
        questions=[str(q) for q in data.get("questions") or []],
        tasks=tasks,
    )


def validate(tasks: list[Task], done: dict) -> None:
    if not tasks:
        raise PlanError("The plan has no tasks")
    ids = [t.id for t in tasks]
    if len(set(ids)) != len(ids):
        raise PlanError("Duplicate task ids")
    if reused := set(ids) & set(done):
        raise PlanError(f"These ids belong to finished tasks: {sorted(reused)}")

    for t in tasks:
        if unknown := set(t.deps) - set(ids) - set(done):
            raise PlanError(f"{t.id} depends on unknown tasks {sorted(unknown)}")
        if bad := set(t.subagent.tools) - ALLOWED_TOOLS:
            raise PlanError(f"{t.id} asks for unknown tools {sorted(bad)}")
        if t.subagent.model not in ALLOWED_MODELS:
            raise PlanError(f"{t.id}: model must be one of {sorted(ALLOWED_MODELS)}")
        if t.files and "write_file" not in t.subagent.tools:
            raise PlanError(f"{t.id} must write files but {t.subagent.name} has no write_file tool")

    graph = {t.id: set(t.deps) & set(ids) for t in tasks}
    try:
        order = list(TopologicalSorter(graph).static_order())
    except CycleError as e:
        raise PlanError(f"The graph has a cycle: {e.args[1]}") from e

    # Two tasks that could run in parallel must never write the same file.
    ancestors: dict[str, set[str]] = {}
    for tid in order:
        ancestors[tid] = set(graph[tid]).union(*(ancestors[d] for d in graph[tid]))
    for i, a in enumerate(tasks):
        for b in tasks[i + 1 :]:
            shared = set(a.files) & set(b.files)
            if shared and a.id not in ancestors[b.id] and b.id not in ancestors[a.id]:
                raise PlanError(
                    f"{a.id} and {b.id} may run in parallel but both write "
                    f"{sorted(shared)}; add a dependency or split the files"
                )
