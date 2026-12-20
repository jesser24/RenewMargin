import json
import subprocess
import sys
import tempfile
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
        [sys.executable, "-S", "-X", "utf8", "-m", "renewmargin",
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
        # A local user may have created examples/missing.json.
        with tempfile.TemporaryDirectory() as tmp:
            run = subprocess.run(
                [sys.executable, "-S", "-m", "renewmargin", Path(tmp) / "missing.json", "--json"],
                cwd=ROOT, capture_output=True, timeout=10,
            )
        self.assertEqual(run.returncode, 2)
        self.assertEqual(run.stdout, b"")
        self.assertIn("introuvable", json.loads(run.stderr)["error"])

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

    def test_planning_limits_are_opt_in(self):
        normal = invoke("late", "--json")
        self.assertNotIn("plan", json.loads(normal.stdout))
        run = invoke("late", "--plan", "--compare", "--json")
        self.assertEqual(run.returncode, 1)
        data = json.loads(run.stdout)
        self.assertEqual(data["plan"], {
            "latest_start_day": 57, "max_failures": 2,
            "max_deployment_hours": None, "shortfall_hours": 72,
        })
        self.assertEqual(data["gain_hours"], 408)
        self.assertFalse(data["passed"])

    def test_impossible_retry_budget_is_null(self):
        run = invoke("below", "--plan", "--json")
        self.assertEqual(run.returncode, 1)
        data = json.loads(run.stdout)
        self.assertEqual(data["plan"], {
            "latest_start_day": 59, "max_failures": None,
            "max_deployment_hours": 48, "shortfall_hours": 1,
        })

    def test_plan_text_distinguishes_zero_from_infeasible(self):
        boundary = invoke("boundary", "--plan")
        self.assertEqual(boundary.returncode, 0)
        self.assertIn("Échecs tolérés à J+60 — 0", boundary.stdout.decode())
        below = invoke("below", "--plan")
        self.assertIn("même un succès immédiat", below.stdout.decode())

    def test_plan_rejects_invalid_input(self):
        run = invoke("invalid", "--plan", "--json")
        self.assertEqual(run.returncode, 2)
        self.assertIn("error", json.loads(run.stderr))
        self.assertEqual(run.stdout, b"")

    def test_redirected_french_output_preserves_exit_status(self):
        import os

        for name, status in (("adjusted", 0), ("late", 1), ("invalid", 2)):
            with self.subTest(case=name):
                run = subprocess.run(
                    [sys.executable, "-S", "-m", "renewmargin", f"examples/{name}.json"],
                    cwd=ROOT, timeout=10, capture_output=True, encoding="utf-8",
                    env={**os.environ, "PYTHONIOENCODING": "ascii"},
                )
                self.assertEqual(run.returncode, status)
                self.assertNotIn("Traceback", run.stderr)
                if status == 2:
                    self.assertIn("Entrée invalide", run.stderr)
                else:
                    self.assertIn("Émission", run.stdout)

    def test_plan_separates_expiry_from_threshold_and_delay(self):
        for name, status, limit, missing in (
            ("boundary", 0, "48 h", 0),
            ("below", 1, "48 h", 1),
            ("expiry", 1, "48 h", 48),
            ("late", 1, "même un déploiement immédiat ne suffit pas", 72),
            ("adjusted", 0, "336 h", 0),
        ):
            with self.subTest(case=name):
                run = invoke(name, "--plan")
                self.assertEqual(run.returncode, status)
                text = run.stdout.decode()
                self.assertIn(f"Durée maximale du déploiement — {limit}", text)
                self.assertIn(f"Temps à gagner pour réussir le contrôle — {missing} h", text)

    def test_duration_plan_tracks_each_original_schedule(self):
        run = invoke("control", "--also-days", "64,45", "--compare", "--json", "--plan")
        self.assertEqual(run.returncode, 1)
        rows = json.loads(run.stdout)["results"]
        self.assertEqual([r["plan"]["shortfall_hours"] for r in rows], [0, 72, 528])
        self.assertEqual([r["plan"]["max_deployment_hours"] for r in rows], [552, None, None])
        self.assertTrue(all(r["two_thirds"]["passed"] for r in rows))
