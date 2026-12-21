"""An automated caller must be able to parse every input failure."""

import json
from pathlib import Path
import subprocess
import sys
import unittest


ROOT = Path(__file__).resolve().parents[1]
VALID = "examples/adjusted.json"


def cli(*args):
    return subprocess.run([sys.executable, "-S", "-m", "renewmargin", *args],
                          cwd=ROOT, timeout=10, capture_output=True)


class DiagnosticsTests(unittest.TestCase):
    def test_bad_arguments_return_one_json_error(self):
        from contextlib import redirect_stderr, redirect_stdout
        from io import BytesIO, StringIO, TextIOWrapper
        from unittest.mock import patch
        from renewmargin.__main__ import main

        closed = StringIO()
        closed.close()
        for missing in (None, closed):
            for args in ([], ["--json"], ["--unknown"], ["--json", "--failures"]):
                with self.subTest(args=args, missing=missing), redirect_stderr(missing), \
                        redirect_stdout(StringIO()) as out, self.assertRaises(SystemExit) as exc:
                    main(args)
                self.assertEqual(exc.exception.code, 2)
                self.assertFalse(out.getvalue())

        for args in (["--also-days", "1..367"], ["--also-days", "4..2"],
                     ["--also-days", "65..67", "--also-days", "67..69"],
                     ["--also-days", "65..67", "--validity-days", "66"],
                     ["--also-days", "0"], ["--also-days", "45,045"],
                     ["--validity-days", "0"], ["--validity-days", "9" * 19],
                     ["--also-days", "45,090", "--validity-days", "90"],
                     ["--also-days", "7,"], ["--failures", "1.5"], ["--first-attempt", "2/3"],
                     ["--interval-hours", "0"], ["--deployment-hours", "-1"],
                     ["--minimum-hours", "-1"], ["--minimum-hours", "9" * 19]):
            with self.subTest(args=args), TextIOWrapper(BytesIO(b"unread")) as source, \
                    patch.object(sys, "stdin", source), redirect_stderr(StringIO()) as err, \
                    redirect_stdout(StringIO()) as out:
                self.assertEqual(main(["--stdin", "--json", *args]), 2)
                self.assertEqual(source.buffer.tell(), 0)
                self.assertFalse(out.getvalue())
                self.assertIn(args[0], json.loads(err.getvalue())["error"])
            with self.subTest(file_args=args), patch("renewmargin.__main__.load_scenario") as read, \
                    redirect_stderr(StringIO()) as err, redirect_stdout(StringIO()) as out:
                self.assertEqual(main([VALID, "--json", *args]), 2)
                read.assert_not_called()
                self.assertFalse(out.getvalue())
                self.assertIn(args[0], json.loads(err.getvalue())["error"])
        for missing in (None, StringIO()):
            with self.subTest(stream=missing), patch.object(sys, "stdin", missing), \
                    redirect_stderr(StringIO()) as err:
                self.assertEqual(main(["--stdin", "--json"]), 2)
                self.assertIn("entrée standard", json.loads(err.getvalue())["error"])

        for args in (("--json",), (VALID, "--json", "--unknown"),
                     (VALID, "--also-days", "-1,2", "--json"),
                     ("--json", VALID, "--also-days"),
                     ("--json", VALID, "second.json"),
                     ("--js", "--json", VALID)):
            with self.subTest(args=args):
                run = cli(*args)
                self.assertEqual(run.returncode, 2)
                self.assertFalse(run.stdout)
                self.assertEqual(len(run.stderr.splitlines()), 1)
                error = json.loads(run.stderr)
                self.assertEqual(set(error), {"error"})
                self.assertTrue(error["error"])

    def test_unexpected_argument_cannot_insert_a_second_log_line(self):
        run = cli(VALID, "--json", "extra\nsecond line")
        self.assertEqual(run.returncode, 2)
        self.assertEqual(len(run.stderr.splitlines()), 1)
        self.assertIn("error", json.loads(run.stderr))

    def test_text_syntax_error_keeps_usage(self):
        run = cli(VALID, "--unknown")
        self.assertEqual(run.returncode, 2)
        self.assertIn(b"--also-days", run.stderr)
        self.assertFalse(run.stdout)

    def test_explanation_still_available_with_json(self):
        run = cli("--json", "--help")
        self.assertEqual(run.returncode, 0)
        self.assertIn(b"--also-days", run.stdout)
        self.assertIn(b"--schema", run.stdout)
        self.assertIn(b"--stdin", run.stdout)
        self.assertFalse(run.stderr)
        exported = cli("--schema")
        self.assertEqual(exported.returncode, 0, exported.stderr)
        self.assertFalse(exported.stderr)
        self.assertEqual(json.loads(exported.stdout)["type"], "object")
        self.assertEqual(cli("--schema", "--json").stdout, exported.stdout)

    def test_double_dash_ends_option_parsing(self):
        run = cli(VALID, "--", "--json")
        self.assertEqual(run.returncode, 2)
        self.assertIn(b"--also-days", run.stderr)

    def test_scenario_keys_never_fill_logs_or_echo_unknown_fields(self):
        import tempfile

        cases = [
            ({"synthetic_" + "x" * 64000: 0}, "champ inconnu en position 1"),
            ({"failures": 0, "synthetic_\n": 0}, "champ inconnu en position 2"),
            ('{"synthetic_":1,"synthetic_":0}', "clé répétée en position 2"),
            ('{"failures":1,"failures":0}', "clé répétée failures"),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "scenario.json"
            for data, expected in cases:
                raw = data if isinstance(data, str) else json.dumps(data)
                path.write_text(raw, encoding="utf-8")
                for flags in ([], ["--json"]):
                    with self.subTest(expected=expected, flags=flags):
                        run = cli(path, *flags)
                        self.assertEqual(run.returncode, 2)
                        self.assertEqual(run.stdout, b"")
                        self.assertLess(len(run.stderr), 160)
                        self.assertEqual(len(run.stderr.splitlines()), 1)
                        self.assertNotIn(b"synthetic_", run.stderr)
                        message = (json.loads(run.stderr)["error"] if flags
                                   else run.stderr.decode())
                        self.assertIn(expected, message)

    def test_interrupted_output_is_not_a_schedule_rejection(self):
        import os

        # No reader is present, even when the child starts writing immediately.
        for args in (("--help",), ("-h", "--json"), (VALID,),
                     ("examples/late.json", "--json"), ("--schema", "--json"),
                     (VALID, "--json", "--also-days", ",".join(map(str, range(100, 301))))):
            with self.subTest(args=args):
                reader, writer = os.pipe()
                os.close(reader)
                with os.fdopen(writer, "wb") as stream:
                    run = subprocess.run(
                        [sys.executable, "-S", "-m", "renewmargin", *args],
                        cwd=ROOT, timeout=10, stdout=stream, stderr=subprocess.PIPE,
                    )
                self.assertEqual(run.returncode, 3, run.stderr)
                self.assertEqual(len(run.stderr.splitlines()), 1)
                message = (json.loads(run.stderr)["error"] if "--json" in args
                           else run.stderr.decode())
                expected = "schéma" if "--schema" in args else "rapport"
                if "--help" in args or "-h" in args:
                    expected = "aide"
                self.assertIn(expected, message)
                self.assertNotIn("Traceback", message)

    def test_output_failure_preserves_caller_stream_and_redacts_os_details(self):
        from contextlib import redirect_stderr, redirect_stdout
        from io import BytesIO, StringIO, TextIOWrapper
        from unittest.mock import patch
        from renewmargin.__main__ import main

        for method in ("write", "flush"):
            for args, status in (([str(ROOT / "examples/invalid.json")], 2),
                                 (["--schema", "--output", str(ROOT / VALID)], 3)):
                out, err = StringIO(), StringIO()
                with self.subTest(method=method, status=status), redirect_stderr(err), \
                        redirect_stdout(out), patch.object(err, method, side_effect=BrokenPipeError):
                    self.assertEqual(main([*args, "--json"]), status)
                    self.assertFalse(out.getvalue())
                    self.assertFalse(err.closed)

        with TextIOWrapper(BytesIO(), encoding="ascii") as out, \
                redirect_stdout(out), redirect_stderr(StringIO()) as err:
            self.assertEqual(main([str(ROOT / VALID)]), 3)
            self.assertFalse(out.closed)
            self.assertIn("UTF-8", err.getvalue())
            self.assertEqual(len(err.getvalue().splitlines()), 1)

        for method in ("write", "flush"):
            out, err = StringIO(), StringIO()
            failure = OSError(28, "synthetic failure", "synthetic-path")
            with self.subTest(method=method), patch.object(out, method, side_effect=failure), \
                    redirect_stderr(err), redirect_stdout(out):
                self.assertEqual(main([str(ROOT / VALID), "--json"]), 3)
                self.assertFalse(out.closed)
                error = json.loads(err.getvalue())["error"]
                self.assertNotIn("synthetic", error)
                self.assertIn("espace", error)

        # A stream may disappear after the initial check, even on a failed verdict.
        for args in ([str(ROOT / VALID)], [str(ROOT / "examples/late.json")], ["--schema"]):
            for method in ("write", "flush"):
                out, err = StringIO(), StringIO()
                with self.subTest(method=method, args=args), redirect_stderr(err), \
                        redirect_stdout(out), patch.object(out, method, side_effect=ValueError("synthetic")):
                    self.assertEqual(main([*args, "--json"]), 3)
                    error = json.loads(err.getvalue())["error"]
                    self.assertIn("schéma" if args == ["--schema"] else "rapport", error)
                    self.assertNotIn("synthetic", error)
                    self.assertFalse(out.closed)

    def test_no_stdout_does_not_turn_into_a_success(self):
        from contextlib import redirect_stderr, redirect_stdout
        from io import StringIO
        from renewmargin.__main__ import main

        closed = StringIO()
        closed.close()
        for out in (closed, None):
            with self.subTest(out=out), redirect_stderr(StringIO()) as err, redirect_stdout(out):
                self.assertEqual(main([str(ROOT / VALID), "--json"]), 3)
                self.assertIn("rapport", json.loads(err.getvalue())["error"])
            with redirect_stderr(StringIO()) as err, redirect_stdout(out), \
                    self.assertRaises(SystemExit) as exc:
                main(["--json", "--help"])
            self.assertEqual(exc.exception.code, 3)
            self.assertIn("aide", json.loads(err.getvalue())["error"])

    def test_syntax_diagnostics_do_not_repeat_user_input(self):
        for token in ("--unknown=synthetic\nextra\x1b[31m", "synthetic-second.json",
                      "--plan=synthetic", "--unknown=synthetic" + "x" * 8000,
                      "--failures=synthetic\nextra\x1b[31m"):
            for flags in ([], ["--json"]):
                with self.subTest(kind=token[:12], flags=flags):
                    run = cli(VALID, *flags, token)
                    self.assertEqual(run.returncode, 2)
                    self.assertFalse(run.stdout)
                    self.assertLess(len(run.stderr), 512)
                    self.assertNotIn(b"synthetic", run.stderr)
                    self.assertNotIn(b"\x1b", run.stderr)
                    if flags:
                        self.assertEqual(len(run.stderr.splitlines()), 1)
                        self.assertEqual(set(json.loads(run.stderr)), {"error"})
                    elif token.startswith("--failures="):
                        # The option is known, only its value is invalid.
                        self.assertEqual(len(run.stderr.splitlines()), 1)
                        self.assertIn(b"--failures", run.stderr)
                        self.assertIn(b"chiffres", run.stderr)
                    else:
                        self.assertIn(b"renewmargin", run.stderr)
                        self.assertIn(b"--also-days", run.stderr)

    def test_french_suggestions_distinguish_syntax_errors(self):
        for args, hint in (
            (["--stdin", VALID], "--stdin"),
            (["--stdin", "--schema"], "--schema"),
            (["--stdin=yes"], "--stdin"),
            (["--schema", VALID], "--schema"),
            (["--schema=yes"], "--schema"),
            (["--schema", "--summary"], "--schema"),
            (["--schema", "--failures", "0"], "--schema"),
            (["--schema", "--first-attempt", "0"], "--schema"),
            (["--schema", "--interval-hours", "1"], "--schema"),
            (["--schema", "--deployment-hours", "0"], "--schema"),
            (["--schema", "--minimum-hours", "0"], "--schema"),
            (["--schema", "--validity-days", "45"], "--schema"),
            ([VALID, "--validity-days"], "--validity-days"),
            ([VALID, "--validity-days=64", "--validity-days", "45"], "--validity-days"),
            ([VALID, "--validity-days=0.5"], "--validity-days"),
            ([VALID, "--validity-days=-1"], "--validity-days"),
            ([VALID, "--validity-days", "１"], "--validity-days"),
            ([VALID, "--validity-days", "45", "--also-days", "60,045"], "position 2"),
            ([VALID, "--minimum-hours"], "--minimum-hours"),
            ([VALID, "--minimum-hours=0", "--minimum-hours", "1"], "--minimum-hours"),
            ([VALID, "--minimum-hours=1.5"], "--minimum-hours"),
            ([VALID, "--minimum-hours", "9" * 19], "18 chiffres"),
            ([VALID, "--minimum-hours", "０"], "--minimum-hours"),
            ([VALID, "--interval-hours"], "--interval-hours"),
            ([VALID, "--deployment-hours"], "--deployment-hours"),
            ([VALID, "--interval-hours=0"], "--interval-hours"),
            ([VALID, "--interval-hours", "9", "--interval-hours=10"], "--interval-hours"),
            ([VALID, "--deployment-hours=0", "--deployment-hours=1"], "--deployment-hours"),
            ([VALID, "--deployment-hours=0.5"], "--deployment-hours"),
            ([VALID, "--interval-hours", "9" * 19], "18 chiffres"),
            ([VALID, "--deployment-hours", "０"], "--deployment-hours"),
            (["--schema", "--also-days", "45"], "--schema"),
            (["--schema", "--plan"], "--schema"),
            (["--schema", "--attempts"], "--schema"),
            (["--schema", "--compare"], "--schema"),
            ([], "fichier"),
            ([VALID, "--also-days"], "--also-days"),
            ([VALID, "--failures"], "--failures"),
            ([VALID, "--first-attempt"], "--first-attempt"),
            ([VALID, "--first-attempt", "57", "--first-attempt=58"], "--first-attempt"),
            ([VALID, "--first-attempt", "-1"], "--first-attempt"),
            ([VALID, "--first-attempt="], "--first-attempt"),
            ([VALID, "--first-attempt", "9" * 19], "18 chiffres"),
            ([VALID, "--first-attempt", "２"], "--first-attempt"),
            ([VALID, "--failures", "2", "--failures=0"], "--failures"),
            ([VALID, "--failures", "-1"], "--failures"),
            ([VALID, "--failures="], "--failures"),
            ([VALID, "--failures=2.0"], "--failures"),
            ([VALID, "--failures", "9" * 19], "18 chiffres"),
            ([VALID, "--failures", "０"], "--failures"),
            ([VALID, "--compare=yes"], "--compare"),
            ([VALID, "--summary=yes"], "--summary"),
            ([VALID, "--summary", "--plan"], "--summary"),
            ([VALID, "--attempts", "--summary"], "--summary"),
            ([VALID, "second.json"], "en trop"),
            ([VALID, "--typo"], "--help"),
        ):
            with self.subTest(args=args):
                run = cli("--json", *args)
                self.assertEqual(run.returncode, 2)
                self.assertFalse(run.stdout)
                self.assertIn(hint, json.loads(run.stderr)["error"])

    def test_literal_json_filename_after_terminator(self):
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "--json"
            path.write_bytes((ROOT / VALID).read_bytes())
            code = ("import sys; sys.path.insert(0,sys.argv[1]); "
                    "from renewmargin.__main__ import main; "
                    "sys.exit(main(['--', '--json']))")
            run = subprocess.run([sys.executable, "-I", "-S", "-X", "utf8", "-c", code, ROOT],
                                 cwd=tmp, timeout=10, capture_output=True)
            self.assertEqual(run.returncode, 0, run.stderr)
            self.assertIn(b"Marge +384 h", run.stdout)
            self.assertFalse(run.stderr)
