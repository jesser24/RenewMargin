"""Keep the walkthrough and the checked-in JSON examples in sync."""

import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
PAGES = {
    name: (ROOT / name).read_text(encoding="utf-8")
    for name in ("README.md", "docs/calendriers.md", "docs/rapports.md", "docs/livraison.md")
}
README = PAGES["README.md"]
CALENDARS = PAGES["docs/calendriers.md"]
REPORTS = PAGES["docs/rapports.md"]


class ReadmeTests(unittest.TestCase):
    def test_documentation_links_resolve_inside_checkout(self):
        for page, source in PAGES.items():
            if page != "README.md":
                self.assertIn(f"]({page})", README)
                self.assertIn("](../README.md)", source)
            for link in re.findall(r"\]\(([^)]+)\)", source):
                if "://" in link:
                    continue
                with self.subTest(page=page, link=link):
                    filename, separator, anchor = link.partition("#")
                    target = ((ROOT / page).parent / filename).resolve() if filename else ROOT / page
                    self.assertTrue(target.is_relative_to(ROOT))
                    self.assertTrue(target.exists(), target)
                    if separator:
                        source_text = target.read_text(encoding="utf-8")
                        headings = re.findall(r"^#{1,6} (.+)$", source_text, re.MULTILINE)
                        anchors = [re.sub(r"[^\w -]", "", h.lower()).replace(" ", "-")
                                   for h in headings]
                        self.assertIn(anchor, anchors)

    def test_quickstart_commands_agree(self):
        self.check_archive_instructions()
        for language, launcher in (("sh", "python3"), ("powershell", "py -3")):
            with self.subTest(language=language):
                commands = re.findall(r"```" + language + r"\n(.*?)```", README, re.DOTALL)[0]
                self.assertEqual(commands.splitlines(), [
                    f"{launcher} --version",
                    f"{launcher} -m unittest discover -s tests -v",
                    f"{launcher} -m renewmargin examples/adjusted.json",
                ])
        run = subprocess.run(
            [sys.executable, "-S", "-m", "renewmargin", "examples/adjusted.json"],
            cwd=ROOT, timeout=10, capture_output=True, encoding="utf-8",
        )
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertIn(run.stdout.splitlines()[-1], README)
        self.assertIn("python3 -m renewmargin --stdin --summary --json < examples/adjusted.json", README)
        piped = subprocess.run(
            [sys.executable, "-S", "-m", "renewmargin", "--stdin", "--summary", "--json"],
            cwd=ROOT, timeout=10, capture_output=True, input=(ROOT / "examples/adjusted.json").read_bytes(),
        )
        self.assertEqual(piped.returncode, 0, piped.stderr)
        summary = json.loads(piped.stdout)
        self.assertIs(summary["passed"], True)
        self.assertEqual(summary["minimum_margin_hours"], 384)

    def check_archive_instructions(self):
        guide = PAGES["docs/livraison.md"]
        args = ["-I", "-S", "tools/build_zipapp.py", "--check"]
        for page in (README, guide):
            self.assertIn("python3 " + " ".join(args), page)
        self.assertIn("py -3 " + " ".join(args), guide)
        # Use a private working directory so the test cannot replace a user's build.
        with tempfile.TemporaryDirectory() as folder:
            command = [sys.executable, "-I", "-S", ROOT / "tools/build_zipapp.py"]
            subprocess.run(command, cwd=folder, capture_output=True, timeout=10, check=True)
            run = subprocess.run([*command, "--check"], cwd=folder, capture_output=True,
                                 timeout=10, check=True, encoding="utf-8")
            self.assertIn(f"`{run.stdout.strip()}`", guide)

    def test_walkthrough_changes_one_parameter_at_a_time(self):
        for failures, expected_status in ((2, 0), (3, 1)):
            args = ["examples/late.json", "--failures", str(failures), "--summary", "--compare"]
            self.assertIn("python3 -m renewmargin " + " ".join(args), README)
            run = subprocess.run([sys.executable, "-S", "-m", "renewmargin", *args],
                                 cwd=ROOT, timeout=10, capture_output=True, encoding="utf-8")
            self.assertEqual(run.returncode, expected_status, run.stderr)
            initial, alternative = re.findall(r"Marge minimale ([+-]\d+ h)", run.stdout)
            self.assertIn(f"| {failures} | {initial} | {alternative} | {run.returncode} |", README)
        for name, code, day in (("boundary", 0, 60), ("below", 1, 59)):
            with self.subTest(example=name):
                args = [f"examples/{name}.json", "--plan"]
                self.assertIn("python3 -m renewmargin " + " ".join(args), README)
                run = subprocess.run(
                    [sys.executable, "-S", "-m", "renewmargin", *args],
                    cwd=ROOT, timeout=10, capture_output=True, encoding="utf-8",
                )
                self.assertEqual(run.returncode, code, run.stderr)
                self.assertIn(f"Dernier départ possible pour le nombre d’échecs prévu — J+{day}\n",
                              run.stdout)
                success, deployed = [line.split(" — ")[1] for line in run.stdout.splitlines()
                                     if "au plus tard — " in line]
                duration = json.loads((ROOT / args[0]).read_bytes())["deployment_hours"]
                margin = re.search(r"Marge ([+-]\d+ h)", run.stdout).group(1)
                self.assertIn(f"| {duration} h | {success} | {deployed} | {margin} | {code} |", README)
        baseline = json.loads((ROOT / "examples/late.json").read_bytes())
        self.assertIn("python3 -m renewmargin mon-scenario.json --plan", README)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "mon-scenario.json"
            for change, status, margin in (
                ({}, 1, -24), ({"first_attempt": 57}, 0, 48),
                ({"interval_hours": 9}, 0, 51), ({"interval_hours": 10}, 1, 46),
            ):
                with self.subTest(change=change):
                    case = baseline | change
                    path.write_text(json.dumps(case), encoding="utf-8")
                    run = subprocess.run(
                        [sys.executable, "-S", "-m", "renewmargin", path, "--plan"],
                        cwd=ROOT, timeout=10, capture_output=True, encoding="utf-8",
                    )
                    self.assertEqual(run.returncode, status, run.stderr)
                    self.assertIn(f"Marge {margin:+d} h", run.stdout)
                    if "interval_hours" not in change:
                        self.assertIn("Dernier départ possible pour le nombre d’échecs prévu — J+57",
                                      run.stdout)
                    if "first_attempt" not in change:
                        self.assertIn("Intervalle maximal entre tentatives — 9 h", run.stdout)
                    self.assertIn(f"{margin:+d} h", README)

    def test_json_guide_matches_each_documented_field(self):
        self.check_timing_examples()
        self.check_threshold_examples()
        self.check_validity_examples()
        self.check_start_examples()
        self.check_delivery_summary_table()
        self.check_python_summary()
        args = ["examples/late.json", "--failures", "2", "--json", "--attempts"]
        self.assertIn("python3 -m renewmargin " + " ".join(args), REPORTS)
        override = subprocess.run([sys.executable, "-S", "-m", "renewmargin", *args],
                                  cwd=ROOT, timeout=10, capture_output=True)
        self.assertEqual(override.returncode, 0, override.stderr)
        simulated = json.loads(override.stdout)
        self.assertIn('"failure_override": ' + json.dumps(simulated["failure_override"]), REPORTS)
        self.assertEqual(simulated["scenario"]["failures"], 2)
        self.assertTrue(simulated["attempts"][2]["succeeded"])
        self.assertEqual(simulated["margin_hours"], 48)
        guide = PAGES["docs/livraison.md"]
        args = ["examples/late.json", "--attempts", "--compare", "--plan", "--json"]
        self.assertIn("python3 -m renewmargin " + " ".join(args), guide)
        detailed = subprocess.run([sys.executable, "-S", "-m", "renewmargin", *args],
                                  cwd=ROOT, timeout=10, capture_output=True)
        self.assertEqual(detailed.returncode, 1, detailed.stderr)
        report = json.loads(detailed.stdout)
        initial = report["attempts"][2]
        relative = report["two_thirds"]["attempts"][2]
        for key in ("hour", "succeeded", "margin_if_success_hours", "would_pass"):
            cells = [json.dumps(row[key]) for row in (initial, relative)]
            self.assertIn(f"| `{key}` | {cells[0]} | {cells[1]} |", guide)
        self.assertEqual(report["attempts"][3]["margin_if_success_hours"], 24)
        self.assertIn("python3 -m renewmargin examples/late.json --compare --json", REPORTS)
        run = subprocess.run(
            [sys.executable, "-S", "-m", "renewmargin", "examples/late.json", "--compare", "--json"],
            cwd=ROOT, timeout=10, capture_output=True,
        )
        self.assertEqual(run.returncode, 1, run.stderr)
        data = json.loads(run.stdout)
        rows = re.findall(r"^\| `([a-z_.]+)` \| ([^|]+) \|", REPORTS, re.MULTILINE)
        self.assertEqual(len(rows), 10)
        self.assertEqual(len(dict(rows)), len(rows))
        for field, cell in rows:
            with self.subTest(field=field):
                value = data
                for key in field.split("."):
                    value = value[key]
                expected = json.loads(cell.strip("`").lstrip("+").replace("−", "-"))
                self.assertIs(type(value), type(expected))
                self.assertEqual(value, expected)

    def test_scenario_matches_example(self):
        blocks = re.findall(r"```json\n(.*?)```", README, flags=re.DOTALL)
        self.assertEqual(len(blocks), 1)
        example = (ROOT / "examples/late.json").read_text(encoding="utf-8")
        self.assertEqual(json.loads(blocks[0]), json.loads(example))
        self.assertIn("python3 -m renewmargin --schema", README)
        self.assertIn("python3 -m renewmargin --schema --output mon-schema.json", REPORTS)
        schema = json.loads((ROOT / "docs/scenario.schema.json").read_bytes())
        self.assertCountEqual(schema["required"], json.loads(example))
        self.assertEqual(schema["$schema"], "https://json-schema.org/draft/2020-12/schema")
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "mon-schema.json"
            run = subprocess.run(
                [sys.executable, "-S", "-m", "renewmargin", "--schema", "--output", path],
                cwd=ROOT, timeout=10, capture_output=True,
            )
            self.assertEqual(run.returncode, 0, run.stderr)
            self.assertFalse(run.stdout or run.stderr)
            self.assertEqual(json.loads(path.read_bytes()), schema)

    def test_demo_outputs(self):
        expected = re.findall(r"```text\n(.*?)```", README + CALENDARS, flags=re.DOTALL)
        self.assertEqual(len(expected), 3)
        for option, output in zip(("--compare", "--plan", "--attempts"), expected, strict=True):
            with self.subTest(option=option):
                self.assertIn(f"python3 -m renewmargin examples/late.json {option}", README + CALENDARS)
                run = subprocess.run(
                    [sys.executable, "-S", "-X", "utf8", "-m", "renewmargin",
                     "examples/late.json", option],
                    cwd=ROOT, capture_output=True, encoding="utf-8", timeout=10,
                )
                self.assertEqual(run.returncode, 1)
                self.assertEqual(run.stdout, output)
                self.assertEqual(run.stderr, "")

        args = ["examples/late.json", "--attempts", "--compare"]
        self.assertIn("python3 -m renewmargin " + " ".join(args), README)
        run = subprocess.run([sys.executable, "-S", "-m", "renewmargin", *args],
                             cwd=ROOT, capture_output=True, encoding="utf-8", timeout=10)
        self.assertEqual(run.returncode, 1, run.stderr)
        self.assertFalse(run.stderr)
        fixed, relative = run.stdout.split("Comparaison aux deux tiers")
        self.assertEqual(fixed.rstrip(), expected[2].rstrip())
        self.assertIn("3 | J+62 00 h | échec | +48 h | accepté", fixed)
        self.assertIn("4 | J+63 00 h | échec | +24 h | refusé", fixed)
        self.assertIn("6 | J+48 00 h | succès | +384 h | accepté", relative)
        self.assertEqual(relative.splitlines()[-1], "Variation de marge +408 h")

    def test_duration_table_and_exit_codes(self):
        for page, flags, days in (
            (README, ["--also-days", "65..68", "--summary", "--compare"], None),
            (CALENDARS, ["--also-days", "45,65..68", "--also-days", "90", "--json"],
             [64, 45, 65, 66, 67, 68, 90]),
        ):
            args = ["examples/late.json", *flags]
            self.assertIn("python3 -m renewmargin " + " ".join(args), page)
            run = subprocess.run([sys.executable, "-S", "-m", "renewmargin", *args],
                                 cwd=ROOT, timeout=10, capture_output=True, encoding="utf-8")
            self.assertEqual(run.returncode, 1, run.stderr)
            self.assertFalse(run.stderr)
            if days is None:
                self.assertIn("```console\n" + run.stdout + "```", page)
            else:
                rows = json.loads(run.stdout)["results"]
                self.assertEqual([r["scenario"]["validity_days"] for r in rows], days)
                self.assertEqual([r["passed"] for r in rows], [d >= 67 for d in days])

        args = ["examples/control.json", "--also-days", "64,45", "--summary", "--compare"]
        command = "python3 -m renewmargin " + " ".join(args)
        self.assertIn(command, README)
        self.assertIn(command + " --json", REPORTS)
        for flags in ([], ["--json"]):
            run = subprocess.run([sys.executable, "-S", "-m", "renewmargin", *args, *flags],
                                 cwd=ROOT, timeout=10, capture_output=True, encoding="utf-8")
            self.assertEqual(run.returncode, 1, run.stderr)
            self.assertFalse(run.stderr)
            if flags:
                report = json.loads(run.stdout)
                self.assertEqual(report["minimum_margin_hours"], -480)
                self.assertEqual(report["two_thirds"]["minimum_margin_hours"], 240)
            else:
                self.assertIn("```console\n" + run.stdout + "```", README)

        for name, days, flag, code in (("control", "64,45", "--compare", 1),
                                       ("adjusted", "90,45", "--json", 0)):
            with self.subTest(case=name):
                args = [f"examples/{name}.json", "--also-days", days, flag]
                self.assertIn("python3 -m renewmargin " + " ".join(args), CALENDARS)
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
                            CALENDARS,
                        )
                else:
                    self.assertIn("Bilan — 1/3", run.stdout)

        for name, minimum, first, accepted in (("late", 67, 60, 1), ("adjusted", 21, 14, 2)):
            with self.subTest(name=name):
                args = [f"examples/{name}.json", "--also-days", f"{minimum},{minimum-1}", "--plan"]
                self.assertIn("python3 -m renewmargin " + " ".join(args), README)
                run = subprocess.run([sys.executable, "-S", "-m", "renewmargin", *args],
                                     cwd=ROOT, timeout=10, capture_output=True, encoding="utf-8")
                self.assertEqual(run.returncode, 1, run.stderr)
                _, base, boundary, below = run.stdout.split("Validité de ")
                self.assertIn("64 jours", base)
                label = f"Validité minimale pour cette règle de départ — {minimum} jours"
                self.assertEqual(run.stdout.count(label), 3)
                for section in (boundary, below):
                    self.assertIn(f"Première tentative J+{first} ", section)
                    self.assertIn(f"Déploiement J+{first + 5} ", section)
                self.assertIn("OK | Marge +48 h", boundary)
                self.assertIn("ÉCHEC | Marge +24 h", below)
                self.assertIn("Intervalle maximal entre tentatives — 19 h", below)
                self.assertIn(f"Bilan — {accepted}/3", run.stdout)
                if name == "adjusted":
                    self.assertIn(run.stdout.splitlines()[-1], README)

    def check_python_summary(self):
        from io import StringIO
        from renewmargin.config import load_scenario
        from renewmargin.report import Report

        # Replay the exact instructions a reader can paste into one Python session.
        snippet, = re.findall(r"```python\n(.*?)```", README, re.S)
        variant, = re.findall(r"`(Report\(source=scenario, validity_days=.*?\))`", README)
        script = snippet + "\nimport sys\nvariant = " + variant + "\nvariant.write(sys.stdout)"
        run = subprocess.run([sys.executable, "-S", "-c", script], cwd=ROOT, timeout=10,
                             capture_output=True, encoding="utf-8", check=True)
        self.assertFalse(run.stderr)
        self.assertEqual(run.stdout.splitlines()[0], "False 24 432")
        self.assertIn("Validité de 67 jours", run.stdout)
        self.assertIn("Validité de 64 jours", run.stdout)
        self.assertIn("Bilan — 1/2 calendriers acceptés", run.stdout)

        scenario = load_scenario(ROOT / "examples/late.json")
        report = Report(source=scenario, also_days=(90,), failures=3,
                        summary=True, compare=True, json=True)
        buffer = StringIO()
        passed = report.write(buffer)
        data = json.loads(buffer.getvalue())
        values = passed, data["minimum_margin_hours"], data["two_thirds"]["minimum_margin_hours"]
        self.assertEqual(values, (False, 24, 432))
        self.assertIn("`" + " ".join(map(str, values)) + "`", README)
        self.assertEqual(data["failure_override"], {"original": 5, "simulated": 3})
        self.assertEqual(scenario.failures, 5)
        args = ["--stdin", "--failures", "3", "--also-days", "90", "--summary", "--compare", "--json"]
        command = "-m renewmargin " + " ".join(args)
        self.assertIn("python3 " + command + " < examples/late.json", REPORTS)
        self.assertIn("Get-Content -Raw -Encoding UTF8 examples/late.json | py -3 " + command, REPORTS)
        piped = subprocess.run(
            [sys.executable, "-S", *command.split()], cwd=ROOT, timeout=10,
            capture_output=True, input=(ROOT / "examples/late.json").read_bytes(),
        )
        self.assertEqual(piped.returncode, 1, piped.stderr)
        self.assertFalse(piped.stderr)
        self.assertEqual(json.loads(piped.stdout), data)
        self.assertIn('Path("bilan.json").open("x", encoding="utf-8")', REPORTS)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "bilan.json"
            with path.open("x", encoding="utf-8") as destination:
                saved = report.write(destination)
                self.assertFalse(destination.closed)
            self.assertIs(saved, passed)
            self.assertTrue(destination.closed)
            with self.assertRaises(FileExistsError), path.open("x", encoding="utf-8"):
                self.fail("Existing report was reopened for writing")
            self.assertEqual(path.read_text(encoding="utf-8"), buffer.getvalue())

    def check_timing_examples(self):
        for delay, code, margin in ((3, 0, 48), (4, 1, 47)):
            args = ["examples/late.json", "--interval-hours", "9", "--deployment-hours", str(delay)]
            self.assertIn("python3 -m renewmargin " + " ".join(args) + " --summary", README)
            run = subprocess.run([sys.executable, "-S", "-m", "renewmargin", *args, "--summary"],
                                 cwd=ROOT, timeout=10, capture_output=True, encoding="utf-8")
            self.assertEqual(run.returncode, code, run.stderr)
            self.assertIn(f"Marge minimale +{margin} h", run.stdout)
            if delay == 3:
                args.extend(["--plan", "--json"])
                self.assertIn("python3 -m renewmargin " + " ".join(args), REPORTS)
                detail = subprocess.run([sys.executable, "-S", "-m", "renewmargin", *args],
                                        cwd=ROOT, timeout=10, capture_output=True, check=True)
                data = json.loads(detail.stdout)
                self.assertEqual(data["deployed_hour"], 62 * 24)
                self.assertEqual(data["plan"]["max_deployment_hours"], 3)
                for key in ("interval_hours_override", "deployment_hours_override"):
                    self.assertIn(f'"{key}": ' + json.dumps(data[key]), REPORTS)

    def check_validity_examples(self):
        prefix = ["examples/late.json", "--validity-days"]
        for extra, code, margin in (([], 0, "+48"), (["--also-days", "64"], 1, "-24")):
            args = [*prefix, "67", *extra, "--summary"]
            self.assertIn("python3 -m renewmargin " + " ".join(args), README)
            run = subprocess.run([sys.executable, "-S", "-m", "renewmargin", *args],
                                 cwd=ROOT, timeout=10, capture_output=True, encoding="utf-8")
            self.assertEqual(run.returncode, code, run.stderr)
            self.assertIn("Validité simulée — 67 j | Validité initiale — 64 j", run.stdout)
            self.assertIn(f"Marge minimale {margin} h", run.stdout)
        args = [*prefix, "20", "--first-attempt", "10", "--compare", "--plan", "--json"]
        self.assertIn("python3 -m renewmargin " + " ".join(args), REPORTS)
        run = subprocess.run([sys.executable, "-S", "-m", "renewmargin", *args],
                             cwd=ROOT, timeout=10, capture_output=True, check=True)
        data = json.loads(run.stdout)
        self.assertEqual(data["gain_hours"], -96)
        self.assertEqual(data["two_thirds"]["plan"]["shortfall_hours"], 24)
        self.assertIn('"validity_days_override": ' + json.dumps(data["validity_days_override"]), REPORTS)

    def check_threshold_examples(self):
        examples = (
            (README, "examples/boundary.json --minimum-hours 49 --summary --compare"),
            (REPORTS, "examples/expiry.json --minimum-hours 0 --plan --json"),
        )
        for page, command in examples:
            with self.subTest(command=command):
                self.assertIn("python3 -m renewmargin " + command, page)
                run = subprocess.run([sys.executable, "-S", "-m", "renewmargin", *command.split()],
                                     cwd=ROOT, timeout=10, capture_output=True, encoding="utf-8")
                self.assertEqual(run.returncode, 1, run.stderr)
                if "--summary" in command:
                    self.assertIn("Simulation | ÉCHEC | Acceptés 0/1 | Marge minimale +48 h", run.stdout)
                    self.assertIn("Deux tiers | OK | Acceptés 1/1 | Marge minimale +456 h", run.stdout)
                else:
                    data = json.loads(run.stdout)
                    self.assertEqual(data["deployed_hour"], data["expiry_hour"])
                    self.assertEqual(data["margin_hours"], 0)
                    self.assertEqual(data["plan"]["shortfall_hours"], 1)
                    override = data["minimum_hours_override"]
                    self.assertEqual(override, {"original": 48, "simulated": 0})
                    self.assertIn('"minimum_hours_override": ' + json.dumps(override), REPORTS)

    def check_start_examples(self):
        for rule, code, margin in ((57, 0, 48), (43, 1, -72), ("two_thirds", 0, 240)):
            args = ["examples/late.json", "--first-attempt", str(rule)]
            args.extend(["--summary"] if rule == 57 else ["--also-days", "45", "--summary", "--json"])
            self.assertIn("python3 -m renewmargin " + " ".join(args), README if rule == 57 else REPORTS)
            run = subprocess.run([sys.executable, "-S", "-m", "renewmargin", *args],
                                 cwd=ROOT, timeout=10, capture_output=True, encoding="utf-8")
            self.assertEqual(run.returncode, code, run.stderr)
            if rule == 57:
                self.assertIn("Départ simulé — J+57 | Départ initial — J+60", run.stdout)
                self.assertIn("Marge minimale +48 h", run.stdout)
            else:
                data = json.loads(run.stdout)
                self.assertEqual(data["minimum_margin_hours"], margin)
                self.assertEqual(data["worst_validity_days"], 45)
                self.assertEqual(data["first_attempt_override"], {"original": 60, "simulated": rule})
                shown = f"{margin:+d}".replace("-", "−")
                self.assertIn(f"| {shown} h | {code} |", REPORTS)

    def check_delivery_summary_table(self):
        guide = PAGES["docs/livraison.md"]
        for delay, code in ((3, 0), (4, 1)):
            args = ["examples/late.json", "--validity-days", "21", "--also-days", "20,22",
                    "--first-attempt", "13", "--failures", "2", "--interval-hours", "9",
                    "--deployment-hours", str(delay), "--minimum-hours", "147",
                    "--summary", "--json", "--compare"]
            with self.subTest(deployment=delay):
                self.assertIn("python3 -m renewmargin " + " ".join(args), guide)
                run = subprocess.run([sys.executable, "-S", "-m", "renewmargin", *args],
                                     cwd=ROOT, timeout=10, capture_output=True)
                self.assertEqual(run.returncode, code, run.stderr)
                data = json.loads(run.stdout)
                cells = [f"{delay} h"]
                for stats in (data, data["two_thirds"]):
                    self.assertEqual(stats["worst_validity_days"], 20)
                    cells.extend([f"{stats['accepted']}/{stats['total']}",
                                  f"{stats['minimum_margin_hours']:+d} h"])
                self.assertIn("| " + " | ".join([*cells, str(code)]) + " |", guide)

        for count, code in ((2, 0), (3, 1)):
            args = ["examples/late.json", "--failures", str(count), "--also-days", "90",
                    "--summary", "--json", "--compare"]
            with self.subTest(failures=count):
                self.assertIn("python3 -m renewmargin " + " ".join(args), guide)
                run = subprocess.run([sys.executable, "-S", "-m", "renewmargin", *args],
                                     cwd=ROOT, timeout=10, capture_output=True)
                self.assertEqual(run.returncode, code, run.stderr)
                data = json.loads(run.stdout)
                row = (f"| {count} | {data['accepted']}/{data['total']} | "
                       f"{data['worst_validity_days']} j | {data['minimum_margin_hours']:+d} h | "
                       f"{data['two_thirds']['minimum_margin_hours']:+d} h | {code} |")
                self.assertIn(row, guide)

    def test_new_report_example(self):
        args = ["examples/late.json", "--summary", "--json", "--output"]
        self.assertIn("python3 -m renewmargin " + " ".join(args) + " essai.json", REPORTS)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "essai.json"
            command = [sys.executable, "-S", "-m", "renewmargin", *args, path]
            first = subprocess.run(command, cwd=ROOT, timeout=10, capture_output=True)
            self.assertEqual(first.returncode, 1)
            self.assertFalse(first.stdout or first.stderr)
            original = path.read_bytes()
            summary = json.loads(original)
            self.assertIs(summary["passed"], False)
            self.assertEqual(summary["minimum_margin_hours"], -24)
            repeat = subprocess.run(command, cwd=ROOT, timeout=10, capture_output=True)
            self.assertEqual(repeat.returncode, 3)
            self.assertFalse(repeat.stdout)
            self.assertIn("existe", json.loads(repeat.stderr)["error"])
            self.assertEqual(path.read_bytes(), original)

        args = ["examples/adjusted.json", "--also-days", "90,45", "--plan", "--json"]
        self.assertIn("python3 -m renewmargin " + " ".join(args) + " --output rapport.json", REPORTS)
        with tempfile.TemporaryDirectory() as tmp:
            report = Path(tmp) / "rapport.json"
            run = subprocess.run(
                [sys.executable, "-S", "-m", "renewmargin", *args, "--output", report],
                cwd=ROOT, timeout=10, capture_output=True,
            )
            self.assertEqual(run.returncode, 0, run.stderr)
            self.assertFalse(run.stdout or run.stderr)
            data = json.loads(report.read_bytes())
            self.assertTrue(data["passed"])
            self.assertEqual([r["margin_hours"] for r in data["results"]], [384, 600, 240])
            fields = re.findall(r"^\| `([a-z_]+)` \|", CALENDARS, re.MULTILINE)
            for row in data["results"]:
                self.assertCountEqual(row["plan"], fields)
