"""One retry policy tested against several certificate lifetimes."""

import json
import subprocess
import sys
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def run_case(name, days, *options):
    return subprocess.run(
        [sys.executable, "-S", "-X", "utf8", "-m", "renewmargin",
         f"examples/{name}.json", "--also-days", days, *options],
        cwd=ROOT, timeout=10, capture_output=True, encoding="utf-8",
    )


class DurationTests(unittest.TestCase):
    def test_control_cannot_mask_regression(self):
        run = run_case("control", "64,45", "--json", "--compare", "--plan")
        self.assertEqual(run.returncode, 1, run.stderr)
        self.assertEqual(run.stderr, "")
        result = json.loads(run.stdout)
        self.assertFalse(result["passed"])
        cases = result["results"]
        self.assertEqual([row["scenario"]["validity_days"] for row in cases], [90, 64, 45])
        self.assertEqual([row["margin_hours"] for row in cases], [600, -24, -480])
        self.assertEqual([row["two_thirds"]["margin_hours"] for row in cases],
                         [600, 384, 240])
        self.assertEqual([row["plan"]["latest_start_day"] for row in cases], [83, 57, 38])
        self.assertTrue(all(row["success_hour"] == 1560 for row in cases))

    def test_original_failure_cannot_be_omitted(self):
        run = run_case("late", "90", "--json")
        self.assertEqual(run.returncode, 1)
        result = json.loads(run.stdout)
        self.assertFalse(result["passed"])
        self.assertEqual([row["passed"] for row in result["results"]], [False, True])

    def test_fraction_recomputed_for_each_lifetime(self):
        run = run_case("adjusted", "45,90", "--json")
        self.assertEqual(run.returncode, 0)
        result = json.loads(run.stdout)
        self.assertTrue(result["passed"])
        self.assertEqual([row["first_hour"] for row in result["results"]],
                         [43 * 24, 30 * 24, 60 * 24])

    def test_invalid_list_has_no_partial_report(self):
        for days in ("", "90", "64,64", "0", "7.5", "64,", "64,,45", "2e3",
                     "9" * 19, "3,-2", "2, 3", "０１"):
            with self.subTest(days=days):
                run = run_case("control", days, "--json")
                self.assertEqual(run.returncode, 2)
                self.assertEqual(run.stdout, "")
                self.assertIn("error", json.loads(run.stderr))

    def test_outputs_repeat_exactly(self):
        for options in (["--compare"], ["--plan", "--json"]):
            first = run_case("control", "64,45", *options)
            second = run_case("control", "64,45", *options)
            self.assertEqual(first.returncode, 1)
            self.assertEqual(first.stdout, second.stdout)
            self.assertEqual(first.stderr, second.stderr)
            if "--json" not in options:
                self.assertIn("Bilan — 1/3 calendriers acceptés", first.stdout)
                self.assertIn("Validité de 45 jours", first.stdout)

    def test_repeated_options_accumulate_in_order(self):
        run = run_case("control", "64", "--also-days", "95,96", "--json")
        self.assertEqual(run.returncode, 1)
        result = json.loads(run.stdout)
        self.assertFalse(result["passed"])
        self.assertEqual([row["scenario"]["validity_days"] for row in result["results"]],
                         [90, 64, 95, 96])

    def test_duplicate_across_options_rejected(self):
        run = run_case("control", "64", "--also-days", "45,064", "--json")
        self.assertEqual(run.returncode, 2)
        self.assertEqual(run.stdout, "")
        self.assertIn("error", json.loads(run.stderr))
