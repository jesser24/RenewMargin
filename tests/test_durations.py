"""One retry policy tested against several certificate lifetimes."""

import json
import subprocess
import sys
import unittest
from pathlib import Path

from renewmargin.model import Scenario, Summary, summarize


ROOT = Path(__file__).resolve().parents[1]


def run_case(name, days, *options):
    return subprocess.run(
        [sys.executable, "-S", "-X", "utf8", "-m", "renewmargin",
         f"examples/{name}.json", "--also-days", days, *options],
        cwd=ROOT, timeout=10, capture_output=True, encoding="utf-8",
    )


class DurationTests(unittest.TestCase):
    def test_control_cannot_mask_regression(self):
        cases = (Scenario(d, 60, 5, 24, 0, 48) for d in (90, 45, 64))
        self.assertEqual(summarize(cases), Summary(3, 1, False, -480, 45))
        with self.assertRaises(ValueError):
            summarize(iter(()))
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
        short = run_case("control", "64,45", "--summary", "--json", "--compare")
        self.assertEqual(short.returncode, run.returncode)
        self.assertEqual(json.loads(short.stdout), {
            "accepted": 1, "total": 3, "passed": False,
            "minimum_margin_hours": -480, "worst_validity_days": 45,
            "two_thirds": {"accepted": 3, "total": 3, "passed": True,
                           "minimum_margin_hours": 240, "worst_validity_days": 45},
        })

    def test_original_failure_cannot_be_omitted(self):
        # Only an explicit replacement can exclude the file's failing lifetime.
        for days, status, margins in (("67", 0, [600, 48]), ("67,64", 1, [600, 48, -24])):
            run = run_case("late", days, "--validity-days", "90", "--json", "--compare")
            self.assertEqual(run.returncode, status, run.stderr)
            rows = json.loads(run.stdout)["results"]
            self.assertEqual(rows[0]["validity_days_override"], {"original": 64, "simulated": 90})
            self.assertEqual([r["margin_hours"] for r in rows], margins)
            self.assertTrue(all("validity_days_override" not in row for row in rows[1:]))
            self.assertEqual(rows[0]["two_thirds"]["margin_hours"], 600)

        run = run_case("late", "90", "--json")
        self.assertEqual(run.returncode, 1)
        result = json.loads(run.stdout)
        self.assertFalse(result["passed"])
        self.assertEqual([row["passed"] for row in result["results"]], [False, True])

        # Cross-check the aggregate verdict against individual simulations.
        for name, days in (("control", "66,67"), ("adjusted", "23,20,21"),
                           ("below", "63,65"), ("expiry", "66,67"), ("short", "22,21")):
            with self.subTest(name=name):
                run = run_case(name, days, "--json", "--compare")
                report = json.loads(run.stdout)
                passed = all(row["passed"] for row in report["results"])
                self.assertIs(report["passed"], passed)
                self.assertEqual(run.returncode, 0 if passed else 1)

    def test_fraction_recomputed_for_each_lifetime(self):
        # Rounding leaves the same number of whole days for each of these.
        for days in ((23, 21, 22), (22, 23, 21), (21,)):
            with self.subTest(days=days):
                cases = (Scenario(d, "two_thirds", 5, 24, 0, 48) for d in days)
                self.assertEqual(summarize(cases), Summary(len(days), len(days), True, 48, days[0]))
        run = run_case("adjusted", "45,90", "--json")
        self.assertEqual(run.returncode, 0)
        result = json.loads(run.stdout)
        self.assertTrue(result["passed"])
        self.assertEqual([row["first_hour"] for row in result["results"]],
                         [43 * 24, 30 * 24, 60 * 24])

    def test_invalid_list_has_no_partial_report(self):
        for days in ("..67", "65..", "65..66..67", "65...66", "0..3", "68..65", "65.. 68",
                     "65..６８", "65..1e2", "1..999999999999999999", "89..91", "65..68,68..71",
                     "", "90", "64,64", "0", "7.5", "64,", "64,,45", "2e3",
                     "9" * 19, "3,-2", "2, 3", "０１", "+1", "1_0", "7\t", "²", "٠١"):
            with self.subTest(days=days):
                run = run_case("control", days, "--json")
                self.assertEqual(run.returncode, 2)
                self.assertEqual(run.stdout, "")
                self.assertIn("error", json.loads(run.stderr))

    def test_outputs_repeat_exactly(self):
        for options in (["--compare"], ["--plan", "--json"], ["--summary", "--compare"],
                        ["--summary", "--json"]):
            first = run_case("control", "64,45", *options)
            second = run_case("control", "64,45", *options)
            self.assertEqual(first.returncode, 1)
            self.assertEqual(first.stdout, second.stdout)
            self.assertEqual(first.stderr, second.stderr)
            if "--summary" in options and "--json" not in options:
                self.assertEqual(first.stdout.splitlines(), [
                    "Fichier | ÉCHEC | Acceptés 1/3 | Marge minimale -480 h pour 45 j",
                    "Deux tiers | OK | Acceptés 3/3 | Marge minimale +240 h pour 45 j",
                ])
            elif "--json" not in options:
                self.assertIn("Bilan — 1/3 calendriers acceptés", first.stdout)
                self.assertIn("Validité de 45 jours", first.stdout)

    def test_repeated_options_accumulate_in_order(self):
        for flags in ([], ["--json", "--plan", "--attempts"], ["--summary", "--json"]):
            with self.subTest(flags=flags):
                compact = run_case("control", "45,064..068", "--also-days", "95..95",
                                   "--compare", *flags)
                expanded = run_case("control", "45,64,65,66,67,68,95", "--compare", *flags)
                self.assertEqual(compact.returncode, 1)
                self.assertFalse(compact.stderr)
                self.assertEqual(compact.stdout, expanded.stdout)

        run = run_case("control", "64", "--also-days", "95,96", "--json")
        self.assertEqual(run.returncode, 1)
        result = json.loads(run.stdout)
        self.assertFalse(result["passed"])
        self.assertEqual([row["scenario"]["validity_days"] for row in result["results"]],
                         [90, 64, 95, 96])

    def test_duplicate_across_options_rejected(self):
        for token in ("67..69", "067", "synthetic\nprivate..70"):
            with self.subTest(token=token):
                conflict = run_case("control", "65..67", "--also-days", token, "--json")
                self.assertEqual((conflict.returncode, conflict.stdout), (2, ""))
                message = json.loads(conflict.stderr)["error"]
                self.assertIn("position 4", message)
                self.assertNotIn("synthetic", message)
        run = run_case("control", "64", "--also-days", "45,064", "--json")
        self.assertEqual(run.returncode, 2)
        self.assertEqual(run.stdout, "")
        self.assertIn("error", json.loads(run.stderr))

    def test_bad_duration_identifies_position_across_options_without_echoing_input(self):
        for token, reason in (("9" * 19, "18 chiffres"), ("000", "au moins un jour"),
                              ("", "manquante"), ("45 ", "sans espaces"),
                              ("synthetic\nextra", "chiffres"), ("090", "fichier"),
                              ("064", "répétée dans la liste")):
            with self.subTest(token=token):
                run = run_case("control", "64,45", "--also-days", "30," + token, "--json")
                self.assertEqual(run.returncode, 2)
                self.assertFalse(run.stdout)
                error = json.loads(run.stderr)["error"]
                self.assertIn("--also-days, position 4", error)
                self.assertIn(reason, error)
                self.assertNotIn("synthetic", error)
                self.assertEqual(len(error.splitlines()), 1)

    def test_maximum_digit_count_is_accepted(self):
        # Check the combined range limit without restricting explicit values.
        full = run_case("control", "101..300,91", "--also-days", "301..466", "--summary", "--json")
        self.assertEqual(full.returncode, 0, full.stderr)
        self.assertEqual(json.loads(full.stdout)["total"], 368)
        excess = run_case("control", "101..300", "--also-days", "301..467", "--json")
        self.assertEqual((excess.returncode, excess.stdout), (2, ""))
        self.assertIn("366", json.loads(excess.stderr)["error"])

        maximum = 10**18 - 1
        high = run_case("control", f"{maximum - 1}..{maximum}", "--json")
        self.assertEqual(high.returncode, 0, high.stderr)
        rows = json.loads(high.stdout)["results"]
        self.assertEqual([r["scenario"]["validity_days"] for r in rows], [90, maximum - 1, maximum])

        run = run_case("control", "64", "--json", "--attempts", "--failures", str(maximum))
        self.assertEqual(run.returncode, 1, run.stderr)
        for row in json.loads(run.stdout)["results"]:
            self.assertEqual(row["scenario"]["failures"], maximum)
            self.assertLessEqual(len(row["attempts"]), 8)
            self.assertEqual(row["attempts"][-1]["number"], maximum + 1)
            self.assertEqual(row["omitted_attempts"] + len(row["attempts"]), maximum + 1)
        padded = run_case("control", "0" * 17 + "1", "--json")
        self.assertEqual(padded.returncode, 1, padded.stderr)
        self.assertEqual(json.loads(padded.stdout)["results"][1]["scenario"]["validity_days"], 1)
        days = "9" * 18
        run = run_case("adjusted", days, "--json")
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(json.loads(run.stdout)["results"][1]["scenario"]["validity_days"],
                         int(days))

    def test_many_durations_preserve_exact_json_and_order(self):
        days = list(range(101, 401)) + [60]
        run = run_case("control", ",".join(map(str, days)), "--compare", "--json",
                       "--attempts", "--plan")
        self.assertEqual(run.returncode, 1)
        self.assertFalse(run.stderr)
        result = json.loads(run.stdout)
        self.assertFalse(result["passed"])
        self.assertEqual(run.stdout, json.dumps(result, sort_keys=True) + "\n")
        rows = result["results"]
        self.assertEqual([r["scenario"]["validity_days"] for r in rows], [90, *days])
        self.assertEqual([r["margin_hours"] for r in rows],
                         [(d - 65) * 24 for d in [90, *days]])
        self.assertTrue(all(r["passed"] for r in rows[:-1]))
        self.assertFalse(rows[-1]["passed"])
        compact = run_case("control", ",".join(map(str, days)), "--compare", "--json", "--summary")
        self.assertEqual(compact.returncode, run.returncode)
        self.assertLess(len(compact.stdout), 512)
        summary = json.loads(compact.stdout)
        for key in (None, "two_thirds"):
            reports = [row[key] if key else row for row in rows]
            stats = summary[key] if key else summary
            worst = min(reports, key=lambda report: report["margin_hours"])
            self.assertEqual(stats["total"], len(reports))
            self.assertEqual(stats["accepted"], sum(r["passed"] for r in reports))
            self.assertEqual(stats["passed"], all(r["passed"] for r in reports))
            self.assertEqual(stats["minimum_margin_hours"], worst["margin_hours"])
            self.assertEqual(stats["worst_validity_days"] * 24, worst["expiry_hour"])

    def test_invalid_last_duration_never_writes_earlier_results(self):
        days = ",".join(map(str, range(101, 401)))
        for flags in ([], ["--json"]):
            with self.subTest(flags=flags):
                run = run_case("control", days, "--also-days", "0101", "--attempts", *flags)
                self.assertEqual(run.returncode, 2)
                self.assertEqual(run.stdout, "")
                self.assertTrue(run.stderr)

    def test_long_report_is_written_in_bounded_chunks(self):
        from contextlib import redirect_stdout
        from renewmargin.__main__ import main

        class Sink:
            def __init__(self):
                self.largest = self.total = 0

            def write(self, text):
                self.largest = max(self.largest, len(text))
                self.total += len(text)
                return len(text)

            def flush(self):
                pass

        days = ",".join(map(str, range(101, 401)))
        for flags in ([], ["--json"]):
            sink = Sink()
            with self.subTest(flags=flags), redirect_stdout(sink):
                status = main([str(ROOT / "examples/control.json"), "--also-days", days,
                               "--attempts", "--compare", "--plan", *flags])
                self.assertEqual(status, 0)
                self.assertGreater(sink.total, 100000)
                self.assertLess(sink.largest, 8192)
