"""Starting points for subagent specs. Edit templates.json to add your own."""
import json
from pathlib import Path

from .models import ALLOWED_MODELS, ALLOWED_TOOLS


def load_templates(path: Path = Path(__file__).with_name("templates.json")) -> dict[str, dict]:
    templates = {}
    for t in json.loads(path.read_text(encoding="utf-8")):
        name = t["name"]
        if name in templates:
            raise ValueError(f"templates.json: {name} appears twice")
        if set(t["tools"]) - ALLOWED_TOOLS or t["model"] not in ALLOWED_MODELS:
            raise ValueError(f"templates.json: {name} has an unknown tool or model")
        templates[name] = t
    return templates


def describe(templates: dict[str, dict]) -> str:
    return "\n".join(
        f"- {n}: {t['description']} (tools: {', '.join(t['tools'])}; model: {t['model']})"
        for n, t in templates.items()
    ) or "(none)"
