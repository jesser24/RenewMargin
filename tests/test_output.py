"""Write a new report only after the whole scenario has been validated."""

from contextlib import redirect_stderr, redirect_stdout
from dataclasses import fields, replace
import errno
from io import StringIO
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from renewmargin.__main__ import main
from renewmargin.config import load_scenario
from renewmargin.report import Report, validate_hours, validate_overrides


ROOT = Path(__file__).resolve().parents[1]
VALID = ROOT / "examples/adjusted.json"
LATE = ROOT / "examples/late.json"


def command(*args):
    return [sys.executable, "-S", "-m", "renewmargin", *args]


def invoke(*args):
    return subprocess.run(command(*args), cwd=ROOT, timeout=10, capture_output=True)


class OutputTests(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.folder = Path(work.name)
        self.file = self.folder / "rapport détaillé.json"

    def test_file_matches_stdout_for_each_format_and_verdict(self):
        self.check_combined_overrides()
        self.check_start_overrides()
        self.check_timing_overrides()
        self.check_threshold_overrides()
        for scenario, code in ((VALID, 0), (LATE, 1)):
            for mode in ([], ["--json"]):
                for durations in ([], ["--also-days", "90,45"]):
                    args = [scenario, *mode, *durations, "--plan", "--attempts", "--compare"]
                    with self.subTest(args=args):
                        baseline = invoke(*args)
                        saved = invoke(*args, "--output", self.file)
                        self.assertEqual((baseline.returncode, saved.returncode), (code, code))
                        self.assertFalse(saved.stdout or saved.stderr)
                        self.assertEqual(self.file.read_bytes(), baseline.stdout)
                        self.file.unlink()
                        report = Report(source=load_scenario(scenario), json=bool(mode),
                                        also_days=(90, 45) if durations else (),
                                        plan=True, attempts=True, compare=True)
                        for _ in range(2):
                            sink = StringIO()
                            self.assertIs(report.write(sink), code == 0)
                            expected = baseline.stdout.decode("utf-8").replace("\r\n", "\n")
                            self.assertEqual(sink.getvalue(), expected)

    def check_threshold_overrides(self):
        # A threshold changes acceptance and deadlines, never the timestamps.
        source = load_scenario(ROOT / "examples/boundary.json")
        for threshold, passed in ((0, True), (48, True), (49, False), (10**18 - 1, False)):
            with self.subTest(threshold=threshold):
                out = StringIO()
                report = Report(source=source, minimum_hours=threshold, json=True, compare=True,
                                plan=True, attempts=True)
                self.assertIs(report.write(out), passed)
                data = json.loads(out.getvalue())
                self.assertEqual(data["minimum_hours_override"], {"original": 48, "simulated": threshold})
                self.assertEqual(data["scenario"]["minimum_hours"], threshold)
                self.assertEqual(data["margin_hours"], 48)
                self.assertEqual(data["deployed_hour"], 1488)
                self.assertEqual(data["plan"]["shortfall_hours"], max(0, threshold - 48))
                self.assertIs(data["attempts"][0]["would_pass"], passed)
                self.assertIs(data["two_thirds"]["passed"], threshold <= 456)
                self.assertEqual(source.minimum_hours, 48)
        out = StringIO()
        expired = replace(source, deployment_hours=96)
        self.assertFalse(Report(source=expired, minimum_hours=0, json=True, plan=True).write(out))
        data = json.loads(out.getvalue())
        self.assertEqual(data["margin_hours"], 0)
        self.assertEqual(data["plan"]["shortfall_hours"], 1)
        self.assertEqual(data["plan"]["latest_deployment_hour"], 1535)

    def check_timing_overrides(self):
        source = load_scenario(LATE)
        for interval, delay, margin in ((9, 0, 51), (9, 3, 48), (9, 4, 47), (10, 0, 46)):
            with self.subTest(interval=interval, delay=delay):
                out = StringIO()
                report = Report(source=source, interval_hours=interval, deployment_hours=delay,
                                json=True, compare=True, plan=True, attempts=True)
                self.assertIs(report.write(out), margin >= 48)
                row = json.loads(out.getvalue())
                self.assertEqual(row["margin_hours"], margin)
                self.assertEqual(row["two_thirds"]["margin_hours"], margin + 408)
                self.assertEqual(row["plan"]["max_deployment_hours"], 3 if interval == 9 else None)
                self.assertEqual(row["attempts"][1]["hour"], 1440 + interval)
                self.assertEqual(row["interval_hours_override"], {"original": 24, "simulated": interval})
                self.assertEqual(row["deployment_hours_override"], {"original": 0, "simulated": delay})
        for key in ("interval_hours", "deployment_hours"):
            for value in (True, False, -1, 1.0, "1", 10**18):
                with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                    Report(source=source, **{key: value})
        with self.assertRaisesRegex(ValueError, "--interval-hours"):
            Report(source=source, interval_hours=0)
        validate_hours(None, 0)
        with self.assertRaisesRegex(ValueError, "--interval-hours"):
            validate_hours(0, None)
        with self.assertRaisesRegex(ValueError, "inconnu"):
            validate_overrides({"unknown": 1})
        for field in ("interval_hours", "deployment_hours", "failures", "first_attempt",
                      "minimum_hours", "validity_days"):
            for value in (False, -1, 10**18, "1"):
                with self.subTest(field=field, value=value):
                    with self.assertRaises(ValueError) as parsed:
                        validate_overrides({field: value})
                    with self.assertRaises(ValueError) as direct:
                        Report(source=source, **{field: value})
                    self.assertEqual(str(parsed.exception), str(direct.exception))

    def check_start_overrides(self):
        source = load_scenario(LATE)
        self.assertIsNone(Report(source=source).failure_override)
        combined = Report(source=source, first_attempt=60, failures=0)
        metadata = combined.overrides()
        metadata["failure_override"]["simulated"] = 99
        self.assertEqual(combined.failure_override, {"original": 5, "simulated": 0})
        self.assertEqual(combined.overrides()["first_attempt_override"], {"original": 60, "simulated": 60})
        for start, margin in ((0, 1416), (57, 48), (58, 24), (60, -24), ("two_thirds", 384)):
            for summary in (False, True):
                with self.subTest(start=start, summary=summary):
                    report = Report(source=source, first_attempt=start, json=True, summary=summary)
                    out = StringIO()
                    self.assertIs(report.write(out), margin >= 48)
                    data = json.loads(out.getvalue())
                    self.assertEqual(data["first_attempt_override"], {"original": 60, "simulated": start})
                    self.assertEqual(data["minimum_margin_hours" if summary else "margin_hours"], margin)
                    self.assertNotIn("failure_override", data)
                    self.assertEqual(source.first_attempt, 60)

    def check_combined_overrides(self):
        """Check each simulation against a temporary copy with those inputs."""
        edited = self.folder / "copy.json"
        variants = [{"failures": n} for n in (0, 2, 3, 5, 19, 20)]
        variants.extend([
            {"validity_days": 1}, {"validity_days": 64}, {"validity_days": 10**18 - 1},
            {"validity_days": 21, "first_attempt": "two_thirds", "failures": 5},
            {"validity_days": 67, "first_attempt": 60, "failures": 5, "interval_hours": 24,
             "deployment_hours": 1, "minimum_hours": 47},
            {"failures": 0, "first_attempt": 0},
            {"failures": 3, "first_attempt": 59},
            {"failures": 5, "first_attempt": "two_thirds"},
            {"failures": 2, "first_attempt": 10**18 - 1},
            {"interval_hours": 9}, {"deployment_hours": 0},
            {"minimum_hours": 0}, {"minimum_hours": 47}, {"minimum_hours": 10**18 - 1},
            {"first_attempt": 60, "failures": 5, "interval_hours": 9,
             "deployment_hours": 3, "minimum_hours": 49},
            {"interval_hours": 9, "deployment_hours": 3},
            {"first_attempt": "two_thirds", "failures": 7, "interval_hours": 11, "deployment_hours": 4},
            {"first_attempt": 0, "failures": 0, "interval_hours": 10**18 - 1, "deployment_hours": 0},
        ])
        for name in ("late", "adjusted", "below", "expiry"):
            source = ROOT / "examples" / f"{name}.json"
            original = json.loads(source.read_bytes())
            for changes in variants:
                overrides = []
                for field, value in changes.items():
                    overrides.extend(["--" + field.replace("_", "-"), str(value)])
                edited.write_text(json.dumps(original | changes), encoding="utf-8")
                for flags in (["--summary"], ["--plan", "--attempts"]):
                    with self.subTest(name=name, changes=changes, flags=flags):
                        options = ["--json", "--compare", "--also-days", "90,45", *flags]
                        with redirect_stdout(StringIO()) as out, redirect_stderr(StringIO()) as err:
                            expected = main([str(edited), *options])
                            actual = main([str(source), *overrides, *options,
                                           "--output", str(self.file)])
                        self.assertEqual(err.getvalue(), "")
                        self.assertIn(expected, (0, 1))
                        self.assertEqual(actual, expected)
                        report = Report(source=load_scenario(source), **changes,
                                        json=True, compare=True, also_days=(90, 45),
                                        summary="--summary" in flags, plan="--plan" in flags,
                                        attempts="--attempts" in flags)
                        sink = StringIO()
                        self.assertIs(report.write(sink), expected == 0)
                        self.assertEqual(sink.getvalue(), self.file.read_text(encoding="utf-8"))
                        self.assertEqual(vars(report.source), original)
                        saved = json.loads(self.file.read_bytes())
                        self.file.unlink()
                        for index, item in enumerate(saved.get("results", [saved])):
                            for field, value in changes.items():
                                key = "failure_override" if field == "failures" else field + "_override"
                                if field == "validity_days" and index:
                                    self.assertNotIn(key, item)
                                    continue
                                self.assertEqual(item.pop(key), {"original": original[field], "simulated": value})
                        self.assertEqual(saved, json.loads(out.getvalue()))
            self.assertEqual(json.loads(source.read_bytes()), original)

    def test_scenario_and_prior_reports_cannot_be_overwritten(self):
        scenario = self.folder / "scenario.json"
        scenario.write_bytes(VALID.read_bytes())
        self.file.write_bytes(b"synthetic report")
        for path in (scenario, self.file):
            with self.subTest(path=path):
                before = path.read_bytes()
                run = invoke(scenario, "--output", path, "--json")
                self.assertEqual(run.returncode, 3)
                self.assertFalse(run.stdout)
                self.assertIn("existe", json.loads(run.stderr)["error"])
                self.assertEqual(path.read_bytes(), before)

    def test_invalid_last_duration_and_invalid_scenario_create_nothing(self):
        for raw in (b"", b'{"synthetic_private":', b"\xff", VALID.read_bytes() + b"{}",
                    VALID.read_bytes().ljust(65537), b'{"failures":1,"failures":2}'):
            with self.subTest(size=len(raw)):
                run = subprocess.run(
                    command("--stdin", "--json", "--output", self.file), cwd=ROOT, timeout=10,
                    input=raw, capture_output=True,
                )
                self.assertEqual(run.returncode, 2)
                self.assertFalse(run.stdout)
                self.assertFalse(self.file.exists())
                self.assertEqual(set(json.loads(run.stderr)), {"error"})
                self.assertNotIn(b"synthetic_private", run.stderr)
        source = load_scenario(VALID)
        for field in fields(source):
            for value in (10**18, 10**4400):
                oversized = replace(source, **{field.name: value})
                with self.subTest(field=field.name, at_limit=value == 10**18), \
                        self.assertRaisesRegex(ValueError, field.name):
                    Report(source=oversized, also_days=(90,), json=True, failures=0)
        # Derived quantities can legitimately exceed the input digit cap.
        maximum = 10**18 - 1
        large = replace(source, failures=maximum, interval_hours=maximum)
        sink = StringIO()
        self.assertFalse(Report(source=large, json=True, attempts=True).write(sink))
        data = json.loads(sink.getvalue())
        self.assertEqual(data["success_hour"], source.first_day * 24 + maximum**2)
        self.assertEqual(data["attempts"][-1]["number"], maximum + 1)
        for invalid in ({"also_days": (90, 45, 45)}, {"also_days": (64,)},
                        {"validity_days": 0}, {"validity_days": 90, "also_days": (45, 90)},
                        {"also_days": (True,)}, {"also_days": (0,)}, {"also_days": (10**18,)},
                        {"failures": -1}, {"failures": False}, {"failures": 10**18},
                        {"first_attempt": -1}, {"first_attempt": False}, {"first_attempt": 10**18},
                        {"first_attempt": "57"}, {"first_attempt": "other"}, {"first_attempt": 57.0},
                        {"summary": True, "plan": True}, {"summary": True, "attempts": True}):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                Report(source=source, **invalid)
        for invalid in ({"also_days": [45]}, {"json": 1}, {"compare": "false"}):
            with self.subTest(invalid=invalid), self.assertRaises(TypeError):
                Report(source=source, **invalid)
        with self.assertRaises(TypeError):
            Report(source=None)
        broken = self.folder / "bad-count.json"
        # A supplied count must never repair a missing or malformed input implicitly.
        original = json.loads(VALID.read_bytes())
        for value in (None, -1, True, 2.5, "57", "invalid", 10**18):
            data = original | {"first_attempt": value}
            if value is None:
                del data["first_attempt"]
            broken.write_text(json.dumps(data), encoding="utf-8")
            with self.subTest(start=value):
                run = invoke(broken, "--first-attempt", "57", "--output", self.file, "--json")
                self.assertEqual(run.returncode, 2)
                self.assertFalse(run.stdout)
                self.assertIn("error", json.loads(run.stderr))
                self.assertFalse(self.file.exists())
        for value in (None, -1, True, 2.5, "2", 10**18):
            data = original.copy()
            if value is None:
                del data["failures"]
            else:
                data["failures"] = value
            broken.write_text(json.dumps(data), encoding="utf-8")
            with self.subTest(value=value):
                run = invoke(broken, "--failures", "0", "--output", self.file, "--json")
                self.assertEqual(run.returncode, 2)
                self.assertFalse(run.stdout)
                self.assertIn("error", json.loads(run.stderr))
                self.assertFalse(self.file.exists())
        for args in ([VALID, "--also-days", "63..65"], [VALID, "--also-days", "1..367"],
                     [VALID, "--also-days", "90,45,045"], [ROOT / "examples/invalid.json"],
                     [VALID, "--failures", "2,3"], [VALID, "--failures", "0", "--failures=1"],
                     [VALID, "--failures=0", "--also-days", "45,045"],
                     [VALID, "--also-days", "90,45,045", "--summary"],
                     [VALID, "--summary", "--plan"], [VALID, "--attempts", "--summary"]):
            with self.subTest(args=args):
                run = invoke(*args, "--output", self.file, "--json")
                self.assertEqual(run.returncode, 2)
                self.assertFalse(run.stdout)
                self.assertIn("error", json.loads(run.stderr))
                self.assertFalse(self.file.exists())

    def test_empty_missing_or_repeated_option_is_rejected(self):
        for args in (["--output="], ["--output"], ["--output", self.file, "--output", self.file]):
            with self.subTest(args=args):
                run = invoke(VALID, "--json", *args)
                self.assertEqual(run.returncode, 2)
                self.assertIn("--output", json.loads(run.stderr)["error"])
                self.assertFalse(self.file.exists())

    def test_missing_parent_does_not_disclose_path(self):
        dest = self.folder / "synthetic" / "report"
        run = invoke(VALID, "--output", dest, "--json")
        self.assertEqual(run.returncode, 3)
        self.assertFalse(run.stdout)
        self.assertIn("dossier", json.loads(run.stderr)["error"])
        self.assertNotIn(b"synthetic", run.stderr)
        self.assertFalse(dest.parent.exists())

        # A regular file in place of a parent directory must remain intact.
        dest.parent.write_bytes(b"original")
        run = invoke(VALID, "--output", dest, "--json")
        self.assertEqual(run.returncode, 3)
        self.assertNotIn(b"synthetic", run.stderr)
        self.assertTrue(json.loads(run.stderr)["error"])
        self.assertEqual(dest.parent.read_bytes(), b"original")

        # A Python caller can supply a filename the shell cannot pass.
        for args in ([str(VALID)], [str(LATE)], ["--schema"]):
            with self.subTest(args=args), redirect_stderr(StringIO()) as err, \
                    redirect_stdout(StringIO()) as out:
                self.assertEqual(main([*args, "--output", "synthetic\0name", "--json"]), 3)
                self.assertFalse(out.getvalue())
                error = json.loads(err.getvalue())["error"]
                self.assertIn("destination", error)
                self.assertNotIn("synthetic", error)

        # Hosts map path failures differently. Exercise each errno directly.
        for number, hint in ((errno.ENOTDIR, "pas un dossier"), (errno.EROFS, "lecture seule"),
                             (errno.ENAMETOOLONG, "raccourcissez"), (errno.EISDIR, "nom de fichier")):
            failure = OSError(number, "synthetic", str(dest))
            with self.subTest(number=number), patch("builtins.open", side_effect=failure), \
                    redirect_stderr(StringIO()) as err, redirect_stdout(StringIO()) as out:
                self.assertEqual(main([str(VALID), "--output", str(dest), "--json"]), 3)
                self.assertFalse(out.getvalue())
                self.assertNotIn("synthetic", err.getvalue())
                self.assertIn(hint, json.loads(err.getvalue())["error"])

    def test_file_output_does_not_require_stdout(self):
        with redirect_stdout(StringIO()) as unexpected:
            for invalid in (None, object()):
                with self.subTest(stream=invalid), self.assertRaises(TypeError):
                    Report(source=load_scenario(VALID)).write(invalid)
            self.assertEqual(unexpected.getvalue(), "")
        with redirect_stdout(None):
            self.assertEqual(main([str(VALID), "--output", str(self.file)]), 0)
            sink = StringIO()
            self.assertTrue(Report(source=load_scenario(VALID)).write(sink))
        self.assertEqual(sink.getvalue(), self.file.read_text(encoding="utf-8"))
        self.assertIn("Émission", self.file.read_text(encoding="utf-8"))

    def check_short_writes(self):
        """Interrupt every chunk, including a separator or the final JSON delimiter."""
        class Capture(StringIO):
            def __init__(self, fail_at=None):
                super().__init__()
                self.fail_at = fail_at
                self.calls = 0

            def write(self, text):
                self.calls += 1
                return super().write(text[:-1] if self.calls == self.fail_at else text)

        for scenario in (VALID, LATE):
            for machine in (False, True):
                for days in ((), (90, 45)):
                    for summary in (False, True):
                        report = Report(source=load_scenario(scenario), failures=5,
                                        json=machine, compare=True, also_days=days,
                                        summary=summary, plan=not summary, attempts=not summary)
                        complete = Capture()
                        self.assertIs(report.write(complete), scenario == VALID)
                        self.assertGreater(complete.calls, 0)
                        for position in range(1, complete.calls + 1):
                            with self.subTest(report=report, position=position):
                                sink = Capture(position)
                                with self.assertRaises(OSError):
                                    report.write(sink)
                                self.assertEqual(sink.calls, position)
                                self.assertTrue(complete.getvalue().startswith(sink.getvalue()))
                                self.assertLess(sink.tell(), complete.tell())

    def test_write_and_close_failures_override_verdict(self):
        self.check_short_writes()
        for count in (0, 1, None, False, -1, 99999):
            with self.subTest(count=count), redirect_stdout(StringIO()) as stream, \
                    redirect_stderr(StringIO()) as err, patch.object(stream, "write", return_value=count) as write:
                self.assertEqual(main([str(VALID), "--json"]), 3)
                self.assertIn("rapport", json.loads(err.getvalue())["error"])
                write.assert_called_once()

        class FullDisk(StringIO):
            def __exit__(self, *exc):
                super().__exit__(*exc)
                raise OSError(errno.ENOSPC, "synthetic")

        with patch("builtins.open", return_value=FullDisk()) as create, \
                redirect_stderr(StringIO()) as err, redirect_stdout(StringIO()) as out:
            self.assertEqual(main([str(LATE), "--json", "--output", str(self.file)]), 3)
            create.assert_called_once_with(str(self.file), "x", encoding="utf-8")
        self.assertFalse(out.getvalue())
        self.assertIn("espace", json.loads(err.getvalue())["error"])

    def test_concurrent_writers_leave_one_complete_report(self):
        def start(case):
            return subprocess.Popen(command(case, "--json", "--output", self.file),
                                    cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.PIPE)

        with start(VALID) as a, start(LATE) as b:
            results = [proc.communicate(timeout=10) for proc in (a, b)]
            statuses = (a.returncode, b.returncode)
        self.assertIn(statuses, ((0, 3), (3, 1)))
        loser = statuses.index(3)
        self.assertEqual(results[1 - loser], (b"", b""))
        self.assertIn("existe", json.loads(results[loser][1])["error"])
        winner = (VALID, LATE)[1 - loser]
        self.assertEqual(self.file.read_bytes(), invoke(winner, "--json").stdout)
