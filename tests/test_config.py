import json
import tempfile
import unittest
from pathlib import Path

from renewmargin.config import load_scenario, scenario_schema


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
        case = self.decode(json.dumps(self.data).encode("utf-8-sig"))
        self.assertEqual(vars(case), self.data)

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
        for raw in (b"[]", b"{", b"\xff", b"[" * 2000, b"9" * 19, b" " * 65537):
            with self.subTest(size=len(raw)), self.assertRaises(ValueError):
                self.decode(raw)

    def test_missing_file(self):
        with self.assertRaises(ValueError):
            load_scenario(self.path)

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
        with patch.object(Path, "open", side_effect=denied), \
                self.assertRaisesRegex(ValueError, "accès refusé") as failure:
            load_scenario(self.path)
        self.assertNotIn("synthetic-path", str(failure.exception))
