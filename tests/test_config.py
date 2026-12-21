import errno
import json
import os
import tempfile
import unittest
from io import BytesIO
from pathlib import Path

from renewmargin.config import MAX_BYTES, load_scenario, read_scenario, scenario_schema


class ConfigTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "scenario.json"
        self.data = dict(validity_days=64, first_attempt=60, failures=5,
                         interval_hours=24, deployment_hours=0, minimum_hours=48)

    def decode(self, raw):
        self.path.write_bytes(raw)
        return load_scenario(self.path)

    def test_utf8_bom(self):
        raw = json.dumps(self.data).encode("utf-8-sig")
        case = self.decode(raw)
        self.assertEqual(vars(case), self.data)

        class Fragments(BytesIO):
            def read(self, size):
                return super().read(min(1, size))

        stream = Fragments(raw)
        self.assertEqual(read_scenario(stream), case)
        self.assertFalse(stream.closed)
        self.assertEqual(stream.tell(), len(raw))
        with self.assertRaisesRegex(ValueError, "JSON invalide"):
            read_scenario(Fragments(raw + b"{}"))

    def test_bad_values(self):
        for token in ("1.0", "1e0"):
            raw = json.dumps(self.data).replace('"failures": 5', '"failures": ' + token)
            with self.subTest(token=token), self.assertRaisesRegex(ValueError, "failures"):
                self.decode(raw.encode())
        for key in self.data:
            for value in (True, False, None, -1, 1.0, "3", [], {}):
                with self.subTest(field=key, value=value), self.assertRaises(ValueError):
                    self.decode(json.dumps({**self.data, key: value}).encode())

    def test_schema_and_reader_enforce_the_same_integer_bounds(self):
        schema = scenario_schema()
        self.assertEqual(schema["type"], "object")
        self.assertCountEqual(schema["required"], self.data)
        self.assertCountEqual(schema["properties"], self.data)
        self.assertIs(schema["additionalProperties"], False)
        for key, rule in schema["properties"].items():
            with self.subTest(field=key):
                self.assertTrue(rule["description"])
                if key == "first_attempt":
                    rule, relative = rule["oneOf"]
                    self.assertEqual(relative, {"const": "two_thirds"})
                lower = int(key in ("validity_days", "interval_hours"))
                self.assertEqual(rule["minimum"], lower)
                self.assertEqual(rule["maximum"], 10**18 - 1)
                self.assertEqual(rule["type"], "integer")
                for value in (lower, rule["maximum"]):
                    case = self.decode(json.dumps(self.data | {key: value}).encode())
                    self.assertEqual(getattr(case, key), value)
                for value in (lower - 1, rule["maximum"] + 1):
                    with self.assertRaises(ValueError):
                        self.decode(json.dumps(self.data | {key: value}).encode())
        schema["properties"].clear()
        self.assertCountEqual(scenario_schema()["properties"], self.data)
        for key in ("validity_days", "interval_hours"):
            with self.assertRaisesRegex(ValueError, key):
                self.decode(json.dumps({**self.data, key: 0}).encode())

    def test_missing(self):
        reference = Path(__file__).resolve().parents[1] / "docs" / "scenario.schema.json"
        schema = json.loads(reference.read_bytes())
        self.assertEqual(schema, scenario_schema())
        for field in schema["required"]:
            incomplete = self.data.copy()
            del incomplete[field]
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, "manquant " + field):
                self.decode(json.dumps(incomplete).encode())
        with self.assertRaisesRegex(ValueError, "manquant"):
            self.decode(b"{}")

    def test_unknown(self):
        with self.assertRaisesRegex(ValueError, "inconnu"):
            self.decode(b'{"typo": 0}')
        with self.assertRaisesRegex(ValueError, "inconnu"):
            self.decode(json.dumps(self.data | {"$schema": "scenario.schema.json"}).encode())

    def test_duplicate(self):
        with self.assertRaisesRegex(ValueError, "répétée"):
            self.decode(b'{"failures":1,"failures":0}')

    def test_invalid_input(self):
        complete = json.dumps(self.data).encode().ljust(MAX_BYTES)
        self.assertEqual(read_scenario(BytesIO(complete)), self.decode(complete))
        oversized = BytesIO(complete + b"  extra")
        with self.assertRaisesRegex(ValueError, "64 Kio"):
            read_scenario(oversized)
        self.assertEqual(oversized.tell(), MAX_BYTES + 1)
        self.assertFalse(oversized.closed)
        for raw in (b"[]", b"{", b"\xff", b"[" * 2000, b"9" * 19, b" " * 65537):
            with self.subTest(size=len(raw)), self.assertRaises(ValueError):
                self.decode(raw)

    def test_missing_file(self):
        with self.assertRaises(ValueError):
            load_scenario(self.path)

        # Simulate a regular file replaced by a device before open().
        from unittest.mock import patch
        self.path.write_bytes(b"{}")
        with patch.object(Path, "stat", return_value=self.path.stat()), \
                patch("renewmargin.config.read_scenario") as decode, \
                self.assertRaisesRegex(ValueError, "non ordinaire"):
            load_scenario(Path(os.devnull))
        decode.assert_not_called()

    def test_malformed_json_reports_line_and_column(self):
        with self.assertRaisesRegex(ValueError, "ligne 3, colonne 1"):
            self.decode(b'{\n  "failures":\n}')

    def test_bad_encoding_reports_utf8(self):
        with self.assertRaisesRegex(ValueError, "UTF-8"):
            self.decode(b'{"failures":"\xff"}')

    def test_read_error_does_not_expose_path(self):
        from unittest.mock import patch

        self.path.write_bytes(b"{}")
        denied = PermissionError(13, "denied", "synthetic-path")
        with patch("renewmargin.config.os.open", side_effect=denied), \
                self.assertRaisesRegex(ValueError, "accès refusé") as failure:
            load_scenario(self.path)
        self.assertNotIn("synthetic-path", str(failure.exception))
        for number, hint in ((errno.ENOENT, "introuvable"), (errno.ENOTDIR, "pas un dossier"),
                             (errno.ENAMETOOLONG, "trop long"), (errno.ELOOP, "liens symboliques"),
                             (errno.EIO, "lecture"), (errno.EACCES, "accès refusé")):
            error = OSError(number, "synthetic-path")
            for target in ("pathlib.Path.stat", "renewmargin.config.os.open"):
                with self.subTest(target=target, number=number), patch(target, side_effect=error), \
                        self.assertRaisesRegex(ValueError, hint) as failure:
                    load_scenario(self.path)
                self.assertNotIn("synthetic-path", str(failure.exception))
        for error in (denied, ValueError("synthetic-path")):
            stream = BytesIO()
            with patch.object(stream, "read", side_effect=error):
                with self.assertRaisesRegex(ValueError, "lecture") as failure:
                    read_scenario(stream)
                self.assertNotIn("synthetic-path", str(failure.exception))
