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
                    piped = subprocess.run(
                        [sys.executable, "-S", "-X", "utf8", "-m", "renewmargin", "--stdin", *flags],
                        input=(ROOT / "examples" / f"{name}.json").read_bytes(),
                        cwd=ROOT, timeout=10, capture_output=True,
                    )
                    self.assertEqual((piped.returncode, piped.stdout, piped.stderr),
                                     (run.returncode, run.stdout, run.stderr))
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

    def test_only_the_original_schedule_controls_exit_status(self):
        run = invoke("late", "--compare", "--json")
        self.assertEqual(run.returncode, 1)
        data = json.loads(run.stdout)
        self.assertTrue(data["two_thirds"]["passed"])
        self.assertFalse(data["passed"])
        self.assertEqual(data["gain_hours"], 408)

        # A later alternative can fail even when the original passes.
        case = json.loads((ROOT / "examples/late.json").read_bytes())
        case.update(validity_days=20, first_attempt=10)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "early.json"
            path.write_text(json.dumps(case), encoding="utf-8")
            args = [sys.executable, "-S", "-m", "renewmargin", path, "--compare", "--plan"]
            text = subprocess.run(args, cwd=ROOT, timeout=10, capture_output=True, encoding="utf-8")
            raw = subprocess.run([*args, "--json"], cwd=ROOT, timeout=10, capture_output=True)
        self.assertEqual((text.returncode, raw.returncode), (0, 0))
        original, alternative = text.stdout.split("Comparaison aux deux tiers")
        self.assertIn("Échecs tolérés à J+10 — 8", original)
        self.assertIn("Échecs tolérés à J+14 — 4", alternative)
        self.assertIn("Validité minimale pour cette règle de départ — 17 jours", original)
        self.assertIn("Validité minimale pour cette règle de départ — 21 jours", alternative)
        self.assertIn("Variation de marge -96 h", alternative)
        data = json.loads(raw.stdout)
        self.assertTrue(data["passed"])
        self.assertFalse(data["two_thirds"]["passed"])
        self.assertEqual(data["gain_hours"], -96)
        self.assertEqual(data["plan"]["shortfall_hours"], 0)
        self.assertEqual(data["two_thirds"]["plan"]["shortfall_hours"], 24)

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
        normal = json.loads(invoke("late", "--compare", "--json").stdout)
        self.assertNotIn("plan", normal)
        self.assertNotIn("plan", normal["two_thirds"])
        run = invoke("late", "--plan", "--compare", "--json")
        self.assertEqual(run.returncode, 1)
        data = json.loads(run.stdout)
        self.assertEqual(data["plan"], {
            "latest_start_day": 57, "max_failures": 2,
            "max_interval_hours": 9,
            "max_deployment_hours": None, "shortfall_hours": 72,
            "min_validity_days": 67,
            "latest_success_hour": 1488, "latest_deployment_hour": 1488,
        })
        adjusted = invoke("adjusted", "--json", "--plan")
        self.assertEqual(data["two_thirds"]["plan"], json.loads(adjusted.stdout)["plan"])
        del data["plan"], data["two_thirds"]["plan"]
        self.assertEqual(data, normal)
        self.assertEqual(data["gain_hours"], 408)
        self.assertFalse(data["passed"])

    def test_impossible_retry_budget_is_null(self):
        run = invoke("below", "--plan", "--json")
        self.assertEqual(run.returncode, 1)
        data = json.loads(run.stdout)
        self.assertEqual(data["plan"], {
            "latest_start_day": 59, "max_failures": None,
            "max_interval_hours": None,
            "max_deployment_hours": 48, "shortfall_hours": 1,
            "min_validity_days": 65,
            "latest_success_hour": 1439, "latest_deployment_hour": 1488,
        })
        multi = invoke("boundary", "--also-days", "4,3,2,1", "--json", "--plan", "--compare")
        self.assertEqual(multi.returncode, 1)
        rows = json.loads(multi.stdout)["results"]
        for series in (rows, [row["two_thirds"] for row in rows]):
            limits = [row["plan"] for row in series]
            self.assertEqual([p["latest_success_hour"] for p in limits],
                             [1440, 0, None, None, None])
            self.assertEqual([p["latest_deployment_hour"] for p in limits],
                             [1488, 48, 24, 0, None])

    def test_plan_text_distinguishes_zero_from_infeasible(self):
        boundary = invoke("boundary", "--plan")
        self.assertEqual(boundary.returncode, 0)
        self.assertIn("Échecs tolérés à J+60 — 0", boundary.stdout.decode())
        self.assertIn("Renouvellement réussi au plus tard — J+60 00 h", boundary.stdout.decode())
        self.assertIn("Mise en service au plus tard — J+62 00 h", boundary.stdout.decode())
        self.assertIn("Validité minimale pour cette règle de départ — 64 jours", boundary.stdout.decode())
        self.assertIn("Intervalle maximal entre tentatives — sans effet", boundary.stdout.decode())
        below = invoke("below", "--plan")
        self.assertIn("Renouvellement réussi au plus tard — J+59 23 h", below.stdout.decode())
        short = invoke("boundary", "--also-days", "4,3,1", "--plan").stdout.decode()
        self.assertIn("Renouvellement réussi au plus tard — J+0 00 h", short)
        self.assertEqual(short.count("Renouvellement réussi au plus tard — impossible"), 2)
        self.assertEqual(short.count("Mise en service au plus tard — impossible"), 1)
        self.assertNotIn("J+-", short)
        self.assertIn("même un succès immédiat", below.stdout.decode())
        self.assertIn("sans effet", below.stdout.decode())
        multi = invoke("control", "--also-days", "64,45", "--plan")
        self.assertEqual(multi.returncode, 1)
        intervals = [line.split(" — ")[1] for line in multi.stdout.decode().splitlines()
                     if line.startswith("Intervalle maximal entre tentatives — ")]
        self.assertEqual(intervals, ["134 h", "9 h", "impossible même avec un essai par heure"])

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
        self.assertEqual([r["plan"]["max_interval_hours"] for r in rows], [134, 9, None])
        alternatives = [r["two_thirds"]["plan"] for r in rows]
        self.assertEqual([r["plan"]["min_validity_days"] for r in rows], [67] * 3)
        self.assertEqual([p["min_validity_days"] for p in alternatives], [21] * 3)
        self.assertEqual([p["max_interval_hours"] for p in alternatives], [134, 91, 62])
        self.assertEqual([p["shortfall_hours"] for p in alternatives], [0, 0, 0])
        self.assertTrue(all(r["two_thirds"]["passed"] for r in rows))

    def test_attempts_are_opt_in_and_keep_the_original_verdict(self):
        baseline = (ROOT / "examples/late.json").read_bytes()
        for start, day, margin, status in ((0, 0, 1416, 0), (57, 57, 48, 0),
                                          (58, 58, 24, 1), ("two_thirds", 43, 384, 0)):
            with self.subTest(start=start):
                run = invoke("late", f"--first-attempt={start}", "--compare", "--attempts",
                             "--plan", "--json")
                self.assertEqual(run.returncode, status, run.stderr)
                data = json.loads(run.stdout)
                self.assertEqual(data["scenario"]["first_attempt"], start)
                self.assertEqual(data["attempts"][0]["hour"], day * 24)
                self.assertEqual(data["margin_hours"], margin)
                self.assertEqual(data["gain_hours"], 384 - margin)
                self.assertEqual(data["plan"]["latest_start_day"], 57)
        self.assertNotIn("first_attempt_override", json.loads(invoke("late", "--json").stdout))
        for count, margin, status in ((0, 96, 0), (2, 48, 0), (3, 24, 1), (5, -24, 1)):
            with self.subTest(failures=count):
                run = invoke("late", "--failures", str(count), "--compare", "--attempts",
                             "--plan", "--json")
                self.assertEqual(run.returncode, status, run.stderr)
                report = json.loads(run.stdout)
                self.assertEqual(report["failure_override"], {"original": 5, "simulated": count})
                self.assertEqual(report["scenario"]["failures"], count)
                self.assertEqual(report["margin_hours"], margin)
                self.assertEqual(report["two_thirds"]["margin_hours"], margin + 408)
                self.assertEqual(report["plan"]["shortfall_hours"], max(0, 48 - margin))
                for entry in (report, report["two_thirds"]):
                    self.assertEqual(len(entry["attempts"]), count + 1)
                    self.assertTrue(entry["attempts"][-1]["succeeded"])
        self.assertEqual((ROOT / "examples/late.json").read_bytes(), baseline)
        self.assertNotIn("failure_override", json.loads(invoke("late", "--json").stdout))
        normal = invoke("late", "--compare", "--json")
        detailed = invoke("late", "--compare", "--json", "--attempts")
        self.assertEqual(normal.returncode, 1)
        self.assertEqual(detailed.returncode, normal.returncode)
        data = json.loads(detailed.stdout)
        for report, day, margin in ((data, 60, -24), (data["two_thirds"], 43, 384)):
            self.assertEqual(report.pop("omitted_attempts"), 0)
            rows = report.pop("attempts")
            self.assertEqual(len(rows), 6)
            self.assertEqual(rows[0]["hour"], day * 24)
            self.assertEqual(rows[-1]["margin_if_success_hours"], margin)
            self.assertEqual(rows[-1]["would_pass"], report["passed"])
        self.assertEqual(json.loads(normal.stdout), data)

    def test_attempts_are_recomputed_for_each_lifetime(self):
        run = invoke("control", "--also-days", "64,45", "--attempts", "--json", "--plan")
        self.assertEqual(run.returncode, 1)
        rows = json.loads(run.stdout)["results"]
        self.assertEqual([r["attempts"][0]["margin_if_success_hours"] for r in rows],
                         [720, 96, -360])
        self.assertEqual([r["attempts"][2]["would_pass"] for r in rows], [True, True, False])
        self.assertEqual(rows[1]["plan"]["max_failures"], 2)

    def test_truncation_is_visible_in_both_formats(self):
        case = json.loads((ROOT / "examples/late.json").read_text(encoding="utf-8"))
        case.update(failures=999999999999999999)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "long.json"
            path.write_text(json.dumps(case), encoding="utf-8")
            cmd = [sys.executable, "-S", "-m", "renewmargin", path, "--attempts"]
            text = subprocess.run(cmd, cwd=ROOT, timeout=10, capture_output=True)
            data = subprocess.run([*cmd, "--json"], cwd=ROOT, timeout=10, capture_output=True)
        self.assertEqual((text.returncode, data.returncode), (1, 1))
        report = json.loads(data.stdout)
        self.assertEqual(len(report["attempts"]), 7)
        self.assertEqual(report["omitted_attempts"], 10**18 - 7)
        self.assertIn("999999999999999993 essais omis", text.stdout.decode())
        self.assertLess(len(text.stdout), 2000)

    def test_invalid_input_never_produces_attempts(self):
        run = invoke("invalid", "--attempts", "--json")
        self.assertEqual(run.returncode, 2)
        self.assertFalse(run.stdout)
        self.assertEqual(set(json.loads(run.stderr)), {"error"})
