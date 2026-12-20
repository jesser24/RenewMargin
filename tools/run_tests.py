"""Run unittest in isolation and expose counts without parsing human logs."""

from collections import Counter
from contextlib import redirect_stdout
import json
from pathlib import Path
import sys
import unittest


ROOT = Path(__file__).resolve().parents[1]


class ModuleResult(unittest.TextTestResult):
    """Track test starts independently of the files found by discovery."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.by_module = Counter()

    def startTest(self, test):
        super().startTest(test)
        self.by_module[type(test).__module__] += 1


def main():
    sys.path.insert(0, str(ROOT))
    with redirect_stdout(sys.stderr):
        suite = unittest.defaultTestLoader.discover(str(ROOT / "tests"))
        result = unittest.TextTestRunner(resultclass=ModuleResult).run(suite)
    counts = {
        "tests": result.testsRun,
        "tests_by_module": result.by_module,
        "skipped": len(result.skipped),
        "expected_failures": len(result.expectedFailures),
    }
    print(json.dumps(counts))
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    sys.exit(main())
