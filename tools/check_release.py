"""Offline release check. Send progress to stderr and a JSON summary to stdout."""

from contextlib import contextmanager
from functools import partial
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import tempfile
from typing import NamedTuple


ROOT = Path(__file__).resolve().parents[1]
PORTABLE_PATH = Path("dist/renewmargin.pyz")
EXPECTED_INPUT_ERROR = "deployment_hours exige un entier >= 0"
# Keep this independent of discovery so an incomplete archive cannot pass.
REQUIRED_MODULES = frozenset({
    "test_attempts", "test_cli", "test_config", "test_diagnostics", "test_durations",
    "test_model", "test_output", "test_plan", "test_portable", "test_readme", "test_release",
})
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
# Reference values independent of the simulator. The second calendar changes
# only the first day. With immediate success, there is no retry interval.
# name -> (margin at two thirds, (interval, minimum days) for each plan)
EXPECTED_DETAILS = {
    "control": (600, (134, 67), (134, 21)),
    "late": (384, (9, 67), (91, 21)),
    "adjusted": (384, (91, 21), (91, 21)),
    "short": (240, (62, 21), (62, 21)),
    "boundary": (456, (None, 64), (None, 12)),
    "below": (455, (None, 65), (None, 15)),
    "expiry": (408, (None, 66), (None, 18)),
}
# Hours from issuance, independent of the chosen first attempt and retry count.
# Each pair gives the last allowed success and the last allowed deployment.
EXPECTED_DEADLINES = {
    "control": (2112, 2112),
    "late": (1488, 1488),
    "adjusted": (1488, 1488),
    "short": (1032, 1032),
    "boundary": (1440, 1488),
    "below": (1439, 1488),
    "expiry": (1392, 1488),
}


class Calendar(NamedTuple):
    """Reference dates in whole days, with an explicit deployment delay in hours."""

    validity: int
    first: int
    alternative: int
    failures: int
    delay: int


# Pin the expected start days instead of calling the simulator's rounding logic.
CALENDARS = {
    "control": Calendar(90, 60, 60, 5, 0),
    "late": Calendar(64, 60, 43, 5, 0),
    "adjusted": Calendar(64, 43, 43, 5, 0),
    "short": Calendar(45, 30, 30, 5, 0),
    "boundary": Calendar(64, 60, 43, 0, 48),
    "below": Calendar(64, 60, 43, 0, 49),
    "expiry": Calendar(64, 60, 43, 0, 96),
}


class CheckError(Exception):
    """The build or one of its examples violates the release contract."""


def read_report(raw, label):
    """Reject ambiguous output, including duplicate fields in nested plans."""
    def unique(pairs):
        record = dict(pairs)
        if len(record) != len(pairs):
            raise CheckError(f"{label}: duplicate JSON field")
        return record

    def invalid_number(_):
        raise CheckError(f"{label}: non-standard JSON number")

    try:
        # json.loads(bytes) would also accept UTF-16 and UTF-32 reports.
        if isinstance(raw, bytes):
            raw = raw.decode("utf-8")
        return json.loads(raw, object_pairs_hook=unique, parse_constant=invalid_number)
    except (ValueError, RecursionError):
        raise CheckError(f"{label}: invalid JSON") from None


def child_environment():
    """Keep nested python -m calls on the checkout under test."""
    root = str(ROOT)
    if os.pathsep in root:
        raise CheckError(f"Move the checkout to a path without {os.pathsep!r}")
    env = {k: v for k, v in os.environ.items() if not k.startswith("PYTHON")}
    env.update(PYTHONPATH=root, PYTHONSAFEPATH="1")
    return env


def execute(command, cwd, *, payload=b""):
    """Supply only fixture bytes, never input inherited from the CI runner."""
    return subprocess.run(command, cwd=cwd, input=payload, timeout=30, capture_output=True,
                          env=child_environment())


