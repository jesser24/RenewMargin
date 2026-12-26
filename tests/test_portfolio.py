"""Portfolio contract, validation and real CLI status tests."""

import json
from pathlib import Path
import subprocess
import sys
import unittest

from renewmargin.model import Scenario
from renewmargin.portfolio import assess, csv_report, load_portfolio

ROOT = Path(__file__).resolve().parents[1]
LATE = Scenario(64, 60, 5, 24, 0, 48)
ADJUSTED = Scenario(64, "two_thirds", 5, 24, 0, 48)


class TestPortfolio(unittest.TestCase):
    def test_inventory_and_stress(self):
        services = load_portfolio((ROOT / "examples/portfolio.json").read_bytes())
        report = assess(services, 8)
        self.assertEqual((report["total"], report["accepted"], report["minimum_margin_hours"]), (3, 2, -96))
        self.assertFalse(report["passed"])
        self.assertEqual(report["services"][0]["name"], "Portail client")
        row = report["services"][0]
        self.assertEqual(row["baseline"]["margin_hours"], -24)
        self.assertEqual(row["two_thirds"]["margin_hours"], 384)
        self.assertEqual(row["stress_two_thirds"]["margin_hours"], 312)

    def test_stress_cannot_hide_declared_failure(self):
        row = assess([("portal", LATE)], 0)["services"][0]
        self.assertTrue(row["stress"]["passed"])
        self.assertFalse(row["passed"])
        self.assertEqual(row["worst_margin_hours"], -24)
        self.assertTrue(assess([("portal", ADJUSTED)], 8)["passed"])

    def test_equal_deadline_fails_even_zero_threshold(self):
        case = Scenario(64, 64, 0, 24, 0, 0)
        self.assertFalse(assess([("a", case)], 0)["passed"])

    def test_reject_invalid_json_and_duplicates(self):
        baseline = (ROOT / "examples/portfolio.json").read_bytes()
        parsed = json.loads(baseline)
        parsed["services"].append(parsed["services"][0])
        for raw in [b"{}", b'{"services":[]}', b'{"services":[],"services":[]}',
                    b"\xff", b" " * 65537, json.dumps(parsed).encode()]:
            with self.subTest(raw=raw[:40]), self.assertRaises(ValueError):
                load_portfolio(raw)

    def test_validation_and_csv_formula_protection(self):
        with self.assertRaises(ValueError):
            assess([("portal", LATE)], 101)
        with self.assertRaises(ValueError):
            assess([("portal", LATE)], True)
        self.assertIn("'=PORTAL", csv_report(assess([("=PORTAL", LATE)])))
        self.assertIn("-24,384", csv_report(assess([("portal", LATE)])))

    def test_cli_exit_codes_json_and_csv(self):
        def run(*args):
            return subprocess.run([sys.executable, "-m", "renewmargin.portfolio", *args],
                                  cwd=ROOT, capture_output=True, text=True, timeout=10)
        result = run("examples/portfolio.json", "--stress", "8")
        self.assertEqual(result.returncode, 1)
        self.assertFalse(json.loads(result.stdout)["passed"])
        csv = run("examples/portfolio.json", "--format", "csv")
        self.assertEqual(csv.returncode, 1)
        self.assertIn("service,margin_hours", csv.stdout)
        self.assertEqual(run("examples/invalid.json").returncode, 2)
        self.assertEqual(run("examples/portfolio.json", "--stress", "101").returncode, 2)


if __name__ == "__main__":
    unittest.main()
