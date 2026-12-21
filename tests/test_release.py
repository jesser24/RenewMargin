"""Prove that the offline release gate fails closed on regressions."""

from contextlib import redirect_stdout
from functools import partial
from io import StringIO
import json
import os
from pathlib import Path
from subprocess import CompletedProcess, TimeoutExpired, run as run_command
import sys
import tempfile
from unittest import TestCase
from unittest.mock import patch

from tools import check_release as gate


def result(code, out=b"", err=b""):
    return CompletedProcess([], code, stdout=out, stderr=err)


def example(name, *, detailed=True):
    """Capture a complete CLI report before mutating individual fields."""
    flags = ["--json", "--compare", "--plan", "--attempts"] if detailed else []
    return run_command([sys.executable, "-S", "-m", "renewmargin", f"examples/{name}.json", *flags],
                       cwd=gate.ROOT, capture_output=True, timeout=10)


def suite_counts(**changes):
    modules = dict.fromkeys(gate.REQUIRED_MODULES, 1)
    modules.update(changes)
    return {"tests": sum(modules.values()), "tests_by_module": modules,
            "skipped": 0, "expected_failures": 0}


class ReleaseTests(TestCase):
    def test_import_root_cannot_expand_into_several_paths(self):
        with patch.object(gate, "ROOT", Path("one" + os.pathsep + "two")), \
                self.assertRaisesRegex(gate.CheckError, "Move the checkout"):
            gate.child_environment()

    def test_source_has_explicit_import_root_even_outside_checkout(self):
        with tempfile.TemporaryDirectory(prefix="other checkout ") as tmp:
            (Path(tmp) / "renewmargin.py").write_text("raise SystemExit(99)\n", encoding="utf-8")
            with patch.dict(os.environ, PYTHONPATH=tmp, PYTHONSAFEPATH="1"):
                run = gate.execute(
                    [sys.executable, "-S", "-m", "renewmargin",
                     gate.ROOT / "examples/adjusted.json", "--json"], Path(tmp)
                )
                self.assertEqual(os.environ["PYTHONPATH"], tmp)
            self.assertEqual(run.returncode, 0, run.stderr)
            self.assertEqual(json.loads(run.stdout)["margin_hours"], 384)
            command = [sys.executable, "-S", "-m", "renewmargin", "--stdin", "--json"]
            payload = (gate.ROOT / "examples/adjusted.json").read_bytes()
            piped = gate.execute(command, Path(tmp), payload=payload)
            self.assertEqual((piped.returncode, piped.stdout, piped.stderr), (0, run.stdout, b""))
            empty = gate.execute(command, Path(tmp))
            self.assertEqual((empty.returncode, empty.stdout), (2, b""))

    def test_test_runner_passes_only_project_imports_to_nested_commands(self):
        summary = suite_counts()
        with patch.dict(os.environ, PYTHONPATH="external", PYTHONHOME="other", PYTHONVERBOSE="1"), \
                patch.object(gate.subprocess, "run", return_value=result(0, json.dumps(summary))) as call:
            gate.run_tests()
        env = call.call_args.kwargs["env"]
        self.assertEqual(call.call_args.kwargs["stdin"], gate.subprocess.DEVNULL)
        self.assertEqual(env["PYTHONPATH"], str(gate.ROOT))
        self.assertEqual(env["PYTHONSAFEPATH"], "1")
        self.assertNotIn("PYTHONHOME", env)
        self.assertNotIn("PYTHONVERBOSE", env)

    def test_late_report_requires_correct_attempts_timeline_and_plan(self):
        valid = example("late")
        gate.check_response("late", valid, True)
        self.check_attempt_mutations(valid)
        self.check_timing_mutations(valid)
        self.check_plan_and_comparison_mutations(valid)

    def check_attempt_mutations(self, valid):
        for alternative in (False, True):
            for change in ({"number": 2}, {"hour": -1}, {"succeeded": 0},
                           {"margin_if_success_hours": 48.0}, {"would_pass": False}):
                data = json.loads(valid.stdout)
                report = data["two_thirds"] if alternative else data
                report["attempts"][2].update(change)
                with self.subTest(alternative=alternative, change=change):
                    with self.assertRaisesRegex(gate.CheckError, "attempt 3"):
                        gate.check_response("late", result(1, json.dumps(data)), True)
        rows = json.loads(valid.stdout)["attempts"]
        for change in ({"omitted_attempts": False}, {"omitted_attempts": 1},
                       {"attempts": None}, {"attempts": rows[:-1]}, {"attempts": rows[::-1]},
                       {"attempts": [None, *rows[1:]]}, {"attempts": rows + rows[:1]}):
            with self.subTest(change=change), self.assertRaisesRegex(gate.CheckError, "attempt"):
                altered = json.loads(valid.stdout) | change
                gate.check_response("late", result(1, json.dumps(altered)), True)

    def check_timing_mutations(self, valid):
        for field in ("latest_success_hour", "latest_deployment_hour", "first_hour",
                      "success_hour", "deployed_hour", "expiry_hour", "late_hours"):
            for alternative in (False, True):
                for value in (-1, 0.0, False, None, "missing"):
                    data = json.loads(valid.stdout)
                    report = data["two_thirds"] if alternative else data
                    target = report["plan"] if field.startswith("latest_") else report
                    if value == "missing":
                        del target[field]
                    else:
                        target[field] = float(target[field]) if type(value) is float else value
                    with self.subTest(field=field, alternative=alternative, value=value):
                        with self.assertRaisesRegex(gate.CheckError, field):
                            gate.check_response("late", result(1, json.dumps(data)), True)

    def check_plan_and_comparison_mutations(self, valid):
        for name in ("late", "boundary", "below"):
            sample = valid if name == "late" else example(name)
            for alternative in (False, True):
                for field in ("latest_start_day", "max_failures", "max_deployment_hours"):
                    for value in ("missing", False, 999, 0.0):
                        data = json.loads(sample.stdout)
                        plan = (data["two_thirds"] if alternative else data)["plan"]
                        if value == "missing":
                            del plan[field]
                        else:
                            plan[field] = value
                        with self.subTest(case=name, alternative=alternative, field=field, value=value):
                            with self.assertRaisesRegex(gate.CheckError, field):
                                gate.check_response(name, result(sample.returncode, json.dumps(data)), True)
        for field in (b'"passed"', b'"min_validity_days"'):
            raw = valid.stdout.replace(field, field + b': null, ' + field)
            with self.subTest(field=field), self.assertRaisesRegex(gate.CheckError, "duplicate"):
                gate.check_response("late", result(1, raw), True)
        for change in ({"gain_hours": 407}, {"gain_hours": 408.0}, {"two_thirds": None},
                       {"two_thirds": {"passed": False, "margin_hours": 384}},
                       {"two_thirds": {"passed": True, "margin_hours": 385}}):
            with self.subTest(change=change), self.assertRaisesRegex(gate.CheckError, "comparison"):
                run = result(1, json.dumps(json.loads(valid.stdout) | change))
                gate.check_response("late", run, True)
        for interval in (None, 0, 9.0, 10):
            with self.subTest(interval=interval), self.assertRaisesRegex(gate.CheckError, "interval"):
                data = json.loads(valid.stdout)
                data["plan"]["max_interval_hours"] = interval
                gate.check_response("late", result(1, json.dumps(data)), True)
        for value in (66, 67.0, None):
            with self.subTest(days=value), self.assertRaisesRegex(gate.CheckError, "minimum"):
                data = json.loads(valid.stdout)
                data["plan"]["min_validity_days"] = value
                gate.check_response("late", result(1, json.dumps(data)), True)
        for field, value in (("max_interval_hours", 9), ("shortfall_hours", 72),
                             ("shortfall_hours", False), ("min_validity_days", 67)):
            data = json.loads(valid.stdout)
            data["two_thirds"]["plan"][field] = value
            with self.subTest(field=field, value=value), self.assertRaisesRegex(
                    gate.CheckError, "late two-thirds"):
                gate.check_response("late", result(1, json.dumps(data)), True)

    def test_text_must_give_correct_signed_margin_and_verdict(self):
        report = example("late", detailed=False).stdout.decode().replace("\r\n", "\n")
        for ending in ("\n", "\r\n"):
            gate.check_response("late", result(1, report.replace("\n", ending).encode()), False)
        for wrong in (report.replace("ÉCHEC", "OK"), report.replace("-24", "+24"),
                      report.replace("24 h)", "1 h)"), report + "OK\n", "unrelated",
                      report.splitlines()[-1] + "\n", report.replace("J+65", "J+64"),
                      report.replace("Échecs 5", "Échecs 4"), "extra\n" + report, report.rstrip()):
            with self.subTest(wrong=wrong), self.assertRaisesRegex(gate.CheckError, "text"):
                gate.check_response("late", result(1, wrong.encode()), False)

    def test_text_input_error_identifies_negative_deployment(self):
        for message in (b"file missing", b"deployment_hours"):
            with self.subTest(message=message), self.assertRaisesRegex(gate.CheckError, "diagnostic"):
                gate.check_response("invalid", result(2, err=message), False)

    def test_rejects_bad_verdict_margin_and_stream(self):
        baseline = example("late").stdout.decode("utf-8")
        for encoding in ("utf-16", "utf-32", "utf-8-sig"):
            with self.subTest(encoding=encoding), self.assertRaisesRegex(gate.CheckError, "JSON"):
                gate.check_response("late", result(1, baseline.encode(encoding)), True)
        for alternative in (False, True):
            for kind in ("report", "plan", "attempt"):
                data = json.loads(baseline)
                report = data["two_thirds"] if alternative else data
                target = {"report": report, "plan": report["plan"], "attempt": report["attempts"][0]}
                target[kind]["failure_override"] = {"original": 5, "simulated": 3}
                with self.subTest(kind=kind, alternative=alternative):
                    with self.assertRaisesRegex(gate.CheckError, f"unexpected {kind}") as error:
                        gate.check_response("late", result(1, json.dumps(data)), True)
                    self.assertNotIn("failure_override", str(error.exception))
        for run in (result(0, b"{}"), result(1, b'{"passed":true,"margin_hours":-24}'),
                    result(1, b'{"passed":false,"margin_hours":24}'),
                    result(1, b"{}", b"warning"), result(1), result(1, b"[]")):
            with self.subTest(run=run), self.assertRaises(gate.CheckError):
                gate.check_response("late", run, True)

    def test_requires_invalid_scenario_diagnostic(self):
        expected = "deployment_hours exige un entier >= 0"
        gate.check_response("invalid", result(2, err=json.dumps({"error": expected})), True)
        for error in (b"{}", b'{"error":["deployment_hours"]}',
                      b'{"error":"other","error":"deployment_hours exige un entier >= 0"}',
                      b'{"error":"deployment_hours"}', b'{"error":"unknown deployment_hours"}',
                      json.dumps({"error": expected, "path": "synthetic.json"}),
                      json.dumps({"error": expected + " synthetic.json"})):
            with self.subTest(error=error), self.assertRaises(gate.CheckError):
                gate.check_response("invalid", result(2, err=error), True)

    def test_margin_is_an_integer_even_at_expiry(self):
        for value in (False, 0.0, "0", None):
            output = json.dumps({"passed": False, "margin_hours": value})
            with self.subTest(value=value), self.assertRaises(gate.CheckError):
                gate.check_response("expiry", result(1, output), True)
        fixture = example("expiry")
        gate.check_response("expiry", fixture, True)
        for plan in (None, {}, {"max_interval_hours": 0}):
            with self.subTest(plan=plan), self.assertRaisesRegex(gate.CheckError, "interval"):
                data = json.loads(fixture.stdout) | {"plan": plan}
                gate.check_response("expiry", result(1, json.dumps(data)), True)

    def test_acceptance_files_and_reported_inputs(self):
        self.assertEqual(set(gate.EXPECTED_DETAILS), set(gate.EXPECTED) - {"invalid"})
        self.assertEqual(set(gate.EXPECTED_DEADLINES), set(gate.EXPECTED_DETAILS))
        self.assertEqual(set(gate.CALENDARS), set(gate.EXPECTED_DETAILS))
        # Local copies alongside these fixtures must not affect the suite.
        for name in gate.EXPECTED:
            with self.subTest(name=name):
                self.assertTrue((gate.ROOT / "examples" / f"{name}.json").is_file())
        # A fixed day 60 and the relative rule currently give identical timelines at 90 days.
        # A report that exchanges them would lead to the wrong choice at another lifetime.
        for name, changes in (
            ("control", ({"first_attempt": "two_thirds"}, {"interval_hours": 24.0},
                         {"validity_days": 64}, {"minimum_hours": 0})),
            ("adjusted", ({"first_attempt": 43}, {"deployment_hours": False})),
            ("below", ({"failures": False}, {"deployment_hours": 48}, {"synthetic": 1})),
        ):
            run = example(name)
            data = json.loads(run.stdout)
            edited = [data["scenario"] | change for change in changes]
            for scenario in [None, [], {}, *edited]:
                with self.subTest(name=name, scenario=scenario):
                    changed = result(run.returncode, json.dumps(data | {"scenario": scenario}))
                    with self.assertRaisesRegex(gate.CheckError, "scenario"):
                        gate.check_response(name, changed, True)

    def test_different_portable_output_stops_release(self):
        # Both conventions are valid separately, but the two builds must agree byte for byte.
        report = example("control", detailed=False).stdout.replace(b"\r\n", b"\n")
        with patch.object(gate, "execute", side_effect=[
            result(0), result(0, report), result(0, report.replace(b"\n", b"\r\n"))
        ]), self.assertRaisesRegex(gate.CheckError, "differs"):
            gate.check_examples(gate.ROOT)

    def test_second_run_must_match_exit_and_both_streams(self):
        baseline = example("control", detailed=False)
        for target, prefix in (("source", []), ("portable", [baseline])):
            with self.subTest(target=target), patch.object(
                    gate, "execute", side_effect=[result(0), *prefix, result(1, b"private")]
            ), self.assertRaisesRegex(gate.CheckError, rf"control \({target}\).*expected exit") as caught:
                gate.check_examples(gate.ROOT)
            self.assertNotIn("private", str(caught.exception))
        for label, index in (("source", 2), ("portable", 3)):
            for changed in (result(1, baseline.stdout), result(0, baseline.stdout + b" "),
                            result(0, baseline.stdout, b"warning")):
                runs = [baseline] * 4
                runs[index] = changed
                with self.subTest(target=label, changed=changed), patch.object(
                        gate, "execute", side_effect=[result(0), *runs]
                ), self.assertRaisesRegex(gate.CheckError, f"control: {label} text changed"):
                    gate.check_examples(gate.ROOT)

    def test_invalid_json_diagnostic_must_be_byte_identical(self):
        text = result(2, err="Entrée invalide — deployment_hours exige un entier >= 0\n".encode())
        data = result(2, err=b'{"error":"deployment_hours exige un entier >= 0"}\n')
        changed = result(2, err=data.stderr.replace(b":", b": "))
        with patch.object(gate, "EXPECTED", {"invalid": (2, None)}), patch.object(
                gate, "execute", side_effect=[result(0), *[text] * 8, data, data, data, changed]
        ), self.assertRaisesRegex(gate.CheckError, "invalid: portable JSON changed"):
            gate.check_examples(gate.ROOT)
        # A stable difference shared by both launchers still breaks file/pipe parity.
        with patch.object(gate, "EXPECTED", {"invalid": (2, None)}), patch.object(
                gate, "execute", side_effect=[result(0), *[text] * 8, *[data] * 4, *[changed] * 4]
        ), self.assertRaisesRegex(gate.CheckError, "invalid: stdin JSON differs"):
            gate.check_examples(gate.ROOT)

    def test_replays_same_commands_from_same_directories(self):
        self.check_fixture_integrity()
        self.check_summary_replays()
        schema = self.check_schema_export()
        text = example("control", detailed=False)
        data = example("control")
        with tempfile.TemporaryDirectory() as temp, patch.object(
                gate, "EXPECTED", {"control": (0, 600)}
        ), patch.object(gate, "execute", side_effect=[result(0)] + [text] * 8 + [data] * 8
                       + [schema] * 4) as run:
            self.assertEqual(gate.check_examples(Path(temp)), (5, 10))
            for call in run.call_args_list[-4:]:
                self.assertEqual(call.args[0][4:], ["--schema"])
                self.assertEqual(call.kwargs["payload"], b"")
            fixture = gate.ROOT / "examples/control.json"
            for start in (1, 5, 9, 13):
                source, portable, again, packaged = run.call_args_list[start:start + 4]
                self.assertEqual((source, portable), (again, packaged))
                self.assertEqual(source.args[1], gate.ROOT)
                self.assertEqual(portable.args[1], Path(temp))
                self.assertEqual(source.args[0][:4], [sys.executable, "-S", "-m", "renewmargin"])
                self.assertEqual(portable.args[0][:4], [sys.executable, "-I", "-S",
                                                       Path(temp) / gate.PORTABLE_PATH])
                self.assertEqual(source.args[0][4:], portable.args[0][4:])
                self.assertEqual("--json" in source.args[0], start >= 9)
                piped = start in (5, 13)
                self.assertEqual(source.args[0][4], "--stdin" if piped else fixture)
                for call in (source, portable):
                    self.assertEqual(call.kwargs["payload"], fixture.read_bytes() if piped else b"")

    def check_fixture_integrity(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "synthetic.json"
            original = b"{}".ljust(65536)
            path.write_bytes(original + b" ")
            with patch.object(gate, "compare_runs") as run, self.assertRaisesRegex(
                    gate.CheckError, "example too large"):
                gate.compare_inputs(Path(tmp), "case", [path], None)
            run.assert_not_called()
            for stage in ("file", "stdin"):
                path.write_bytes(original)

                def rewrite(folder, label, args, validate, *, payload=b""):
                    if args[0] == "--stdin":
                        self.assertEqual(payload, original)
                    if (args[0] == "--stdin") == (stage == "stdin"):
                        path.write_bytes(original[:-1] + b"\n")
                    return gate.Response(0, b"ok", b""), 2

                with self.subTest(stage=stage), patch.object(gate, "compare_runs", rewrite), \
                        self.assertRaisesRegex(gate.CheckError, f"changed during {stage}"):
                    gate.compare_inputs(Path(tmp), "case", [path], None)

    def check_schema_export(self):
        raw = (gate.ROOT / "docs/scenario.schema.json").read_bytes()
        data = json.loads(raw)
        gate.check_schema(result(0, json.dumps(data, sort_keys=True).encode()))
        data["properties"]["failures"]["minimum"] = False
        for bad in (result(1, raw), result(0, raw, b"warning"), result(0),
                    result(0, json.dumps(data).encode()), result(0, raw.decode().encode("utf-16")),
                    result(0, b'{"a":{"k":1,"k":1}}')):
            with self.subTest(status=bad.returncode), self.assertRaises(gate.CheckError):
                gate.check_schema(bad)
        return result(0, raw)

    def check_summary_mutations(self, validate, summary):
        """Detect a bad field even if both launchers reproduce it identically."""
        validate(summary)
        for altered in (result(1 - summary.returncode, summary.stdout),
                        result(summary.returncode, summary.stdout, b"warning")):
            with self.assertRaisesRegex(gate.CheckError, "streams"):
                validate(altered)

        def changed(data):
            return result(summary.returncode, json.dumps(data).encode())

        data = json.loads(summary.stdout)
        sections = [None] + [key for key, value in data.items() if isinstance(value, dict)]
        for section in sections:
            record = data[section] if section else data
            with self.subTest(section=section), self.assertRaises(gate.CheckError) as caught:
                record["synthetic-private"] = 0
                validate(changed(data))
            del record["synthetic-private"]
            self.assertNotIn("synthetic-private", str(caught.exception))
            for key, old in list(record.items()):
                with self.subTest(section=section, missing=key), self.assertRaises(gate.CheckError):
                    del record[key]
                    validate(changed(data))
                record[key] = old
                if isinstance(old, dict):
                    continue
                wrong_type = int(old) if type(old) is bool else float(old)
                wrong_value = not old if type(old) is bool else old + 1
                for replacement in (None, wrong_type, wrong_value):
                    with self.subTest(section=section, key=key, value=replacement):
                        record[key] = replacement
                        with self.assertRaisesRegex(gate.CheckError, key):
                            validate(changed(data))
                record[key] = old

    def check_summary_replays(self):
        text, detail = example("late", detailed=False), example("late")
        runs = [result(0)] + [text] * 8 + [detail] * 8
        expected_commands = [
            (["--also-days", "65..68", "--summary", "--json", "--compare"], gate.check_range_summary),
        ]
        for count in (2, 3):
            flags = ["--failures", str(count), "--also-days", "90", "--summary", "--json", "--compare"]
            expected_commands.append((flags, partial(gate.check_failure_summary, count)))
        for delay in (3, 4):
            flags = ["--validity-days", "21", "--also-days", "20,22", "--first-attempt", "13",
                     "--failures", "2", "--interval-hours", "9", "--deployment-hours", str(delay),
                     "--minimum-hours", "147", "--summary", "--json", "--compare"]
            expected_commands.append((flags, partial(gate.check_deployment_summary, delay)))

        fixture = gate.ROOT / "examples/late.json"
        first_summary = len(runs)
        for flags, validate in expected_commands:
            with self.subTest(flags=flags):
                summary = run_command([sys.executable, "-S", "-m", "renewmargin", fixture, *flags],
                                      cwd=gate.ROOT, capture_output=True, timeout=10)
                self.check_summary_mutations(validate, summary)
                runs.extend([summary] * 8)
        runs.extend([result(0, (gate.ROOT / "docs/scenario.schema.json").read_bytes())] * 4)
        with patch.object(gate, "EXPECTED", {"late": (1, -24)}), patch.object(
                gate, "execute", side_effect=runs) as replay:
            self.assertEqual(gate.check_examples(gate.ROOT), (15, 30))
            for index, (flags, _) in enumerate(expected_commands):
                start = first_summary + 8 * index
                for offset, call in enumerate(replay.call_args_list[start:start + 8]):
                    source = fixture if offset < 4 else "--stdin"
                    self.assertEqual(call.args[0][4:], [source, *flags])
                    self.assertEqual(call.kwargs["payload"], b"" if offset < 4 else fixture.read_bytes())

    def test_failed_tests_do_not_build(self):
        log = StringIO()
        with patch.object(gate.subprocess, "run", return_value=result(1)), \
                patch.object(gate, "check_examples") as build, redirect_stdout(log):
            self.assertEqual(gate.main(), 1)
            build.assert_not_called()
        self.assertIs(json.loads(log.getvalue())["ok"], False)

    def test_runtime_failures_identify_stage_without_exposing_arguments(self):
        for error, expected in (
            (TimeoutExpired(["python", "synthetic-private"], 180), "180 seconds"),
            (PermissionError(13, "denied", "synthetic-private"), "PermissionError"),
            (ValueError("synthetic-private"), "invalid data"),
        ):
            for stage in ("test suite", "portable build and examples"):
                with self.subTest(stage=stage, error=error), patch.object(
                    gate, "run_tests", side_effect=error if stage == "test suite" else None
                ), patch.object(gate, "check_examples", side_effect=error), \
                        redirect_stdout(StringIO()) as log:
                    self.assertEqual(gate.main(), 1)
                    response = json.loads(log.getvalue())
                    self.assertIs(response["ok"], False)
                    self.assertIn(stage, response["error"])
                    self.assertIn(expected, response["error"])
                    self.assertNotIn("synthetic", log.getvalue())

    def test_missing_invalid_example_fails_before_build(self):
        def available(path):
            return path.name != "invalid.json"

        with patch.object(gate.Path, "is_file", available), \
                patch.object(gate, "execute") as build, \
                self.assertRaisesRegex(gate.CheckError, "invalid.json"):
            gate.check_examples(gate.ROOT)
        build.assert_not_called()

    def test_other_input_error_is_not_the_negative_fixture(self):
        with self.assertRaises(gate.CheckError):
            gate.check_response("invalid", result(2, err=b'{"error":"missing file"}'), True)

    def test_missing_test_directory_is_not_a_pass(self):
        log = StringIO()
        with patch.object(gate.Path, "glob", return_value=iter(())), \
                redirect_stdout(log):
            self.assertEqual(gate.main(), 1)
        self.assertIn("No test modules", json.loads(log.getvalue())["error"])

    def test_incomplete_or_invalid_counts_stop_release(self):
        summary_text = json.dumps(suite_counts())
        for raw in ('{"skipped": 1, ' + summary_text[1:],
                    '{"extra": NaN, ' + summary_text[1:], "[" * 2000, b"\xff"):
            with self.subTest(raw=str(raw)[:25]), patch.object(
                    gate.subprocess, "run", return_value=result(0, raw)
            ), self.assertRaisesRegex(gate.CheckError, "test summary"):
                gate.run_tests()
        for summary in (
            {"tests": 0, "skipped": 0, "expected_failures": 0},
            {"tests": 2, "skipped": 1, "expected_failures": 0},
            {"tests": 2, "skipped": 0, "expected_failures": 1},
            {"tests": True, "skipped": 0, "expected_failures": 0},
            {"tests": 2, "skipped": -1, "expected_failures": 0},
            {"tests": 2},
            [],
        ):
            with self.subTest(summary=summary), patch.object(
                    gate.subprocess, "run", return_value=result(0, json.dumps(summary))
            ), patch.object(gate, "check_examples") as build, redirect_stdout(StringIO()) as log:
                self.assertEqual(gate.main(), 1)
                self.assertIs(json.loads(log.getvalue())["ok"], False)
                build.assert_not_called()

    def test_missing_module_stops_release_even_if_total_is_unchanged(self):
        for module in gate.REQUIRED_MODULES:
            summary = suite_counts()
            summary["tests_by_module"]["test_extra"] = summary["tests_by_module"].pop(module)
            with self.subTest(module=module), patch.object(
                    gate.subprocess, "run", return_value=result(0, json.dumps(summary))
            ), patch.object(gate, "check_examples") as build, redirect_stdout(StringIO()) as log:
                self.assertEqual(gate.main(), 1)
                self.assertIn(module, json.loads(log.getvalue())["error"])
                build.assert_not_called()

    def test_module_counts_must_be_positive_integers_and_match_total(self):
        valid = suite_counts()
        for summary in (
            suite_counts(test_cli=0), suite_counts(test_model=True), suite_counts(test_plan=-1),
            {**valid, "tests": valid["tests"] + 1}, {**valid, "tests_by_module": []},
        ):
            with self.subTest(summary=summary), patch.object(
                    gate.subprocess, "run", return_value=result(0, json.dumps(summary))
            ), self.assertRaises(gate.CheckError):
                gate.run_tests()

    def test_success_reports_measured_count(self):
        summary = suite_counts(test_extra=7)
        # Exercise the actual command matrix without recursively running the suite.
        with patch.object(gate, "execute", return_value=result(0)), patch.object(
                gate, "compare_runs", return_value=(gate.Response(0, b"", b""), 2)
        ) as runs:
            counts = gate.check_examples(gate.ROOT)
        self.assertEqual(counts, (runs.call_count, 2 * runs.call_count))
        guide = (gate.ROOT / "docs/livraison.md").read_text(encoding="utf-8")
        for field, value in zip(("examples", "comparisons", "repeat_checks"),
                                (len(gate.EXPECTED), *counts), strict=True):
            self.assertIn(f"| `{field}` | {value} |", guide)
        with patch.object(gate.subprocess, "run", return_value=result(0, json.dumps(summary))), \
                patch.object(gate, "check_examples", return_value=counts), \
                redirect_stdout(StringIO()) as log:
            self.assertEqual(gate.main(), 0)
            self.assertEqual(json.loads(log.getvalue()), {
                "ok": True, "tests": summary["tests"], "tests_by_module": summary["tests_by_module"],
                "examples": 8, "comparisons": 43, "repeat_checks": 86,
            })


class SuppliedArchiveTests(TestCase):
    def setUp(self):
        area = tempfile.TemporaryDirectory()
        self.addCleanup(area.cleanup)
        self.folder = Path(area.name)
        self.candidate = self.folder / "copie à vérifier.pyz"
        self.reference = self.folder / "reference.pyz"
        self.reference.write_bytes(b"synthetic build")

    def test_exact_copy_matches_without_modifying_input(self):
        expected = self.reference.read_bytes()
        self.candidate.write_bytes(expected)
        gate.verify_archive(self.candidate, self.reference)
        self.assertEqual(self.candidate.read_bytes(), expected)

        # A timestamp change is independent of size and content.
        with self.assertRaisesRegex(gate.CheckError, "changed during verification"):
            with gate._open_archive(self.candidate) as (stream, _):
                self.assertEqual(stream.read(), expected)
                os.utime(self.candidate, (1_600_000_000, 1_600_000_000))

    def test_truncation_change_and_extra_data_are_rejected(self):
        data = self.reference.read_bytes()
        for content in (b"", data[:-1], data[:-1] + b"X", data + b"\0"):
            self.candidate.write_bytes(content)
            with self.subTest(content=content), self.assertRaisesRegex(gate.CheckError, "differs"):
                gate.verify_archive(self.candidate, self.reference)
            self.assertEqual(self.candidate.read_bytes(), content)

    def test_missing_file_and_directory_cannot_match(self):
        for candidate in (self.candidate, self.folder):
            with self.subTest(path=candidate), self.assertRaisesRegex(gate.CheckError, "missing"):
                gate.verify_archive(candidate, self.reference)
            with patch.object(gate, "run_tests") as suite, redirect_stdout(StringIO()) as log:
                self.assertEqual(gate.main(["--verify-archive", str(candidate)]), 1)
                suite.assert_not_called()
                self.assertIn("missing", json.loads(log.getvalue())["error"])
                self.assertNotIn(str(candidate), log.getvalue())

    def test_unreadable_candidate_does_not_expose_os_message(self):
        self.candidate.write_bytes(b"test")
        with patch.object(Path, "stat", side_effect=PermissionError("synthetic-private")), \
                self.assertRaisesRegex(gate.CheckError, "Cannot read") as caught:
            gate.verify_archive(self.candidate, self.reference)
        self.assertNotIn("synthetic-private", str(caught.exception))

    def test_archive_option_compares_with_the_build_under_test(self):
        def examples(folder):
            app = folder / gate.PORTABLE_PATH
            app.parent.mkdir()
            app.write_bytes(self.reference.read_bytes())
            return 37, 74

        # A concurrent rebuild can produce identical bytes at the same path.
        def replace_copy(folder):
            alternate = self.folder / "replacement.pyz"
            alternate.write_bytes(self.reference.read_bytes())
            alternate.replace(self.candidate)
            return examples(folder)

        self.candidate.write_bytes(self.reference.read_bytes())
        with patch.object(gate, "run_tests", return_value={"example": 1}), \
                patch.object(gate, "check_examples", side_effect=replace_copy), \
                redirect_stdout(StringIO()) as log:
            self.assertEqual(gate.main(["--verify-archive", str(self.candidate)]), 1)
        failure = json.loads(log.getvalue())
        self.assertIn("changed during verification", failure["error"])
        self.assertNotIn("archive_matches", failure)
        self.assertEqual(self.candidate.read_bytes(), self.reference.read_bytes())

        for payload, expected in ((self.reference.read_bytes(), 0), (b"other", 1)):
            self.candidate.write_bytes(payload)
            with self.subTest(payload=payload), patch.object(
                    gate, "run_tests", return_value={"example": 1}
            ), patch.object(gate, "check_examples", side_effect=examples), \
                    redirect_stdout(StringIO()) as log:
                status = gate.main(["--verify-archive", str(self.candidate)])
                self.assertEqual(status, expected)
                response = json.loads(log.getvalue())
                self.assertIs(response["ok"], expected == 0)
                if expected == 0:
                    self.assertIs(response["archive_matches"], True)
                else:
                    self.assertNotIn("archive_matches", response)
                    self.assertIn("differs", response["error"])

    def test_bad_arguments_cannot_silently_disable_comparison(self):
        for args in (["--verify-archive"], ["--verify-archive", ""], ["--verify", "x"],
                     ["--verify-archive", "--help"], ["--verify-archive", "a", "b"]):
            with self.subTest(args=args), patch.object(gate, "run_tests") as suite, \
                    redirect_stdout(StringIO()) as log:
                self.assertEqual(gate.main(args), 1)
                self.assertIs(json.loads(log.getvalue())["ok"], False)
                suite.assert_not_called()
