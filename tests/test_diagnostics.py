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
