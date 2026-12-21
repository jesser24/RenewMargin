"""Build and run the portable CLI without access to the project imports."""

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile, ZipInfo

from tools import build_zipapp
from tools.check_release import EXPECTED


ROOT = Path(__file__).resolve().parents[1]
BUILDER = ROOT / "tools" / "build_zipapp.py"


class PortableTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory(prefix="renew margin ")
        cls.addClassCleanup(tmp.cleanup)
        cls.work = Path(tmp.name)
        cls.archive = cls.work / "dist" / "renewmargin.pyz"
        cls.build()

    @classmethod
    def build(cls):
        subprocess.run([sys.executable, "-I", "-S", BUILDER], cwd=cls.work,
                       timeout=10, check=True, capture_output=True)

    def test_only_runtime_files(self):
        self.assertEqual(build_zipapp.archive_bytes(), self.archive.read_bytes())
        with ZipFile(self.archive) as app:
            self.assertIsNone(app.testzip())
            self.assertCountEqual(app.namelist(), [
                "__main__.py", "renewmargin/__init__.py", "renewmargin/__main__.py",
                "renewmargin/model.py", "renewmargin/config.py", "renewmargin/report.py",
            ])
            # Compare against the checkout independently of the builder's module list.
            modules = sorted(name for name in app.namelist() if name.startswith("renewmargin/"))
            for name in modules:
                with self.subTest(module=name):
                    expected = (ROOT / name).read_text(encoding="utf-8").encode("utf-8")
                    self.assertEqual(app.read(name), expected)
            guide = (ROOT / "docs/livraison.md").read_text(encoding="utf-8")
            documented = [line for line in guide.splitlines() if line.startswith("renewmargin/")]
            self.assertCountEqual(documented, modules)

    def test_only_a_no_argument_build_replaces_the_archive(self):
        self.check_read_only_comparison()
        before = self.archive.read_bytes()
        self.build()
        self.assertEqual(self.archive.read_bytes(), before)
        checked = subprocess.run([sys.executable, "-I", "-S", BUILDER, "--check"], cwd=self.work,
                                 timeout=10, capture_output=True, check=True)
        self.assertIn(b"archive matches local sources", checked.stdout)
        self.assertFalse(checked.stderr)
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "dist" / "renewmargin.pyz"
            for existing in (False, True):
                if existing:
                    target.parent.mkdir()
                    target.write_bytes(b"previous build")
                for args, status in ((["-h"], 0), (["--help"], 0), (["--help", "extra"], 2),
                                     (["--check"], 1), (["--check", "--check"], 2),
                                     (["--check", "synthetic.pyz"], 2),
                                     (["--output", "synthetic.pyz"], 2)):
                    with self.subTest(existing=existing, args=args):
                        run = subprocess.run([sys.executable, "-I", "-S", BUILDER, *args],
                                             cwd=tmp, capture_output=True, timeout=10)
                        self.assertEqual(run.returncode, status)
                        if status == 1:
                            self.assertIn(b"differs" if existing else b"missing", run.stderr)
                        else:
                            self.assertIn(b"Usage:", run.stderr if status else run.stdout)
                        self.assertFalse(run.stdout if status else run.stderr)
                        self.assertNotIn(b"synthetic", run.stderr)
                        if existing:
                            self.assertEqual(target.read_bytes(), b"previous build")
                        else:
                            self.assertFalse(target.parent.exists())

    def check_read_only_comparison(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "dist" / "renewmargin.pyz"
            target.parent.mkdir()
            marker = Path(tmp) / "executed"
            with ZipFile(target, "w") as fixture:
                fixture.writestr("__main__.py", 'from pathlib import Path\nPath("executed").touch()\n')
            valid = self.archive.read_bytes()
            for label, content, status in (
                ("other zip", target.read_bytes(), 1),
                ("truncated", valid[:-1], 1),
                ("appended", valid + b"!", 1),
                ("modified", b"!" + valid[1:], 1),
                ("current", valid, 0),
            ):
                with self.subTest(archive=label):
                    target.write_bytes(content)
                    before = target.stat()
                    run = subprocess.run([sys.executable, "-I", "-S", BUILDER, "--check"],
                                         cwd=tmp, capture_output=True, timeout=10)
                    self.assertFalse(marker.exists())
                    self.assertEqual(run.returncode, status, run.stderr)
                    self.assertFalse(run.stdout if status else run.stderr)
                    self.assertEqual(target.read_bytes(), content)
                    after = target.stat()
                    self.assertEqual((before.st_ino, before.st_mtime_ns), (after.st_ino, after.st_mtime_ns))
                    self.assertEqual(list(target.parent.iterdir()), [target])

    def test_zip_entry_ignores_host_defaults(self):
        def dos_entry(name):
            entry = ZipInfo(name)
            entry.create_system = 0
            entry.external_attr = 32
            return entry

        with patch.object(build_zipapp, "ZipInfo", dos_entry):
            info = build_zipapp.entry("module.py")
        self.assertEqual((info.create_system, info.external_attr), (3, 0o600 << 16))

    def test_crlf_checkout_builds_identical_archive(self):
        checkout = self.work / "crlf"
        (checkout / "tools").mkdir(parents=True)
        (checkout / "renewmargin").mkdir()
        for path in [BUILDER, *(ROOT / "renewmargin").glob("*.py")]:
            content = path.read_text(encoding="utf-8").replace("\n", "\r\n")
            (checkout / path.relative_to(ROOT)).write_bytes(content.encode("utf-8"))
        subprocess.run(
            [sys.executable, "-I", "-S", "tools/build_zipapp.py"], cwd=checkout,
            check=True, capture_output=True, timeout=10,
        )
        self.assertEqual((checkout / "dist/renewmargin.pyz").read_bytes(),
                         self.archive.read_bytes())
        # A change in the local sources alone must also invalidate the old archive.
        check = [sys.executable, "-I", "-S", "tools/build_zipapp.py", "--check"]
        subprocess.run(check, cwd=checkout, capture_output=True, timeout=10, check=True)
        module = checkout / "renewmargin/model.py"
        with module.open("ab") as stream:
            stream.write(b"\r\n# synthetic change\r\n")
        stale = subprocess.run(check, cwd=checkout, capture_output=True, timeout=10)
        self.assertEqual(stale.returncode, 1)
        self.assertIn(b"differs", stale.stderr)
        self.assertEqual((checkout / "dist/renewmargin.pyz").read_bytes(), self.archive.read_bytes())

    def test_movable_archive_and_relative_scenario(self):
        folder = self.work / "données de test"
        folder.mkdir()
        (folder / "outil.pyz").write_bytes(self.archive.read_bytes())
        (folder / "mon cas.json").write_bytes((ROOT / "examples/adjusted.json").read_bytes())
        run = subprocess.run(
            [sys.executable, "-I", "-S", "outil.pyz", "mon cas.json",
             "--also-days", "90,45", "--json"],
            cwd=folder, capture_output=True, timeout=10,
        )
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual([r["margin_hours"] for r in json.loads(run.stdout)["results"]],
                         [384, 600, 240])

    def test_parity_with_source_cli(self):
        for name, status in (("adjusted", 0), ("late", 1), ("invalid", 2)):
            for mode in ([], ["--json", "--plan", "--compare", "--attempts"],
                         ["--failures=3", "--summary", "--compare"],
                         ["--failures", "3", "--json", "--compare", "--attempts"]):
                with self.subTest(case=name, mode=mode):
                    args = [ROOT / "examples" / f"{name}.json", *mode]
                    source = subprocess.run(
                        [sys.executable, "-S", "-m", "renewmargin", *args],
                        cwd=ROOT, capture_output=True, timeout=10,
                    )
                    portable = subprocess.run(
                        [sys.executable, "-I", "-S", self.archive, *args],
                        cwd=self.work, capture_output=True, timeout=10,
                    )
                    self.assertEqual(portable.returncode, status, portable.stderr)
                    self.assertEqual(source.returncode, status)
                    self.assertEqual(portable.stdout, source.stdout)
                    self.assertEqual(portable.stderr, source.stderr)

    def test_relative_output_preserves_existing_file_outside_checkout(self):
        destination = self.work / "rapport final.json"
        command = [sys.executable, "-I", "-S", self.archive, ROOT / "examples/late.json",
                   "--json", "--compare", "--output", destination.name]
        run = subprocess.run(command, cwd=self.work, capture_output=True, timeout=10)
        self.assertEqual(run.returncode, 1)
        self.assertFalse(run.stdout or run.stderr)
        before = destination.read_bytes()
        self.assertEqual(json.loads(before)["gain_hours"], 408)
        again = subprocess.run(command, cwd=self.work, capture_output=True, timeout=10)
        self.assertEqual(again.returncode, 3)
        self.assertFalse(again.stdout)
        self.assertIn("existe", json.loads(again.stderr)["error"])
        self.assertEqual(destination.read_bytes(), before)

    def run_offline(self, target, *args, data=b""):
        return subprocess.run(
            [sys.executable, "-I", "-S", ROOT / "tests/check_offline.py", target, *args],
            cwd=self.work, input=data, capture_output=True, timeout=10,
        )

    def test_offline_guard_detects_even_a_handled_event(self):
        # Exercise the guard itself without opening a socket.
        probe = self.work / "synthetic.py"
        probe.write_text(
            "import sys\ntry:\n    sys.audit('socket.synthetic')\nexcept RuntimeError:\n    pass\n",
            encoding="utf-8",
        )
        run = self.run_offline(probe)
        self.assertEqual(run.returncode, 97, run.stderr)
        self.assertIn(b"socket.synthetic", run.stderr)

    def check_schema_offline(self, target):
        reference = (ROOT / "docs/scenario.schema.json").read_text(encoding="utf-8")
        shown = self.run_offline(target, "--schema")
        self.assertEqual(shown.returncode, 0, shown.stderr)
        self.assertFalse(shown.stderr)
        self.assertEqual(shown.stdout.decode("utf-8").replace("\r\n", "\n"), reference)
        with tempfile.TemporaryDirectory(dir=self.work) as tmp:
            dest = Path(tmp) / "schéma local.json"
            args = ["--schema", "--json", "--output", dest]
            for extra in (["--compare"], [ROOT / "examples/late.json"], ["--failures", "2"],
                          ["--first-attempt", "two_thirds"]):
                with self.subTest(extra=extra):
                    conflict = self.run_offline(target, *args, *extra)
                    self.assertEqual(conflict.returncode, 2)
                    self.assertFalse(conflict.stdout)
                    self.assertIn("--schema", json.loads(conflict.stderr)["error"])
                    self.assertFalse(dest.exists())
            saved = self.run_offline(target, *args)
            self.assertEqual(saved.returncode, 0, saved.stderr)
            self.assertFalse(saved.stdout or saved.stderr)
            self.assertEqual(dest.read_bytes(), shown.stdout)
            dest.write_bytes(b"synthetic content")
            repeated = self.run_offline(target, *args)
            self.assertEqual(repeated.returncode, 3)
            self.assertFalse(repeated.stdout)
            self.assertIn("schéma", json.loads(repeated.stderr)["error"])
            self.assertEqual(dest.read_bytes(), b"synthetic content")

    def check_stdin_offline(self, target):
        source = ROOT / "examples/late.json"
        # Include the BOM and trailing whitespace in the byte budget.
        document = (b"\xef\xbb\xbf" + source.read_bytes()).ljust(65536)
        flags = ["--json", "--compare", "--also-days", "90", "--failures", "3"]
        with tempfile.TemporaryDirectory(dir=self.work) as tmp:
            dest = Path(tmp) / "rapport.json"
            for delay, expected in ((3, 0), (4, 1)):
                timing = ["--interval-hours", "9", "--deployment-hours", str(delay)]
                report = self.run_offline(target, "--stdin", *timing, "--json", "--summary",
                                          "--output", dest, data=document)
                self.assertEqual(report.returncode, expected, report.stderr)
                self.assertFalse(report.stdout or report.stderr)
                saved = json.loads(dest.read_bytes())
                self.assertEqual(saved["minimum_margin_hours"], 51 - delay)
                self.assertEqual(saved["deployment_hours_override"]["simulated"], delay)
                dest.unlink()
                text = self.run_offline(target, source, *timing, "--summary")
                self.assertEqual(text.returncode, expected, text.stderr)
                self.assertIn(f"Déploiement simulé — {delay} h", text.stdout.decode())
                self.assertIn("Intervalle simulé — 9 h", text.stdout.decode())
            # A valid override must never conceal an invalid original field.
            invalid_source = (ROOT / "examples/invalid.json").read_bytes()
            rejected = self.run_offline(target, "--stdin", "--deployment-hours", "0", "--json",
                                        "--output", dest, data=invalid_source)
            self.assertEqual(rejected.returncode, 2)
            self.assertIn("deployment_hours", json.loads(rejected.stderr)["error"])
            self.assertFalse(dest.exists())
            for mode in (["--summary"], ["--plan", "--attempts"]):
                with self.subTest(mode=mode):
                    reference = self.run_offline(target, source, *flags, *mode)
                    self.assertEqual(reference.returncode, 1, reference.stderr)
                    saved = self.run_offline(target, "--stdin", *flags, *mode,
                                             "--output", dest, data=document)
                    self.assertEqual(saved.returncode, 1, saved.stderr)
                    self.assertFalse(saved.stdout or saved.stderr)
                    self.assertEqual(dest.read_bytes(), reference.stdout)
                    dest.unlink()
            invalid = (document + b" ", source.read_bytes() * 2, b"", b"\xff")
            for raw in invalid:
                with self.subTest(size=len(raw)):
                    rejected = self.run_offline(target, "--stdin", *flags, "--output", dest, data=raw)
                    self.assertEqual(rejected.returncode, 2)
                    self.assertFalse(rejected.stdout)
                    self.assertIn("error", json.loads(rejected.stderr))
                    self.assertFalse(dest.exists())

    def check_threshold_offline(self, target):
        source = ROOT / "examples/boundary.json"
        # Both lifetimes must satisfy the chosen threshold. The 64-day one
        # reaches exactly 48 h and the 65-day one exactly 72 h.
        for threshold, accepted in ((48, 2), (49, 1), (73, 0)):
            args = ["--minimum-hours", str(threshold), "--also-days", "65", "--compare"]
            with self.subTest(threshold=threshold):
                summary = self.run_offline(target, source, *args, "--summary", "--json")
                full = self.run_offline(target, "--stdin", *args, "--plan", "--json",
                                        data=source.read_bytes())
                for run in (summary, full):
                    self.assertEqual(run.returncode, int(accepted < 2), run.stderr)
                    self.assertFalse(run.stderr)
                stats = json.loads(summary.stdout)
                self.assertEqual(stats["accepted"], accepted)
                self.assertEqual(stats["minimum_margin_hours"], 48)
                self.assertEqual(stats["two_thirds"]["accepted"], 2)
                change = {"original": 48, "simulated": threshold}
                self.assertEqual(stats["minimum_hours_override"], change)
                data = json.loads(full.stdout)
                self.assertIs(data["passed"], accepted == 2)
                self.assertEqual(len(data["results"]), 2)
                for row, margin in zip(data["results"], (48, 72), strict=True):
                    self.assertEqual(row["minimum_hours_override"], change)
                    self.assertEqual(row["plan"]["shortfall_hours"], max(0, threshold - margin))
                    self.assertIs(row["passed"], margin >= threshold)
        self.check_invalid_source(target, source, "minimum_hours", 0)

    def check_invalid_source(self, target, source, field, replacement):
        # A valid override must never rescue an invalid source document.
        flag = "--" + field.replace("_", "-")
        with tempfile.TemporaryDirectory(dir=self.work) as tmp:
            dest = Path(tmp) / "invalid.json"
            invalid = [None, -1, True, "0", 10**18]
            if field == "validity_days":
                invalid.append(0)
            for value in invalid:
                document = json.loads(source.read_bytes())
                if value is None:
                    del document[field]
                else:
                    document[field] = value
                rejected = self.run_offline(target, "--stdin", flag, str(replacement), "--json",
                                            "--output", dest, data=json.dumps(document).encode())
                self.assertEqual(rejected.returncode, 2)
                self.assertFalse(rejected.stdout)
                self.assertIn("error", json.loads(rejected.stderr))
                self.assertFalse(dest.exists())

    def check_validity_offline(self, target):
        source = ROOT / "examples/adjusted.json"
        self.check_invalid_source(target, source, "validity_days", 1)
        # Changing the validity must also move the relative start and expiry.
        for days, start, margin, status in ((20, 14, 24, 1), (21, 14, 48, 0), (45, 30, 240, 0)):
            args = ["--validity-days", str(days), "--plan", "--attempts", "--json"]
            with self.subTest(days=days):
                direct = self.run_offline(target, source, *args)
                piped = self.run_offline(target, "--stdin", *args, data=source.read_bytes())
                for run in (direct, piped):
                    self.assertEqual(run.returncode, status, run.stderr)
                    self.assertFalse(run.stderr)
                self.assertEqual(direct.stdout, piped.stdout)
                data = json.loads(direct.stdout)
                self.assertEqual(data["validity_days_override"], {"original": 64, "simulated": days})
                self.assertEqual(data["first_hour"], start * 24)
                self.assertEqual(data["attempts"][0]["hour"], start * 24)
                self.assertEqual(data["expiry_hour"], days * 24)
                self.assertEqual(data["margin_hours"], margin)
                self.assertEqual(data["plan"]["min_validity_days"], 21)

    def check_start_offline(self, target):
        # A fixed day 43 and two thirds agree at 64 days, but diverge at 45.
        source = ROOT / "examples/late.json"
        for rule, days, margins, status in (
            (43, [43, 43, 43], [384, -72, 1008], 1),
            ("two_thirds", [43, 30, 60], [384, 240, 600], 0),
        ):
            flags = ["--first-attempt", str(rule), "--also-days", "45,90", "--compare"]
            with self.subTest(rule=rule):
                full = self.run_offline(target, source, *flags, "--json", "--plan")
                pipe = self.run_offline(target, "--stdin", *flags, "--json", "--plan",
                                        data=source.read_bytes())
                text = self.run_offline(target, source, *flags, "--summary")
                for run in (full, pipe, text):
                    self.assertEqual(run.returncode, status, run.stderr)
                    self.assertFalse(run.stderr)
                self.assertEqual(full.stdout, pipe.stdout)
                rows = json.loads(full.stdout)["results"]
                self.assertEqual([r["first_hour"] for r in rows], [d * 24 for d in days])
                self.assertEqual([r["margin_hours"] for r in rows], margins)
                self.assertEqual([r["two_thirds"]["margin_hours"] for r in rows], [384, 240, 600])
                label = "J+43" if rule == 43 else "deux tiers"
                lines = text.stdout.decode().splitlines()
                self.assertEqual(lines[0], f"Départ simulé — {label} | Départ initial — J+60")
                self.assertTrue(lines[1].startswith("Simulation | "))
                self.assertIn(f"{min(margins):+d} h pour 45 j", lines[1])

    def test_examples_and_schema_run_without_socket_events(self):
        demo = [ROOT / "examples/late.json", "--attempts", "--compare"]
        baseline = None
        for target in (ROOT, self.archive):
            with self.subTest(target=target.name, mode="validity"):
                self.check_validity_offline(target)
            with self.subTest(target=target.name, mode="threshold"):
                self.check_threshold_offline(target)
            with self.subTest(target=target.name, mode="start"):
                self.check_start_offline(target)
            with self.subTest(target=target.name, mode="stdin"):
                self.check_stdin_offline(target)
            with self.subTest(target=target.name, mode="schema"):
                self.check_schema_offline(target)
            with self.subTest(target=target.name, mode="simulated failures"):
                for count, status, margin in ((2, 0, 48), (3, 1, 24)):
                    args = [demo[0], "--failures", str(count), "--compare", "--also-days", "90"]
                    full = self.run_offline(target, *args, "--json", "--attempts", "--plan")
                    brief = self.run_offline(target, *args, "--json", "--summary")
                    text = self.run_offline(target, *args, "--summary")
                    for run in (full, brief, text):
                        self.assertEqual(run.returncode, status, run.stderr)
                        self.assertFalse(run.stderr)
                    rows = json.loads(full.stdout)["results"]
                    stats = json.loads(brief.stdout)
                    self.assertEqual(stats["failure_override"], {"original": 5, "simulated": count})
                    self.assertEqual(stats["minimum_margin_hours"], margin)
                    self.assertEqual(stats["accepted"], 2 - status)
                    self.assertEqual(stats["two_thirds"]["accepted"], 2)
                    self.assertEqual([r["margin_hours"] for r in rows], [margin, margin + 624])
                    for row in rows:
                        self.assertEqual(row["failure_override"], stats["failure_override"])
                        self.assertEqual(row["scenario"]["failures"], count)
                    header = f"Échecs simulés — {count} | Valeur du fichier — 5"
                    self.assertEqual(text.stdout.decode().splitlines()[0], header)
                    self.assertIn(b"Simulation | ", text.stdout)
            with self.subTest(target=target.name, mode="summary"), tempfile.TemporaryDirectory(
                    dir=self.work) as tmp:
                # The last two lifetimes tie for the minimum. Keep the first of them.
                args = [ROOT / "examples/adjusted.json", "--also-days", "23,21",
                        "--summary", "--json"]
                output = Path(tmp) / "summary.json"
                shown = self.run_offline(target, *args)
                self.assertEqual(shown.returncode, 0, shown.stderr)
                self.assertEqual(json.loads(shown.stdout), {
                    "passed": True, "accepted": 3, "total": 3,
                    "minimum_margin_hours": 48, "worst_validity_days": 23,
                })
                saved = self.run_offline(target, *args, "--output", output)
                self.assertEqual(saved.returncode, 0, saved.stderr)
                self.assertFalse(saved.stdout or saved.stderr)
                self.assertEqual(output.read_bytes(), shown.stdout)
                again = self.run_offline(target, demo[0], "--summary", "--output", output)
                self.assertEqual(again.returncode, 3)
                self.assertEqual(output.read_bytes(), shown.stdout)
            with self.subTest(target=target.name, mode="text and saved report"):
                shown = self.run_offline(target, *demo)
                self.assertEqual(shown.returncode, 1, shown.stderr)
                self.assertFalse(shown.stderr)
                self.assertIn(b"Variation de marge +408 h", shown.stdout)
                if baseline is None:
                    baseline = shown.stdout
                self.assertEqual(shown.stdout, baseline)
                with tempfile.TemporaryDirectory(dir=self.work) as tmp:
                    output = Path(tmp) / "comparison.txt"
                    saved = self.run_offline(target, *demo, "--output", output)
                    self.assertEqual(saved.returncode, 1, saved.stderr)
                    self.assertFalse(saved.stdout or saved.stderr)
                    self.assertEqual(output.read_bytes(), baseline)
            for name, (status, margin) in EXPECTED.items():
                with self.subTest(target=target.name, example=name):
                    run = self.run_offline(
                        target, ROOT / "examples" / f"{name}.json",
                        "--also-days", "100,101", "--compare", "--plan", "--attempts", "--json",
                    )
                    self.assertEqual(run.returncode, status, run.stderr)
                    if status == 2:
                        self.assertFalse(run.stdout)
                        self.assertIn("deployment_hours", json.loads(run.stderr)["error"])
                    else:
                        self.assertFalse(run.stderr)
                        rows = json.loads(run.stdout)["results"]
                        self.assertEqual(len(rows), 3)
                        self.assertEqual(rows[0]["margin_hours"], margin)

    def test_invalid_sources_preserve_previous_build_and_hide_source_text(self):
        self.check_failed_writes()
        partial = self.work / "partial"
        tools = partial / "tools"
        tools.mkdir(parents=True)
        (tools / BUILDER.name).write_bytes(BUILDER.read_bytes())
        dist = partial / "dist"
        # Invalid inputs should leave a first-time user's workspace untouched.
        with patch.object(build_zipapp, "ROOT", partial), patch.object(
                build_zipapp, "NamedTemporaryFile") as temporary, self.assertRaises(FileNotFoundError):
            build_zipapp.build()
        temporary.assert_not_called()
        self.assertFalse(dist.exists())
        dist.mkdir()
        old = dist / "renewmargin.pyz"
        old.write_bytes(self.archive.read_bytes())
        sources = partial / "renewmargin"
        sources.mkdir()
        for content, hint in ((None, b"source files"), (b"synthetic_private =", b"syntax"),
                              (b"synthetic_private\xff", b"UTF-8"),
                              (b"# coding: synthetic_private\n", b"syntax")):
            with self.subTest(content=content):
                if content is not None:
                    (sources / "__init__.py").write_bytes(content)
                run = subprocess.run(
                    [sys.executable, "-I", "-S", tools / BUILDER.name],
                    cwd=partial, capture_output=True, timeout=10,
                )
                self.assertEqual(run.returncode, 1)
                self.assertFalse(run.stdout)
                self.assertEqual(len(run.stderr.splitlines()), 1)
                self.assertIn(hint, run.stderr)
                self.assertNotIn(b"synthetic_private", run.stderr)
                self.assertNotIn(b"partial", run.stderr)
                self.assertEqual(old.read_bytes(), self.archive.read_bytes())
                self.assertEqual(list(dist.iterdir()), [old])

    def check_failed_writes(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "renewmargin.pyz"
            target.write_bytes(b"previous build")
            for mode in ("short", "truncated", "modified", "appended"):
                def faulty_temp(**kwargs):
                    temp = tempfile.NamedTemporaryFile(**kwargs)
                    write = temp.write

                    def faulty_write(content):
                        if mode == "short":
                            return write(content[:-1])
                        if mode == "truncated":
                            write(content[:-1])
                        elif mode == "modified":
                            write(b"!" + content[1:])
                        else:
                            write(content + b"!")
                        return len(content)

                    temp.write = faulty_write
                    return temp

                with self.subTest(mode=mode), patch.object(build_zipapp, "DESTINATION", target), \
                        patch.object(build_zipapp, "NamedTemporaryFile", faulty_temp):
                    with self.assertRaises(OSError):
                        build_zipapp.build()
                    self.assertEqual(target.read_bytes(), b"previous build")
                    self.assertEqual(list(target.parent.iterdir()), [target])

    def test_source_and_archive_report_the_same_output_failure(self):
        import os

        def disconnected():
            reader, writer = os.pipe()
            os.close(reader)
            return os.fdopen(writer, "wb")

        errors = []
        for launcher in (["-S", "-m", "renewmargin"], ["-I", "-S", self.archive]):
            with disconnected() as stream:
                run = subprocess.run(
                    [sys.executable, *launcher, ROOT / "examples/late.json", "--json"],
                    cwd=ROOT, timeout=10, stdout=stream, stderr=subprocess.PIPE,
                )
            self.assertEqual(run.returncode, 3, run.stderr)
            errors.append(json.loads(run.stderr)["error"])
            # Test interpreter shutdown too. A buffered flush used to turn these
            # into status 120 even after the command had selected the right code.
            for args, status, lose_stdout in (
                (["--json"], 2, False),
                (["examples/invalid.json"], 2, False),
                (["--schema", "--output", "examples/late.json"], 3, False),
                (["examples/late.json", "--json"], 3, True),
                (["--schema"], 3, True),
                (["--json", "--help"], 3, True),
            ):
                with self.subTest(launcher=launcher[0], args=args), disconnected() as err, \
                        disconnected() as out:
                    run = subprocess.run(
                        [sys.executable, *launcher, *args], cwd=ROOT, timeout=10,
                        stdout=out if lose_stdout else subprocess.PIPE, stderr=err,
                    )
                    self.assertEqual(run.returncode, status)
                    self.assertFalse(run.stdout)
        self.assertEqual(errors[0], errors[1])

    def test_syntax_errors_match_across_distributions(self):
        for args in (["--json"], ["--also-days"], ["--unknown=synthetic\nextra"],
                     ["--json", "--attempts=synthetic"]):
            with self.subTest(args=args):
                scenario = [] if args == ["--json"] else [ROOT / "examples/adjusted.json"]
                errors = []
                for launcher in (["-S", "-m", "renewmargin"], ["-I", "-S", self.archive]):
                    run = subprocess.run(
                        [sys.executable, *launcher, *scenario, *args], cwd=ROOT, timeout=10,
                        capture_output=True,
                    )
                    self.assertEqual(run.returncode, 2)
                    self.assertFalse(run.stdout)
                    self.assertTrue(run.stderr)
                    self.assertNotIn(b"synthetic", run.stderr)
                    errors.append(run.stderr)
                self.assertEqual(errors[0], errors[1])
