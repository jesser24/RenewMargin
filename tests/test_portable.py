"""Build and run the portable CLI without access to the project imports."""

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from zipfile import ZipFile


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
        with ZipFile(self.archive) as app:
            self.assertIsNone(app.testzip())
            self.assertCountEqual(app.namelist(), [
                "__main__.py", "renewmargin/__init__.py", "renewmargin/__main__.py",
                "renewmargin/model.py", "renewmargin/config.py",
            ])

    def test_repeatable_build(self):
        before = self.archive.read_bytes()
        self.build()
        self.assertEqual(self.archive.read_bytes(), before)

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
            for mode in ([], ["--json", "--plan", "--compare"]):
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

    def test_incomplete_sources_preserve_previous_build(self):
        partial = self.work / "partial"
        tools = partial / "tools"
        tools.mkdir(parents=True)
        (tools / BUILDER.name).write_bytes(BUILDER.read_bytes())
        dist = partial / "dist"
        dist.mkdir()
        old = dist / "renewmargin.pyz"
        old.write_bytes(self.archive.read_bytes())
        run = subprocess.run(
            [sys.executable, "-I", "-S", tools / BUILDER.name],
            cwd=partial, capture_output=True, timeout=10,
        )
        self.assertNotEqual(run.returncode, 0)
        self.assertEqual(old.read_bytes(), self.archive.read_bytes())
        self.assertEqual(list(dist.iterdir()), [old])
