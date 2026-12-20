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
