"""Run regression tests and save factual results. No live-model acceptance is implied."""

from datetime import datetime, timezone
import json
from pathlib import Path
import platform
import sys
import time
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


class RecordedResult(unittest.TextTestResult):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.passed_ids = []

    def addSuccess(self, test):
        super().addSuccess(test)
        self.passed_ids.append(test.id())


if __name__ == "__main__":
    start = time.monotonic()
    suite = unittest.defaultTestLoader.discover(str(ROOT / "tests"))
    result = unittest.TextTestRunner(verbosity=2, resultclass=RecordedResult).run(suite)
    report = {"timestamp_utc": datetime.now(timezone.utc).isoformat(), "python": platform.python_version(),
              "scope": "Regression tests with isolated databases, mock providers, and a real loopback HTTP test server; no real AI/research/SEO evaluation",
              "tests_run": result.testsRun, "passed": len(result.passed_ids), "failed": len(result.failures),
              "errors": len(result.errors), "skipped": len(result.skipped), "seconds": round(time.monotonic() - start, 3),
              "passed_tests": result.passed_ids,
              "failures": [{"test": test.id(), "traceback": trace} for test, trace in result.failures + result.errors]}
    destination = ROOT / "docs/reports/tests.json"
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    sys.exit(0 if result.wasSuccessful() else 1)
