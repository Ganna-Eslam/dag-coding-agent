"""python main.py (reads request.md) | python main.py "build me ..." | python main.py --demo

python main.py --continue    carries on with the last run after a pause
python main.py --project folder --file request.md   changes a copy of an existing project
python main.py --change "..."  changes the last project (a text, or the name of a text file)
"""
import argparse
import sys
from pathlib import Path

from dag_agent.runner import CannotStart, execute, new_run_dir, saved_runs


def show_plan(plan: dict) -> None:
    print(f"\n{'=' * 60}\nPLAN: {plan['summary']}")
    for title in ("assumptions", "questions"):
        if plan[title]:
            print(f"\n{title.capitalize()}:")
            for line in plan[title]:
                print(f"  - {line}")
    print("\nTasks:")
    for t in plan["tasks"]:
        after = f"after {', '.join(t['deps'])}" if t["deps"] else "starts first"
        review = ", reviewed by the critic" if t["review"] else ""
        spec = t["subagent"]
        print(f"  {t['id']}  {t['title']}  ({after}{review})")
        print(f"      {spec['name']} [{spec['source']}], {spec['model']}, files: {', '.join(t['files']) or 'none'}")
    if plan["open_issue"]:
        print(f"\nThe critic still sees a problem: {plan['open_issue']}")
    print("=" * 60)


def ask_user(plan: dict):
    show_plan(plan)
    while True:
        answer = input("Write 'yes' to start coding, 'no' to cancel, or describe a change: ").strip()
        if answer.lower() in ("yes", "y", "نعم", "موافقة", "موافق"):
            return True
        if answer.lower() in ("no", "n", "لا"):
            return False
        if answer:
            return answer


def approve_all(plan: dict) -> bool:
    show_plan(plan)
    return True


def main() -> int:
    parser = argparse.ArgumentParser(description="A LangGraph coding agent that designs its own team as a DAG.")
    parser.add_argument("request", nargs="?", help="what to build (default: read request.md)")
    parser.add_argument("--file", type=Path, help="read the request from another text file")
    parser.add_argument("--demo", action="store_true", help="offline demo with scripted model answers")
    parser.add_argument("--continue", dest="resume", action="store_true", help="continue the last run")
    parser.add_argument("--change", metavar="TEXT", help="change the last project: a text or a file name")
    parser.add_argument("--project", type=Path, help="start from a copy of this existing project folder")
    parser.add_argument("--yes", action="store_true", help="approve the plan without asking")
    parser.add_argument("--parallel", type=int, default=4, help="max workers at the same time")
    args = parser.parse_args()
    if args.change:
        args.resume = True
        if args.change.lower().endswith((".md", ".txt")):
            if not Path(args.change).is_file():
                parser.error(f"file not found: {args.change}")
            args.change = Path(args.change).read_text(encoding="utf-8-sig")
    if sum(map(bool, (args.request, args.file, args.demo, args.resume))) > 1:
        parser.error("give only one of: a request, --file, --demo, --continue or --change")
    if not (args.request or args.file or args.demo or args.resume):
        args.file = Path(__file__).with_name("request.md")
    if args.project and (args.demo or args.resume or not args.project.is_dir()):
        parser.error("--project needs an existing folder, and a request or --file")
    if args.file and not args.file.is_file():
        parser.error(f"file not found: {args.file}")
    for stream in (sys.stdout, sys.stderr):  # Arabic text on a Windows terminal
        stream.reconfigure(encoding="utf-8", errors="replace")

    request = args.request
    if args.file:
        request = args.file.read_text(encoding="utf-8-sig")
        if not request.strip():
            parser.error(f"{args.file} is empty: write what you want to build in it")

    if args.resume:
        saved = saved_runs()
        if not saved:
            parser.error("there is no run to continue in the runs folder")
        run_dir = saved[0]
    else:
        run_dir = new_run_dir()
    if args.demo:
        print("DEMO: model answers are scripted; the graph, files and tests are real.\n")
    try:
        status, message, _ = execute(run_dir, approve_all if args.yes else ask_user, request=request, demo=args.demo,
                                     change=args.change or "", project=args.project, parallel=args.parallel)
    except CannotStart as e:
        print(e)
        return 1
    label = {"success": "SUCCESS", "paused": "PAUSED", "failed": "NOT FINISHED"}[status]
    print(f"\n{label}: {message}")
    print(f"Code:  {(run_dir / 'workspace').resolve()}\nTrace: {(run_dir / 'trace.md').resolve()}")
    if status == "paused":
        print("Your progress is saved. Carry on later with: python main.py --continue")
    return 0 if status == "success" else 1


if __name__ == "__main__":
    sys.exit(main())
