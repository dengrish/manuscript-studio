"""Small smoke test. Historical checkouts are optional and never downloaded."""
import json
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "benchmarks/history.py"


class Benchmark(unittest.TestCase):
    def test_interpret_transitions(self):
        # Keep the fixture module and the CLI's imports out of the parent process.
        code = """
import history
s = history.classify
checks = [
    (['PASS','FAIL'], 'regression'), (['FAIL','PASS'], 'fixed'),
    (['FAIL','FAIL'], 'remains'), (['ABSENT','FAIL'], 'first observed'),
    (['FAIL','REFUSED'], 'contained'), (['FAIL','RETIRED'], 'retired'),
    (['PASS','ERROR'], 'error')
]
if any(s(row) != status for row, status in checks):
    raise ValueError(checks)
"""
        subprocess.run([sys.executable, "-B", "-c", code], cwd=SCRIPT.parent, check=True)

    def test_live_cli_separates_preview_and_writer(self):
        p = subprocess.run([sys.executable, "-B", str(SCRIPT), str(ROOT), "--json",
                            "--only", "preview/", "--only", "write/explicit", "--only", "format/unit"],
                           capture_output=True, encoding="utf-8")
        self.assertEqual(p.returncode, 1, p.stderr)
        rows = json.loads(p.stdout)["rows"]
        self.assertEqual({row["case"]: row["states"] for row in rows},
                         {"preview/explicit": ["PASS"], "write/explicit": ["RETIRED"],
                          "format/unit": ["PASS"], "format/unit-header": ["PASS"]})
        self.assertTrue(all(row["first_failure"] is None for row in rows))


if __name__ == "__main__":
    unittest.main()
