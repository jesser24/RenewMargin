"""Run unittest in isolation and expose counts without parsing human logs."""

from contextlib import redirect_stdout
import json
from pathlib import Path
import sys
import unittest


ROOT = Path(__file__).resolve().parents[1]


def main():
    sys.path.insert(0, str(ROOT))
    with redirect_stdout(sys.stderr):
        suite = unittest.defaultTestLoader.discover(str(ROOT / "tests"))
        result = unittest.TextTestRunner().run(suite)
    counts = {
        "tests": result.testsRun,
        "skipped": len(result.skipped),
        "expected_failures": len(result.expectedFailures),
    }
    print(json.dumps(counts))
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    sys.exit(main())
