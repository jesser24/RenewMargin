import json
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# Expected return code, signed hours, first day, deployment hour
CASES = {
    "control": (0, 600, 60, 1560),
    "late": (1, -24, 60, 1560),
    "adjusted": (0, 384, 43, 1152),
    "short": (0, 240, 30, 840),
    "boundary": (0, 48, 60, 1488),
    "below": (1, 47, 60, 1489),
    "expiry": (1, 0, 60, 1536),
    "invalid": (2, None, None, None),
}


def invoke(name, *options):
    return subprocess.run(
        [sys.executable, "-X", "utf8", "-m", "renewmargin",
         f"examples/{name}.json", *options],
        cwd=ROOT, capture_output=True, timeout=10,
    )


class CommandTests(unittest.TestCase):
    def test_examples_are_reproducible(self):
        for name, (status, margin, first, deployed) in CASES.items():
            for flags in ([], ["--json"]):
                with self.subTest(case=name, flags=flags):
                    run = invoke(name, *flags)
                    again = invoke(name, *flags)
                    self.assertEqual(run.returncode, status)
                    self.assertEqual((run.returncode, run.stdout, run.stderr),
                                     (again.returncode, again.stdout, again.stderr))
                    if status == 2:
                        self.assertEqual(run.stdout, b"")
                        self.assertIn(b"deployment_hours", run.stderr)
                        if flags:
                            self.assertIn("error", json.loads(run.stderr))
                        continue
                    self.assertEqual(run.stderr, b"")
                    if flags:
                        data = json.loads(run.stdout)
                        self.assertEqual(data["margin_hours"], margin)
                        self.assertEqual(data["first_hour"], first * 24)
                        self.assertEqual(data["deployed_hour"], deployed)
                        self.assertIs(data["passed"], status == 0)
                    else:
                        output = run.stdout.decode()
                        self.assertIn(f"Marge {margin:+d} h", output)
                        self.assertIn("ÉCHEC" if status else "OK", output)
                        if margin < 0:
                            self.assertIn("retard de 24 h", output)

    def test_comparison_does_not_hide_failure(self):
        run = invoke("late", "--compare", "--json")
        self.assertEqual(run.returncode, 1)
        data = json.loads(run.stdout)
        self.assertTrue(data["two_thirds"]["passed"])
        self.assertFalse(data["passed"])
        self.assertEqual(data["gain_hours"], 408)

    def test_missing_file(self):
        run = invoke("missing", "--json")
        self.assertEqual(run.returncode, 2)
        self.assertEqual(run.stdout, b"")
        self.assertIn("error", json.loads(run.stderr))

    def test_comparison_text(self):
        run = invoke("late", "--compare")
        self.assertEqual(run.returncode, 1)
        self.assertIn(b"Variation de marge +408 h", run.stdout)

    def test_offline_demo(self):
        script = """
import runpy
import sys
def deny_network(event, args):
    if event.startswith("socket."):
        raise AssertionError(event)
sys.addaudithook(deny_network)
sys.argv = ["renewmargin", "examples/adjusted.json", "--json", "--compare"]
runpy.run_module("renewmargin", run_name="__main__")
"""
        run = subprocess.run([sys.executable, "-S", "-c", script], cwd=ROOT,
                             capture_output=True, timeout=10)
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(json.loads(run.stdout)["gain_hours"], 0)
