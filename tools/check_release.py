"""Offline release check. Send progress to stderr and a JSON summary to stdout."""

import json
from pathlib import Path
import subprocess
import sys
import tempfile


ROOT = Path(__file__).resolve().parents[1]
# Expected process status and signed hours from the acceptance scenarios.
EXPECTED = {
    "control": (0, 600),
    "late": (1, -24),
    "adjusted": (0, 384),
    "short": (0, 240),
    "boundary": (0, 48),
    "below": (1, 47),
    "expiry": (1, 0),
    "invalid": (2, None),
}


class CheckError(Exception):
    """The build or one of its examples violates the release contract."""


def execute(command, cwd):
    return subprocess.run(command, cwd=cwd, timeout=30, capture_output=True)


def check_response(name, run, as_json):
    status, margin = EXPECTED[name]
    if run.returncode != status:
        raise CheckError(f"{name}: expected exit {status}, got {run.returncode}")
    body, other = (run.stderr, run.stdout) if status == 2 else (run.stdout, run.stderr)
    if not body or other:
        raise CheckError(f"{name}: empty response or unexpected output stream")
    if as_json:
        data = json.loads(body)
        if not isinstance(data, dict):
            raise CheckError(f"{name}: expected a JSON object")
        if status == 2:
            if "deployment_hours" not in str(data.get("error", "")):
                raise CheckError(f"{name}: missing input error")
        elif data.get("margin_hours") != margin or data.get("passed") is not (status == 0):
            raise CheckError(f"{name}: incorrect margin or verdict")


def check_examples(folder):
    for name in EXPECTED:
        if not (ROOT / "examples" / f"{name}.json").is_file():
            raise CheckError(f"Missing example: {name}.json")
    build = execute([sys.executable, "-I", "-S", ROOT / "tools/build_zipapp.py"], folder)
    if build.returncode:
        raise CheckError("Could not build the portable CLI")
    app = folder / "dist/renewmargin.pyz"
    checks = 0
    for name in EXPECTED:
        for flags in ([], ["--json", "--compare", "--plan"]):
            args = [ROOT / "examples" / f"{name}.json", *flags]
            source = execute([sys.executable, "-S", "-m", "renewmargin", *args], ROOT)
            portable = execute([sys.executable, "-I", "-S", app, *args], folder)
            check_response(name, source, bool(flags))
            check_response(name, portable, bool(flags))
            if (source.stdout, source.stderr) != (portable.stdout, portable.stderr):
                raise CheckError(f"{name}: portable output differs from source")
            checks += 1
    return checks


def main():
    try:
        if not any((ROOT / "tests").glob("test_*.py")):
            raise CheckError("No test modules found")
        # Keep test logs separate from the machine-readable summary.
        suite = subprocess.run(
            [sys.executable, "-S", "-m", "unittest", "discover", "-s", "tests"],
            cwd=ROOT, timeout=180, stdout=sys.stderr,
        )
        if suite.returncode:
            raise CheckError("Unit tests failed")
        with tempfile.TemporaryDirectory() as tmp:
            count = check_examples(Path(tmp))
    except (CheckError, OSError, subprocess.TimeoutExpired, ValueError) as exc:
        print(json.dumps({"ok": False, "error": str(exc)}))
        return 1
    print(json.dumps({"ok": True, "examples": len(EXPECTED), "comparisons": count}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
