"""Opens every simple page of a Flask app, without any help from the test files.

Generated tests can hide a broken app, for example by adding a missing route themselves.
This script runs in its own process on a copy of the project. Usage: python smoke.py folder
"""
import logging
import os
import sys


def main(folder: str) -> int:
    os.chdir(folder)
    sys.path.insert(0, folder)
    try:
        import flask

        import app as module
    except Exception as e:
        print(f"app.py cannot be imported: {type(e).__name__}: {e}")
        return 1
    app = next((v for v in vars(module).values() if isinstance(v, flask.Flask)), None)
    if app is None and callable(getattr(module, "create_app", None)):
        app = module.create_app()
    if app is None:
        return 0
    logging.disable(logging.CRITICAL)
    app.testing = True  # show the real exception instead of a 500 page
    broken = {}
    for rule in app.url_map.iter_rules():
        if "GET" not in rule.methods or rule.arguments:
            continue
        try:
            status = app.test_client().get(rule.rule).status_code
            error = f"status {status}" if status >= 500 else ""
        except Exception as e:
            error = f"{type(e).__name__}: {str(e)[:300]}"
        if error:
            broken.setdefault(error, []).append(rule.rule)
    for error, pages in broken.items():
        print(f"{', '.join(pages)} -> {error}")
    return 1 if broken else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