def check_plan(label, report, expected_limits, margin, deadlines, start, failures):
    interval, minimum_days = expected_limits
    limits = report.get("plan")
    if (not isinstance(limits, dict) or "max_interval_hours" not in limits
            or type(limits["max_interval_hours"]) is not type(interval)
            or limits["max_interval_hours"] != interval):
        raise CheckError(f"{label}: incorrect retry interval")
    # All seven valid examples use a 48-hour threshold.
    if (type(limits.get("shortfall_hours")) is not int
            or limits["shortfall_hours"] != max(0, 48 - margin)):
        raise CheckError(f"{label}: incorrect shortfall")
    if (type(limits.get("min_validity_days")) is not int
            or limits["min_validity_days"] != minimum_days):
        raise CheckError(f"{label}: incorrect minimum validity")
    success, deployed = deadlines
    # The reference cases use daily retries. Enumerate feasible days independently
    # of the simulator's budget arithmetic, including a success at the cutoff.
    days = range(success // 24 + 1)
    last_start = max((d for d in days if (d + failures) * 24 <= success), default=None)
    tolerated = max((n for n in days if (start + n) * 24 <= success), default=None)
    available = deployed - (start + failures) * 24
    check_fields(label, limits, latest_success_hour=success, latest_deployment_hour=deployed,
                 latest_start_day=last_start, max_failures=tolerated,
                 max_deployment_hours=available if available >= 0 else None)


def check_fields(label, report, **fields):
    """Match values and JSON types exactly, including zero versus false."""
    for key, value in fields.items():
        if key not in report or type(report[key]) is not type(value) or report[key] != value:
            raise CheckError(f"{label}: incorrect {key}")


def check_report_keys(name, report, *, primary):
    """Reject undeclared output such as an override in a baseline simulation."""
    expected = {"first_hour", "success_hour", "deployed_hour", "expiry_hour", "late_hours",
                "passed", "margin_hours", "plan", "attempts", "omitted_attempts"}
    if primary:
        expected.update(("scenario", "gain_hours", "two_thirds"))
    if set(report) != expected:
        raise CheckError(f"{name}: unexpected report field")
    # All required fields and types were already checked. Avoid printing unknown keys.
    if len(report["plan"]) != 8:
        raise CheckError(f"{name}: unexpected plan field")
    if any(len(row) != 5 for row in report["attempts"]):
        raise CheckError(f"{name}: unexpected attempt field")


def check_scenario(name, report, calendar):
    """Keep the original start rule even when two rules happen to start on the same day."""
    scenario = report.get("scenario")
    if not isinstance(scenario, dict):
        raise CheckError(f"{name}: missing scenario")
    rule = "two_thirds" if name in ("adjusted", "short") else calendar.first
    check_fields(f"{name} scenario", scenario, validity_days=calendar.validity,
                 first_attempt=rule, failures=calendar.failures, interval_hours=24,
                 deployment_hours=calendar.delay, minimum_hours=48)
    if len(scenario) != 6:
        raise CheckError(f"{name}: unexpected scenario field")


def check_timeline(label, report, calendar, start, margin):
    expiry = calendar.validity * 24
    # Derive deployment from the independently specified margin of each example.
    check_fields(label, report, first_hour=start * 24,
                 success_hour=(start + calendar.failures) * 24,
                 deployed_hour=expiry - margin, expiry_hour=expiry, late_hours=max(0, -margin))

    # Each reference example has either one or six daily attempts, all visible.
    check_fields(label, report, omitted_attempts=0)
    rows = report.get("attempts")
    if not isinstance(rows, list) or len(rows) != calendar.failures + 1:
        raise CheckError(f"{label}: incorrect attempt count")
    for index, row in enumerate(rows):
        if not isinstance(row, dict):
            raise CheckError(f"{label}: invalid attempt {index + 1}")
        # Work backwards from the last margin instead of repeating the simulation.
        remaining = calendar.failures - index
        hypothetical = margin + 24 * remaining
        check_fields(f"{label} attempt {index + 1}", row, number=index + 1,
                     hour=(start + index) * 24, succeeded=remaining == 0,
                     margin_if_success_hours=hypothetical, would_pass=hypothetical >= 48)


def check_response(name, run, as_json):
    status, margin = EXPECTED[name]
    if run.returncode != status:
        raise CheckError(f"{name}: expected exit {status}, got {run.returncode}")
    body, other = (run.stderr, run.stdout) if status == 2 else (run.stdout, run.stderr)
    if not body or other:
        raise CheckError(f"{name}: empty response or unexpected output stream")
    if not as_json:
        if status == 2:
            if body.decode("utf-8").splitlines() != [f"Entrée invalide — {EXPECTED_INPUT_ERROR}"]:
                raise CheckError(f"{name}: incorrect input diagnostic")
            return
        verdict = "OK" if status == 0 else "ÉCHEC"
        detail = {"late": " (retard de 24 h)", "below": " (sous le seuil)",
                  "expiry": " (à l’échéance)"}.get(name, "")
        calendar = CALENDARS[name]
        success = calendar.first + calendar.failures
        day, hour = divmod(calendar.validity * 24 - margin, 24)
        expected = (
            f"Émission J+0 | Échéance J+{calendar.validity} 00 h\n"
            f"Première tentative J+{calendar.first} 00 h | Échecs {calendar.failures} | Intervalle 24 h\n"
            f"Succès J+{success} 00 h | Déploiement J+{day} {hour:02d} h\n"
            f"{verdict} | Marge {margin:+d} h{detail} | Seuil 48 h\n"
        ).encode("utf-8")
        if body not in (expected, expected.replace(b"\n", b"\r\n")):
            raise CheckError(f"{name}: incorrect text timeline, margin or verdict")
        return
    data = read_report(body, name)
    if not isinstance(data, dict):
        raise CheckError(f"{name}: expected a JSON object")
    if status == 2:
        if data != {"error": EXPECTED_INPUT_ERROR}:
            raise CheckError(f"{name}: incorrect JSON input diagnostic")
    elif (type(data.get("margin_hours")) is not int
          or data["margin_hours"] != margin
          or data.get("passed") is not (status == 0)):
        raise CheckError(f"{name}: incorrect margin or verdict")
    else:
        other_margin, limits, other_limits = EXPECTED_DETAILS[name]
        other = data.get("two_thirds")
        if (not isinstance(other, dict)
                or type(other.get("margin_hours")) is not int
                or other["margin_hours"] != other_margin
                or other.get("passed") is not True
                or type(data.get("gain_hours")) is not int
                or data["gain_hours"] != other_margin - margin):
            raise CheckError(f"{name}: incorrect two-thirds comparison")
        deadlines = EXPECTED_DEADLINES[name]
        calendar = CALENDARS[name]
        check_plan(name, data, limits, margin, deadlines, calendar.first, calendar.failures)
        check_plan(f"{name} two-thirds", other, other_limits, other_margin, deadlines,
                   calendar.alternative, calendar.failures)
        check_scenario(name, data, calendar)
        check_timeline(name, data, calendar, calendar.first, margin)
        check_timeline(f"{name} two-thirds", other, calendar, calendar.alternative, other_margin)
        check_report_keys(name, data, primary=True)
        check_report_keys(f"{name} two-thirds", other, primary=False)


class ExpectedSummary(NamedTuple):
    """Independent expectations for one schedule across all selected lifetimes."""

    accepted: int
    total: int
    minimum_margin_hours: int
    worst_validity_days: int

    @property
    def passed(self):
        return self.accepted == self.total


def check_summary(label, run, *, primary, alternative, overrides):
    """Only the primary schedule sets the exit status. Check both verdicts."""
    if run.returncode != int(not primary.passed) or run.stderr or not run.stdout:
        raise CheckError(f"{label}: incorrect summary exit or streams")
    data = read_report(run.stdout, label)
    if not isinstance(data, dict) or len(data) != 6 + len(overrides):
        raise CheckError(f"{label}: incorrect summary fields")
    other = data.get("two_thirds")
    if not isinstance(other, dict) or len(other) != 5:
        raise CheckError(f"{label}: incorrect alternative summary")
    for key, (original, simulated) in overrides.items():
        change = data.get(key)
        if not isinstance(change, dict) or len(change) != 2:
            raise CheckError(f"{label}: incorrect {key}")
        check_fields(f"{label} {key}", change, original=original, simulated=simulated)
    check_fields(label, data, passed=primary.passed, **primary._asdict())
    check_fields(f"{label} two-thirds", other, passed=alternative.passed, **alternative._asdict())


def check_failure_summary(count, run):
    """A third daily failure breaks the 64-day schedule but not the 90-day one."""
    accepted, margin, alternative = {2: (2, 48, 456), 3: (1, 24, 432)}[count]
    check_summary(f"late with {count} failures", run,
                  primary=ExpectedSummary(accepted, 2, margin, 64),
                  alternative=ExpectedSummary(2, 2, alternative, 64),
                  overrides={"failure_override": (5, count)})


def check_range_summary(run):
    """For 64 through 68 days, a day-65 deployment meets the 48 h target from day 67."""
    check_summary("late across 64 to 68 days", run,
                  primary=ExpectedSummary(2, 5, -24, 64),
                  alternative=ExpectedSummary(5, 5, 384, 64),
                  overrides={})


def check_deployment_summary(delay, run):
    """At day 13, two 9 h retries and 3 h of deployment leave 147 h on day 20."""
    primary, alternative = {
        3: (ExpectedSummary(3, 3, 147, 20), ExpectedSummary(2, 3, 123, 20)),
        4: (ExpectedSummary(2, 3, 146, 20), ExpectedSummary(0, 3, 122, 20)),
    }[delay]
    check_summary(f"late with {delay} h deployment", run, primary=primary, alternative=alternative,
                  overrides={
                      "validity_days_override": (64, 21),
                      "first_attempt_override": (60, 13),
                      "failure_override": (5, 2),
                      "interval_hours_override": (24, 9),
                      "deployment_hours_override": (0, delay),
                      "minimum_hours_override": (48, 147),
                  })


class Response(NamedTuple):
    returncode: int
    stdout: bytes
    stderr: bytes


def compare_runs(folder, label, args, validate, *, payload=b""):
    """Check independent expectations, then compare the two builds and their repeats."""
    commands = {
        "source": ([sys.executable, "-S", "-m", "renewmargin", *args], ROOT),
        "portable": ([sys.executable, "-I", "-S", folder / PORTABLE_PATH, *args], folder),
    }
    def capture(command, cwd):
        run = execute(command, cwd, payload=payload)
        return Response(run.returncode, run.stdout, run.stderr)

    first = {}
    for target, (command, cwd) in commands.items():
        first[target] = capture(command, cwd)
        try:
            validate(first[target])
        except CheckError as exc:
            raise CheckError(f"{label} ({target}): {exc}") from None
    if first["source"] != first["portable"]:
        raise CheckError(f"{label}: portable output differs from source")

    mode = "JSON" if "--json" in args or "--schema" in args else "text"
    for target, (command, cwd) in commands.items():
        if capture(command, cwd) != first[target]:
            raise CheckError(f"{label}: {target} {mode} changed on repeat")
    return first["source"], len(commands)


def read_fixture(path, label):
    """Keep the original input bounded even when a fixture has been replaced."""
    with path.open("rb") as stream:
        payload = stream.read(65537)
    if len(payload) > 65536:
        raise CheckError(f"{label}: example too large")
    return payload


def compare_inputs(folder, label, args, validate):
    """Replay the original fixture bytes and reject modifications by either launcher."""
    path, *flags = args
    payload = read_fixture(path, label)
    reference, repeats = compare_runs(folder, label, args, validate)
    if read_fixture(path, label) != payload:
        raise CheckError(f"{label}: example changed during file checks")
    piped, extra = compare_runs(folder, f"{label} stdin", ["--stdin", *flags],
                                validate, payload=payload)
    if read_fixture(path, label) != payload:
        raise CheckError(f"{label}: example changed during stdin checks")
    if piped != reference:
        mode = "JSON" if "--json" in flags else "text"
        raise CheckError(f"{label}: stdin {mode} differs from file")
    return 2, repeats + extra


def check_schema(run):
    """Compare with the published schema, independent of checkout line endings."""
    if run.returncode != 0 or run.stderr or not run.stdout:
        raise CheckError("incorrect schema exit or streams")
    data = read_report(run.stdout, "schema export")
    reference = read_report((ROOT / "docs/scenario.schema.json").read_bytes(), "schema file")
    # Plain Python equality would allow false to replace a minimum of zero.
    if (not isinstance(data, dict)
            or json.dumps(data, sort_keys=True) != json.dumps(reference, sort_keys=True)):
        raise CheckError("export differs from documented schema")


def check_examples(folder):
    for name in EXPECTED:
        if not (ROOT / "examples" / f"{name}.json").is_file():
            raise CheckError(f"Missing example: {name}.json")
    build = execute([sys.executable, "-I", "-S", ROOT / "tools/build_zipapp.py"], folder)
    if build.returncode:
        raise CheckError("Could not build the portable CLI")
    comparisons = repeat_checks = 0
    for name in EXPECTED:
        for flags in ([], ["--json", "--compare", "--plan", "--attempts"]):
            args = [ROOT / "examples" / f"{name}.json", *flags]
            validate = partial(check_response, name, as_json=bool(flags))
            checked, repeats = compare_inputs(folder, name, args, validate)
            repeat_checks += repeats
            comparisons += checked
        if name == "late":
            args = [ROOT / "examples/late.json", "--also-days", "65..68",
                    "--summary", "--json", "--compare"]
            checked, repeats = compare_inputs(folder, "late across 64 to 68 days", args,
                                              check_range_summary)
            repeat_checks += repeats
            comparisons += checked
            for count in (2, 3):
                args = [ROOT / "examples/late.json", "--failures", str(count),
                        "--also-days", "90", "--summary", "--json", "--compare"]
                checked, repeats = compare_inputs(folder, f"late with {count} failures", args,
                                                  partial(check_failure_summary, count))
                repeat_checks += repeats
                comparisons += checked
            for delay in (3, 4):
                args = [ROOT / "examples/late.json", "--validity-days", "21", "--also-days", "20,22",
                        "--first-attempt", "13", "--failures", "2", "--interval-hours", "9",
                        "--deployment-hours", str(delay), "--minimum-hours", "147",
                        "--summary", "--json", "--compare"]
                checked, repeats = compare_inputs(folder, f"late with {delay} h deployment", args,
                                                  partial(check_deployment_summary, delay))
                repeat_checks += repeats
                comparisons += checked
    _, repeats = compare_runs(folder, "schema", ["--schema"], check_schema)
    return comparisons + 1, repeat_checks + repeats


def run_tests():
    if not any((ROOT / "tests").glob("test_*.py")):
        raise CheckError("No test modules found")
    suite = subprocess.run(
        [sys.executable, "-I", "-S", ROOT / "tools/run_tests.py"],
        cwd=ROOT, timeout=180, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
        env=child_environment(),
    )
    if suite.returncode:
        raise CheckError("Unit tests failed")
    counts = read_report(suite.stdout, "test summary")
    keys = ("tests", "skipped", "expected_failures")
    if not isinstance(counts, dict) or any(
        type(counts.get(k)) is not int or counts[k] < 0 for k in keys
    ):
        raise CheckError("Invalid test summary")
    if not counts["tests"]:
        raise CheckError("No tests ran")
    if counts["skipped"] or counts["expected_failures"]:
        raise CheckError(f"Skipped tests: {counts['skipped']}, "
                         f"expected failures: {counts['expected_failures']}")
    modules = counts.get("tests_by_module")
    if not isinstance(modules, dict) or any(
        type(value) is not int or value < 1 for value in modules.values()
    ):
        raise CheckError("Invalid test counts by module")
    missing = REQUIRED_MODULES.difference(modules)
    if missing:
        raise CheckError("No tests ran in: " + ", ".join(sorted(missing)))
    if sum(modules.values()) != counts["tests"]:
        raise CheckError("Test total differs from module counts")
    return modules


def _archive_state(info):
    """Exclude access time, which our own verification can change."""
    if not stat.S_ISREG(info.st_mode):
        raise CheckError("Portable archive missing or not a regular file")
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


@contextmanager
def _open_archive(candidate: Path):
    def opener(path, flags):
        # A POSIX pipe substituted between stat and open must not block.
        return os.open(path, flags | getattr(os, "O_NONBLOCK", 0))

    try:
        named = _archive_state(candidate.stat())
        with open(candidate, "rb", opener=opener) as stream:
            before = _archive_state(os.fstat(stream.fileno()))
            # Windows may represent a file ID differently for stat and fstat.
            if os.name == "posix" and named != before:
                raise CheckError("Portable archive changed during verification")
            yield stream, (named, before)
            if (before != _archive_state(os.fstat(stream.fileno()))
                    or named != _archive_state(candidate.stat())):
                raise CheckError("Portable archive changed during verification")
    except FileNotFoundError:
        raise CheckError("Portable archive missing or not a regular file") from None
    except OSError:
        raise CheckError("Cannot read the supplied portable archive") from None


def verify_archive(candidate: Path, reference: Path, *, initial=None) -> None:
    """Compare the supplied file to the tested build without loading its code."""
    expected = reference.read_bytes()
    with _open_archive(candidate) as (stream, current):
        if initial is not None and current != initial:
            raise CheckError("Portable archive changed during verification")
        # One extra byte detects trailing data without reading an unbounded file.
        if stream.read(len(expected) + 1) != expected:
            raise CheckError("Portable archive differs from the tested build")


def main(argv=()):
    usage = "Usage: check_release.py [--verify-archive FILE]"
    if len(argv) == 1 and argv[0] in ("-h", "--help"):
        print(usage)
        print("Run all checks and optionally compare FILE with the tested build.")
        return 0
    stage = "test suite"
    try:
        if argv and (len(argv) != 2 or argv[0] != "--verify-archive"
                     or not argv[1] or argv[1].startswith("-")):
            raise CheckError(usage)
        if argv:
            # Release the handle before running the suite, including on Windows.
            candidate = Path(argv[1])
            with _open_archive(candidate) as (stream, initial):
                stream.read(1)
        modules = run_tests()
        stage = "portable build and examples"
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            comparisons, repeats = check_examples(folder)
            if argv:
                stage = "archive verification"
                verify_archive(candidate, folder / PORTABLE_PATH, initial=initial)
    except (CheckError, OSError, subprocess.TimeoutExpired, ValueError) as exc:
        # OS and subprocess messages can include private paths and full commands.
        if isinstance(exc, CheckError):
            message = str(exc)
        elif isinstance(exc, subprocess.TimeoutExpired):
            message = f"{stage}: timed out after {exc.timeout} seconds"
        elif isinstance(exc, OSError):
            message = f"{stage}: system error ({type(exc).__name__})"
        else:
            message = f"{stage}: invalid data or encoding"
        print(json.dumps({"ok": False, "error": message}))
        return 1
    summary = {"ok": True, "tests": sum(modules.values()), "tests_by_module": modules,
               "examples": len(EXPECTED), "comparisons": comparisons, "repeat_checks": repeats}
    if argv:
        summary["archive_matches"] = True
    print(json.dumps(summary, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
