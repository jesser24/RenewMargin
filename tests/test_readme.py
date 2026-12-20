"""Keep the walkthrough and the checked-in JSON examples in sync."""

import json
from pathlib import Path
import re
import subprocess
import sys
import unittest


ROOT = Path(__file__).resolve().parents[1]
GUIDE = (ROOT / "README.md").read_text(encoding="utf-8")


class ReadmeTests(unittest.TestCase):
    def test_scenario_matches_example(self):
        blocks = re.findall(r"```json\n(.*?)```", GUIDE, flags=re.DOTALL)
        self.assertEqual(len(blocks), 1)
        example = (ROOT / "examples/late.json").read_text(encoding="utf-8")
        self.assertEqual(json.loads(blocks[0]), json.loads(example))

    def test_demo_outputs(self):
        expected = re.findall(r"```text\n(.*?)```", GUIDE, flags=re.DOTALL)
        self.assertEqual(len(expected), 3)
        for option, output in zip(("--compare", "--plan", "--attempts"), expected, strict=True):
            with self.subTest(option=option):
                self.assertIn(f"python3 -m renewmargin examples/late.json {option}", GUIDE)
                run = subprocess.run(
                    [sys.executable, "-S", "-X", "utf8", "-m", "renewmargin",
                     "examples/late.json", option],
                    cwd=ROOT, capture_output=True, encoding="utf-8", timeout=10,
                )
                self.assertEqual(run.returncode, 1)
                self.assertEqual(run.stdout, output)
                self.assertEqual(run.stderr, "")

    def test_duration_table_and_exit_codes(self):
        for name, days, flag, code in (("control", "64,45", "--compare", 1),
                                       ("adjusted", "90,45", "--json", 0)):
            with self.subTest(case=name):
                args = [f"examples/{name}.json", "--also-days", days, flag]
                self.assertIn("python3 -m renewmargin " + " ".join(args), GUIDE)
                run = subprocess.run(
                    [sys.executable, "-S", "-m", "renewmargin", *args],
                    cwd=ROOT, timeout=10, capture_output=True, encoding="utf-8",
                )
                self.assertEqual(run.returncode, code)
                self.assertEqual(run.stderr, "")
                if code == 0:
                    corrected = json.loads(run.stdout)
                    self.assertTrue(corrected["passed"])
                    for row in corrected["results"]:
                        duration = row["scenario"]["validity_days"]
                        first = row["first_hour"] // 24
                        margin = row["margin_hours"]
                        fixed = 24 * (duration - 65)
                        original = f"{fixed:+d}".replace("-", "−")
                        self.assertIn(
                            f"| {duration} jours | {original} h | J+{first} | {margin:+d} h |",
                            GUIDE,
                        )
                else:
                    self.assertIn("Bilan — 1/3", run.stdout)

    def test_redirected_report_example(self):
        import tempfile

        args = ["examples/adjusted.json", "--also-days", "90,45", "--plan", "--json"]
        self.assertIn("python3 -m renewmargin " + " ".join(args) + " > rapport.json", GUIDE)
        with tempfile.TemporaryDirectory() as tmp:
            report = Path(tmp) / "rapport.json"
            with report.open("wb") as stream:
                run = subprocess.run(
                    [sys.executable, "-S", "-m", "renewmargin", *args],
                    cwd=ROOT, timeout=10, stdout=stream, stderr=subprocess.PIPE,
                )
            self.assertEqual(run.returncode, 0, run.stderr)
            data = json.loads(report.read_bytes())
            self.assertTrue(data["passed"])
            self.assertEqual([r["margin_hours"] for r in data["results"]], [384, 600, 240])
