"""The tools a subagent can be given. Everything is confined to one workspace."""
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from langchain_core.tools import tool

SECRET_WORDS = ("KEY", "TOKEN", "SECRET", "PASSWORD")


class Workspace:
    def __init__(self, root: Path) -> None:
        self.root = root.resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    def resolve(self, path: str) -> Path:
        full = (self.root / path).resolve()
        if not full.is_relative_to(self.root):
            raise PermissionError(f"{path} is outside the workspace")
        return full

    def files(self) -> list[str]:
        return sorted(
            p.relative_to(self.root).as_posix()
            for p in self.root.rglob("*")
            if p.is_file() and "__pycache__" not in p.parts
        )

    def run_tests(self, path: str = "") -> tuple[bool, str]:
        """Returns (passed, output). Having no tests at all is not a failure."""
        cmd = [sys.executable, "-m", "pytest", "-q", "--rootdir", str(self.root), "-p", "no:cacheprovider"]
        if path:
            cmd.append(str(self.resolve(path)))
        code, output = self._python(cmd, self.root)
        passed, output = (True, "No tests found") if code == 5 else (code == 0, output[-4000:])
        pages = self._smoke_test()
        if pages:
            output += (
                "\n\nREAL APP CHECK FAILED. Without the test files, these pages crash:\n" + pages[-1500:]
                + "\nFix the app itself. Do not work around it in the tests."
            )
        return passed and not pages, output

    def _python(self, cmd: list[str], cwd: Path) -> tuple[int, str]:
        # Generated code must not see your API keys.
        env = {k: v for k, v in os.environ.items() if not any(w in k.upper() for w in SECRET_WORDS)}
        env.update(PYTHONDONTWRITEBYTECODE="1", PYTHONIOENCODING="utf-8")
        try:
            r = subprocess.run(
                cmd, cwd=cwd, env=env, capture_output=True, timeout=90,
                encoding="utf-8", errors="replace", stdin=subprocess.DEVNULL,
            )
        except subprocess.TimeoutExpired:
            return -1, "Timed out after 90 seconds"
        return r.returncode, r.stdout + r.stderr

    def _smoke_test(self) -> str:
        """Open the pages of a Flask app in a copy that has no test files. "" means fine."""
        app = self.root / "app.py"
        if not app.is_file() or "flask" not in app.read_text(encoding="utf-8", errors="replace").lower():
            return ""
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            copy = Path(tmp) / "app"
            skip = shutil.ignore_patterns("test_*", "conftest.py", "tests", "__pycache__", "*.db", "*.sqlite")
            shutil.copytree(self.root, copy, ignore=skip)
            code, output = self._python([sys.executable, str(Path(__file__).with_name("smoke.py")), str(copy)], copy)
        return "" if code == 0 else output or "The app stopped without a message"


class Toolbox:
    """One subagent's view of the workspace: only its tools, only its files."""

    def __init__(self, workspace: Workspace, allowed: list[str], owned_files: list[str], on_call=None) -> None:
        self.ws = workspace
        # Editing a part is much cheaper than writing a whole file again.
        self.allowed = allowed + ["edit_file"] if "write_file" in allowed else list(allowed)
        self.on_call = on_call or (lambda name, args, result: None)
        self.owned = {workspace.resolve(f) for f in owned_files}
        self.last_tests: tuple[bool, str] | None = None

    def as_langchain_tools(self) -> list:
        def list_files() -> str:
            """List every file in the workspace."""
            return self.call("list_files", {})

        def read_file(path: str) -> str:
            """Read one text file. The path is relative to the workspace."""
            return self.call("read_file", {"path": path})

        def write_file(path: str, content: str) -> str:
            """Create or overwrite one of the files you own, with its full content."""
            return self.call("write_file", {"path": path, "content": content})

        def edit_file(path: str, old_text: str, new_text: str) -> str:
            """Change part of an existing file you own. old_text must occur exactly once in it.
            Prefer this to write_file for every change to an existing file."""
            return self.call("edit_file", {"path": path, "old_text": old_text, "new_text": new_text})

        def run_tests(path: str = "") -> str:
            """Run pytest in the workspace, or only one test file if a path is given."""
            return self.call("run_tests", {"path": path})

        tools = {f.__name__: tool(f) for f in (list_files, read_file, write_file, edit_file, run_tests)}
        return [tools[name] for name in self.allowed]

    def call(self, name: str, args: dict) -> str:
        """Errors go back to the model as text so that it can correct itself."""
        if name not in self.allowed:
            return f"ERROR: you do not have the tool {name}"
        try:
            result = getattr(self, f"_{name}")(**args)
        except Exception as e:
            result = f"ERROR: {type(e).__name__}: {e}"
        self.on_call(name, args, result)
        return result

    def _list_files(self) -> str:
        return "\n".join(self.ws.files()) or "(empty)"

    def _read_file(self, path: str) -> str:
        text = self.ws.resolve(path).read_text(encoding="utf-8")
        return text if len(text) <= 20000 else text[:20000] + "\n...[truncated]"

    def _own(self, path: str) -> Path:
        full = self.ws.resolve(path)
        if full not in self.owned:
            owned = ", ".join(sorted(p.relative_to(self.ws.root).as_posix() for p in self.owned)) or "none"
            raise PermissionError(f"you do not own {path}. Your files: {owned}")
        return full

    def _write_file(self, path: str, content: str) -> str:
        full = self._own(path)
        if full.is_file() and full.read_text(encoding="utf-8") == content:
            return f"NO CHANGE: {path} already has exactly this content. Do not write it again; finish with your note."
        full.parent.mkdir(parents=True, exist_ok=True)
        full.write_text(content, encoding="utf-8")
        return f"Wrote {path} ({len(content)} chars)"

    def _edit_file(self, path: str, old_text: str, new_text: str) -> str:
        full = self._own(path)
        text = full.read_text(encoding="utf-8")
        found = text.count(old_text) if old_text else 0
        if found != 1:
            return f"ERROR: old_text occurs {found} times in {path}; it must occur exactly once. Read the file again."
        full.write_text(text.replace(old_text, new_text), encoding="utf-8")
        return f"Edited {path}"

    def _run_tests(self, path: str = "") -> str:
        self.last_tests = self.ws.run_tests(path)
        passed, output = self.last_tests
        return ("PASSED\n" if passed else "FAILED\n") + output
