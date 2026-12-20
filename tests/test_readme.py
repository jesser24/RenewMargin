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
        self.assertEqual(len(expected), 2)
        for option, output in zip(("--compare", "--plan"), expected):
            with self.subTest(option=option):
                self.assertIn(f"python3 -m renewmargin examples/late.json {option}", GUIDE)
                run = subprocess.run(
                    [sys.executable, "-X", "utf8", "-m", "renewmargin",
                     "examples/late.json", option],
                    cwd=ROOT, capture_output=True, encoding="utf-8", timeout=10,
                )
                self.assertEqual(run.returncode, 1)
                self.assertEqual(run.stdout, output)
                self.assertEqual(run.stderr, "")
