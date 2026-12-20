"""An automated caller must be able to parse every input failure."""

import json
from pathlib import Path
import subprocess
import sys
import unittest


ROOT = Path(__file__).resolve().parents[1]
VALID = "examples/adjusted.json"


def cli(*args):
    return subprocess.run([sys.executable, "-S", "-m", "renewmargin", *args],
                          cwd=ROOT, timeout=10, capture_output=True)


class DiagnosticsTests(unittest.TestCase):
    def test_bad_arguments_return_one_json_error(self):
        for args in (("--json",), (VALID, "--json", "--unknown"),
                     (VALID, "--also-days", "-1,2", "--json"),
                     ("--json", VALID, "--also-days"),
                     ("--json", VALID, "second.json"),
                     ("--js", "--json", VALID)):
            with self.subTest(args=args):
                run = cli(*args)
                self.assertEqual(run.returncode, 2)
                self.assertFalse(run.stdout)
                self.assertEqual(len(run.stderr.splitlines()), 1)
                error = json.loads(run.stderr)
                self.assertEqual(set(error), {"error"})
                self.assertTrue(error["error"])

    def test_unexpected_argument_cannot_insert_a_second_log_line(self):
        run = cli(VALID, "--json", "extra\nsecond line")
        self.assertEqual(run.returncode, 2)
        self.assertEqual(len(run.stderr.splitlines()), 1)
        self.assertIn("error", json.loads(run.stderr))

    def test_text_syntax_error_keeps_usage(self):
        run = cli(VALID, "--unknown")
        self.assertEqual(run.returncode, 2)
        self.assertIn(b"--also-days", run.stderr)
        self.assertFalse(run.stdout)

    def test_explanation_still_available_with_json(self):
        run = cli("--json", "--help")
        self.assertEqual(run.returncode, 0)
        self.assertIn(b"--also-days", run.stdout)
        self.assertFalse(run.stderr)

    def test_double_dash_ends_option_parsing(self):
        run = cli(VALID, "--", "--json")
        self.assertEqual(run.returncode, 2)
        self.assertIn(b"--also-days", run.stderr)

    def test_scenario_keys_never_fill_logs_or_echo_unknown_fields(self):
        import tempfile

        cases = [
            ({"synthetic_" + "x" * 64000: 0}, "champ inconnu en position 1"),
            ({"failures": 0, "synthetic_\n": 0}, "champ inconnu en position 2"),
            ('{"synthetic_":1,"synthetic_":0}', "clé répétée en position 2"),
            ('{"failures":1,"failures":0}', "clé répétée failures"),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "scenario.json"
            for data, expected in cases:
                raw = data if isinstance(data, str) else json.dumps(data)
                path.write_text(raw, encoding="utf-8")
                for flags in ([], ["--json"]):
                    with self.subTest(expected=expected, flags=flags):
                        run = cli(path, *flags)
                        self.assertEqual(run.returncode, 2)
                        self.assertEqual(run.stdout, b"")
                        self.assertLess(len(run.stderr), 160)
                        self.assertEqual(len(run.stderr.splitlines()), 1)
                        self.assertNotIn(b"synthetic_", run.stderr)
                        message = (json.loads(run.stderr)["error"] if flags
                                   else run.stderr.decode())
                        self.assertIn(expected, message)

    def test_interrupted_output_is_not_a_schedule_rejection(self):
        import os

        # No reader is present, even when the child starts writing immediately.
        for args in ((VALID,), ("examples/late.json", "--json"),
                     (VALID, "--json", "--also-days", ",".join(map(str, range(100, 301))))):
            with self.subTest(args=args):
                reader, writer = os.pipe()
                os.close(reader)
                with os.fdopen(writer, "wb") as stream:
                    run = subprocess.run(
                        [sys.executable, "-S", "-m", "renewmargin", *args],
                        cwd=ROOT, timeout=10, stdout=stream, stderr=subprocess.PIPE,
                    )
                self.assertEqual(run.returncode, 3, run.stderr)
                self.assertEqual(len(run.stderr.splitlines()), 1)
                message = (json.loads(run.stderr)["error"] if "--json" in args
                           else run.stderr.decode())
                self.assertIn("rapport", message)
                self.assertNotIn("Traceback", message)

    def test_output_failure_preserves_caller_stream_and_redacts_os_details(self):
        from contextlib import redirect_stderr, redirect_stdout
        from io import StringIO
        from unittest.mock import patch
        from renewmargin.__main__ import main

        for method in ("write", "flush"):
            out, err = StringIO(), StringIO()
            failure = OSError(28, "synthetic failure", "synthetic-path")
            with self.subTest(method=method), patch.object(out, method, side_effect=failure), \
                    redirect_stderr(err), redirect_stdout(out):
                self.assertEqual(main([str(ROOT / VALID), "--json"]), 3)
                self.assertFalse(out.closed)
                error = json.loads(err.getvalue())["error"]
                self.assertNotIn("synthetic", error)
                self.assertIn("espace", error)

    def test_no_stdout_does_not_turn_into_a_success(self):
        from contextlib import redirect_stderr, redirect_stdout
        from io import StringIO
        from renewmargin.__main__ import main

        closed = StringIO()
        closed.close()
        for out in (closed, None):
            with self.subTest(out=out), redirect_stderr(StringIO()) as err, redirect_stdout(out):
                self.assertEqual(main([str(ROOT / VALID), "--json"]), 3)
                self.assertIn("rapport", json.loads(err.getvalue())["error"])
